"""Stage a Windows provider with the tested large-APK aligner in a new directory."""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gos_setup.common import sha256_file, write_json
from gos_setup.provider import load_provider


# Android SDK Build Tools 35.0.0 for Windows. Keep its DLL separate from aapt2.
FILES = {
    "zipalign.exe": "aa2475ce201962b871fb8daec020da03fd6292c9c1f422cd0fe2e39b20d4f673",
    "libwinpthread-1.dll": "c8544462f6129139a4ccd1739afdaf8e93e73c9602b4a5f2610a30ecbc08f36b",
}


def stage(source: Path, build_tools: Path, output: Path) -> None:
    provider = load_provider(source / "default.json")
    for name, digest in FILES.items():
        if sha256_file(build_tools / name) != digest:
            raise ValueError(f"Expected Windows Build Tools 35.0.0 for {name}")
    manifest = provider.manifest
    files = manifest["files"]
    old = manifest["tools"]["zipalign"]
    target = "tools/zipalign-35/zipalign.exe"
    if old == target or any(n.lower().startswith("tools/zipalign-35/") for n in files):
        raise ValueError("Provider already has a zipalign-35 directory")
    output.mkdir(parents=True, exist_ok=False)
    manifest["tools"]["zipalign"] = target
    if old not in manifest["tools"].values() and old != manifest["command"][0]:
        del files[old]
    for name in files:
        dest = output / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(provider.root / name, dest)
    (output / target).parent.mkdir(parents=True)
    for name, digest in FILES.items():
        relative = "tools/zipalign-35/" + name
        shutil.copy2(build_tools / name, output / relative)
        files[relative] = digest
    write_json(output / "default.json", manifest)
    load_provider(output / "default.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("build_tools", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    stage(args.source, args.build_tools, args.output)
