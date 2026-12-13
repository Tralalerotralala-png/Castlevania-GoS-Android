#!/usr/bin/env python3
"""Compile and execute real Java host checks; Android Activity needs the Android SDK."""
from __future__ import annotations

import argparse
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-module", action="store_true", help="Use the installed JDK compiler module when javac launcher is unavailable")
    parser.add_argument("--host-api", action="store_true", help="Local diagnostic only: source/target 8 against the current JDK API instead of --release 8")
    args = parser.parse_args()
    java_home = Path(os.environ.get("JAVA_HOME", "/usr/lib/jvm/java-21-openjdk-amd64"))
    java = shutil.which("java") or str(java_home / "bin/java")
    javac = shutil.which("javac")
    compiler = [java, "-m", "jdk.compiler/com.sun.tools.javac.Main"] if args.compiler_module else ([javac] if javac else None)
    if compiler is None:
        parser.error("A JDK with javac is required; no test has run")
    module = Path(__file__).resolve().parents[1]
    source = module / "src/main/java/org/gosrecomp/bootstrap"
    files = [source / (name + ".java") for name in ("GamepadKeys", "AssetIndex", "ApkPayloadSource", "AssetBootstrap", "PayloadStamp", "BootstrapGate", "ResumeWatchdog", "SaveArchive")]
    files.append(module / "tests/BootstrapTest.java")
    # Android's Files.getFileStore always throws SecurityException; desktop tests alone cannot catch it.
    for launcher in (source / "AssetBootstrap.java", module.parents[1] / "tools/local_checkpoint/PrepareActivity.java"):
        code = launcher.read_text(encoding="utf-8")
        if re.search(r"Files\s*\.\s*getFileStore\s*\(\s*[^)\s]", code):
            raise RuntimeError(f"Android-restricted storage lookup in {launcher.name}")
    print("PASS Android storage API source guard (both importers)")
    with tempfile.TemporaryDirectory(prefix="gos-bootstrap-classes-") as directory:
        version = ["-source", "8", "-target", "8"] if args.host_api else ["--release", "8"]
        subprocess.run(compiler + version + ["-encoding", "UTF-8", "-d", directory] + list(map(str, files)), check=True)
        subprocess.run([java, "-cp", directory, "org.gosrecomp.bootstrap.BootstrapTest"], check=True)
    if args.host_api:
        print("Java 8 syntax/bytecode checked against host APIs; Java 8 API compatibility still requires --release 8 in CI.")


if __name__ == "__main__":
    main()
