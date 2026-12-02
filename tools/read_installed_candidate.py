"""Compare a local candidate and a single installed base APK using read-only ADB."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from device_smoke import apk_digest
from verify_device_acceptance import PACKAGES


def collect(shell, package, expected):
    sdk = shell("getprop", "ro.build.version.sdk")
    try:
        page = shell("getconf", "PAGE_SIZE")
    except subprocess.CalledProcessError as exc:
        if exc.returncode != 127:
            raise
        # Android Pie can omit getconf. The base-page mapping of the grep
        # executable reports its kernel page size in KiB via procfs.
        line = shell("grep", "-m", "1", "^KernelPageSize:", "/proc/self/smaps")
        match = re.fullmatch(r"KernelPageSize:\s+([1-9][0-9]*) kB", line)
        if not match:
            raise ValueError("Kernel page size unavailable")
        page = str(int(match[1]) * 1024)
    abis = shell("getprop", "ro.product.cpu.abilist").split(",")
    if not sdk.isdecimal() or not page.isdecimal():
        raise ValueError("Android platform query failed")
    report = {"package": package, "sdk": int(sdk), "page_size": int(page),
              "arm64_supported": "arm64-v8a" in abis, "candidate_sha256": expected}
    paths = shell("pm", "path", package).splitlines()
    if not paths:
        return {**report, "result": "no_package_path"}
    if len(paths) > 1:
        return {**report, "result": "split_installation"}
    match = re.fullmatch(r"package:(/data/app/[A-Za-z0-9_./=+~-]+/base\.apk)", paths[0])
    if not match or ".." in match[1].split("/"):
        raise ValueError("Unexpected package path")
    path = match[1]
    fields = shell("sha256sum", path).split()
    if len(fields) != 2 or fields[1] != path or not re.fullmatch("[0-9a-f]{64}", fields[0]):
        raise ValueError("Installed APK digest unavailable")
    return {**report, "installed_sha256": fields[0],
            "result": "match" if fields[0] == expected else "different_apk"}


def unity_presentation(shell, package):
    """Report compositor timing evidence without inferring visible game content."""
    layers = shell("dumpsys", "SurfaceFlinger", "--list").splitlines()
    pattern = re.escape("SurfaceView - " + package + "/com.unity3d.player.UnityPlayerActivity")
    matches = [name for name in layers if re.fullmatch(pattern + r"#\d+", name)]
    if len(matches) != 1:
        return "unity_layer_unresolved"
    # ADB passes remote arguments through the Android shell. The name above
    # is allowlisted and must remain a single argument including its spaces.
    rows = shell("dumpsys", "SurfaceFlinger", "--latency", "'" + matches[0] + "'").splitlines()
    if rows and re.fullmatch(r"Total number of currently running services:\s*\d+", rows[0]):
        rows = rows[1:]
    if not rows or not rows[0].isdigit():
        return "timing_unavailable"
    for row in rows[1:]:
        fields = row.split()
        if (len(fields) == 3 and all(value.isdigit() for value in fields)
                and 0 < int(fields[1]) < 2**63 - 1):
            return "presentation_timestamp_observed"
    return "no_presentation_timestamp_observed"


def read_shell(adb, *command):
    result = subprocess.run([*adb, "shell", *command], capture_output=True,
                            timeout=180, text=True)
    if (command[:2] == ("pm", "path") and result.returncode == 1
            and not result.stdout.strip() and not result.stderr.strip()):
        return ""
    result.check_returncode()
    return result.stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path, help="Local candidate APK to compare")
    parser.add_argument("--package", choices=sorted(PACKAGES), default="org.gosrecomp.android")
    parser.add_argument("--adb", default="adb")
    parser.add_argument("--serial", help="Select a target if more than one is connected")
    parser.add_argument("--unity-presentation", action="store_true",
                        help="Check Android Pie Unity surface timing after an identity match")
    args = parser.parse_args()
    adb = [args.adb] + (["-s", args.serial] if args.serial else [])

    try:
        target = subprocess.run([*adb, "get-serialno"], capture_output=True, timeout=15,
                                check=True, text=True).stdout.strip()
        if not target or target == "unknown" or any(c.isspace() for c in target):
            raise ValueError("No unique ADB target")
        adb = [args.adb, "-s", target]
        def shell(*command):
            return read_shell(adb, *command)

        report = collect(shell, args.package, apk_digest(args.apk))
        if args.unity_presentation and report["result"] == "match":
            try:
                report["unity_presentation"] = unity_presentation(shell, args.package)
            except subprocess.SubprocessError:
                report["unity_presentation"] = "timing_unavailable"
    except (OSError, subprocess.SubprocessError, ValueError):
        print("Readback failed. Check the APK, authorized ADB target and package access.", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0 if report["result"] == "match" else 1


if __name__ == "__main__":
    sys.exit(main())
