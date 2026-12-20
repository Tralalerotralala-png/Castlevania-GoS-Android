"""Compile the launcher and run filesystem and address-layout checks on a test emulator."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import secrets
import subprocess
import tempfile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True, help="ADB target for the x86_64 test emulator")
    parser.add_argument("--adb", default="adb")
    parser.add_argument("--sdk", type=Path, default=os.environ.get("ANDROID_HOME"))
    parser.add_argument("--build-tools", default="35.0.0")
    parser.add_argument("--api", default="35")
    args = parser.parse_args()
    if not args.sdk:
        parser.error("set ANDROID_HOME or provide --sdk")

    adb = [args.adb, "-s", args.serial]
    if subprocess.check_output(adb + ["shell", "uname", "-m"]).strip() != b"x86_64":
        parser.error("the address-layout fixture requires a 64-bit x86 emulator")

    tests = Path(__file__).resolve().parent
    source = tests.parent / "src/main/java/org/gosrecomp/bootstrap"
    sdk = args.sdk / "platforms" / ("android-" + args.api) / "android.jar"
    d8 = args.sdk / "build-tools" / args.build_tools / "lib/d8.jar"
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        classes = base / "classes"
        classes.mkdir()
        subprocess.run(["javac", "-source", "8", "-target", "8", "-encoding", "UTF-8",
                        "-classpath", sdk, "-d", classes, *sorted(source.glob("*.java")),
                        tests / "BootstrapTest.java", tests / "NativeBridgeLayoutTest.java"], check=True)
        subprocess.run(["jar", "cf", base / "tests.jar", "-C", classes, "."], check=True)
        archive = base / "tests.zip"
        subprocess.run(["java", "-cp", d8, "com.android.tools.r8.D8", "--lib", sdk, "--min-api",
                        "26", "--output", archive, base / "tests.jar"], check=True)
        remote = "/data/local/tmp/gos-tests-" + secrets.token_hex(8) + ".zip"
        try:
            subprocess.run(adb + ["push", str(archive), remote], check=True)
            subprocess.run(adb + ["shell", "chmod", "444", remote], check=True)
            for test in ("BootstrapTest", "NativeBridgeLayoutTest"):
                command = (f"CLASSPATH={remote} app_process -Djava.io.tmpdir=/data/local/tmp "
                           f"/system/bin org.gosrecomp.bootstrap.{test}")
                subprocess.run(adb + ["shell", command], check=True, timeout=90)
        finally:
            subprocess.run(adb + ["shell", "rm", "-f", remote], check=True)


if __name__ == "__main__":
    main()
