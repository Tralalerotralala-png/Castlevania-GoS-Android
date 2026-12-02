#!/usr/bin/env python3
"""Real-device-only Android diagnostic install/launch smoke; never claims gameplay."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

PACKAGE = "org.gosrecomp.touchprobe"
ABI = "arm64-v8a"
UNITY_PACKAGE = "org.gosrecomp.unityhostprobe"
VERSIONS = {PACKAGE: ("0.2-touch", 2), UNITY_PACKAGE: ("0.1-unity-probe", 1)}

def run(argv, timeout=45):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"command unavailable/timed out: {argv[0]}: {exc}") from exc
    # The local crash audit must see the entire captured log, not just its tail.
    # Retain these reports privately; logcat can contain sensitive device data.
    full_stdout = "dumpsys" in argv or ("logcat" in argv and "-d" in argv)
    return {"command": argv, "code": p.returncode, "stdout": p.stdout if full_stdout else p.stdout[-12000:], "stderr": p.stderr[-12000:]}

def require_ok(result, stage):
    if result["code"] != 0:
        raise RuntimeError(f"{stage} failed: {result['stderr'] or result['stdout']}")
    return result["stdout"].strip()

def parse_devices(output):
    lines = output.splitlines()
    return [parts[0] for line in lines[1:] if (parts := line.split()) and len(parts) >= 2 and parts[1] == "device"]

def package_installed(output, package):
    return any(line.strip() == "package:" + package for line in output.splitlines())

def launch_success(output):
    return bool(re.search(r"(?m)^Events injected: 1\s*$", output)) and "No activities found" not in output

def install_success(output):
    return output.strip().splitlines()[-1:] == ["Success"]

def valid_pid(output):
    return bool(re.fullmatch(r"[0-9]+(?:\s+[0-9]+)*", output.strip()))

def installed_version_matches(output, name, code):
    return bool(re.search(r"(?m)^\s*versionName=" + re.escape(name) + r"\s*$", output)) and bool(re.search(r"(?m)^\s*versionCode=" + str(code) + r"(?:\s|$)", output))

def diagnostic_apk_matches(output, package):
    """Match the candidate itself, before any mutation on the device."""
    name, code = VERSIONS[package]
    rows = re.findall(r"(?m)^package:\s+name='([^']+)'\s+versionCode='([^']+)'\s+versionName='([^']+)'", output)
    return rows == [(package, str(code), name)]

def apk_digest(apk):
    digest = hashlib.sha256()
    with apk.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

def target_crashes(log, package, pid):
    """Only attribute Java/native crashes to the tested package/process."""
    lines = log.splitlines()
    java, native = [], []
    for i, line in enumerate(lines):
        if "FATAL EXCEPTION" in line:
            context = "\n".join(lines[i:i+12])
            if re.search(r"(?m)^.*Process:\s*" + re.escape(package) + r"\s*,", context):
                java.append(line)
        if re.search(r"Fatal signal \d+", line) and (
            (bool(pid) and re.search(r"\bpid\s+" + re.escape(pid) + r"\b", line))
            or re.search(r"\bin " + re.escape(package) + r"\b", line)
        ):
            native.append(line)
    return java[:30], native[:30]

def collect(args):
    apk = Path(args.apk).resolve()
    if not apk.is_file():
        raise RuntimeError(f"APK not found: {apk}")
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    report = {
        "classification": "REAL ANDROID DEVICE INSTALL/LAUNCH SMOKE; NOT GAMEPLAY",
        "status": "BLOCKED", "package": args.package,
        "apk_sha256": apk_digest(apk),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "device_test_observed": False, "game_ready": False, "steps": [],
    }
    capture_started = False
    def step(name, argv, timeout=45):
        result = run(argv, timeout)
        report["steps"].append({"stage": name, **result})
        return require_ok(result, name)
    def adb(*cmd):
        return [args.adb, "-s", args.serial, *cmd]
    try:
        devices = step("list_devices", [args.adb, "devices", "-l"])
        connected = parse_devices(devices)
        if args.serial not in connected:
            raise RuntimeError(f"Requested serial {args.serial!r} is not an authorized online ADB device: {connected}")
        report["serial"] = args.serial
        abi = step("device_abi", adb("shell", "getprop", "ro.product.cpu.abi"))
        report["device_abi"] = abi
        if abi != ABI:
            raise RuntimeError(f"Expected primary ABI {ABI}, got {abi!r}")
        report["page_size_bytes"] = int(step("device_page_size", adb("shell", "getconf", "PAGESIZE")))
        if report["page_size_bytes"] not in (4096, 16384):
            raise RuntimeError("Unexpected device page size")
        report["android_release"] = step("android_release", adb("shell", "getprop", "ro.build.version.release"))
        report["sdk_level"] = step("sdk_level", adb("shell", "getprop", "ro.build.version.sdk"))
        # This probe shares its package with a playable checkpoint. Refuse
        # even retained package data and never use replacement mode for it.
        if args.package == UNITY_PACKAGE:
            existing = step("existing_shared_package", adb("shell", "pm", "list", "packages", "-u", args.package))
            if package_installed(existing, args.package):
                raise RuntimeError("Shared Unity package already exists; use a separate diagnostic test environment")
        badging = step("candidate_identity", [args.aapt, "dump", "badging", str(apk)])
        if not diagnostic_apk_matches(badging, args.package):
            raise RuntimeError("Candidate is not the selected diagnostic package/version")
        step("clear_logcat", adb("logcat", "-c"))
        capture_started = True
        install_flags = [] if args.package == UNITY_PACKAGE else ["-r"]
        install = step("install", adb("install", *install_flags, str(apk)), timeout=120)
        if not install_success(install):
            raise RuntimeError("ADB install did not confirm Success")
        installed = step("installed_package", adb("shell", "pm", "list", "packages", args.package))
        if not package_installed(installed, args.package):
            raise RuntimeError("Installed package identity mismatch")
        identity = step("installed_version", adb("shell", "dumpsys", "package", args.package))
        expected_name, expected_code = VERSIONS[args.package]
        if not installed_version_matches(identity, expected_name, expected_code):
            raise RuntimeError(f"Installed version mismatch; expected {expected_name} ({expected_code})")
        report["installed_version_name"] = expected_name
        report["installed_version_code"] = expected_code
        report["device_test_observed"] = True
        launch = step("launcher_smoke", adb("shell", "monkey", "-p", args.package, "-c", "android.intent.category.LAUNCHER", "1"))
        if not launch_success(launch):
            raise RuntimeError("Launcher monkey did not report one injected event")
        report["pidof_after_launch"] = step("pidof", adb("shell", "pidof", args.package))
        if not valid_pid(report["pidof_after_launch"]):
            raise RuntimeError("Launcher process PID missing/invalid")
        time.sleep(2)
        report["pidof_after_stability_wait"] = step("pidof_stability", adb("shell", "pidof", args.package))
        if not valid_pid(report["pidof_after_stability_wait"]):
            raise RuntimeError("Launcher process exited during stability window")
        if not set(report["pidof_after_launch"].split()) & set(report["pidof_after_stability_wait"].split()):
            raise RuntimeError("Launcher process restarted during stability window")
        report["logcat_path"] = str(out / "logcat.txt")
        report["status"] = "PASS"
        return report
    except (RuntimeError, ValueError) as exc:
        report["error"] = str(exc)
        return report
    finally:
        # Collect only after the authorized diagnostic capture begins.
        if capture_started:
            result = run(adb("logcat", "-d", "-v", "threadtime"), timeout=45)
            (out / "logcat.txt").write_text(result["stdout"] + "\n" + result["stderr"])
            report["logcat_capture_exit"] = result["code"]
            if result["code"] != 0 and report["status"] == "PASS":
                report["status"] = "BLOCKED"
                report["error"] = "Could not capture launch/crash logcat"
            text = result["stdout"]
            report["fatal_exception_lines"] = [line for line in text.splitlines() if "FATAL EXCEPTION" in line][:30]
            report["native_fatal_lines"] = [line for line in text.splitlines() if re.search(r"Fatal signal \d+", line)][:30]
            pids = report.get("pidof_after_launch", "").split()
            java, native = target_crashes(text, args.package, pids[0] if pids else "")
            report["target_java_crashes"] = java
            report["target_native_crashes"] = native
            if java or native:
                report["status"] = "FAIL"
                report["error"] = "Target process crash markers in logcat; inspect logcat.txt"

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--apk", required=True)
    p.add_argument("--serial", required=True, help="Explicit physical Android device serial; no emulator fallback")
    p.add_argument("--out", default="build-evidence/device-smoke")
    p.add_argument("--adb", default="adb")
    p.add_argument("--aapt", default="aapt", help="Android SDK aapt for pre-install identity checks")
    p.add_argument("--package", default=PACKAGE, choices=sorted(VERSIONS), help="Verified diagnostic or Unity host probe package")
    args = p.parse_args()
    try:
        report = collect(args)
    except (RuntimeError, OSError) as exc:
        report = {"status": "BLOCKED", "classification": "NO DEVICE QA", "error": str(exc), "device_test_observed": False}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "device-smoke.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, sort_keys=True))
    return 0 if report["status"] == "PASS" else 2

if __name__ == "__main__":
    sys.exit(main())
