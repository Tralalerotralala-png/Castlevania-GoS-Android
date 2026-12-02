from pathlib import Path
import sys
import os
import hashlib
import subprocess

root = Path(os.environ["GOS_PRIVATE_ROOT"])
work = Path(__file__).resolve().parent
sys.path.insert(0, str(root / "GoS-Hub-CopyStd-V6/GoS-Hub-CopyStd-V6"))
import world_shader_candidate as shaders
from world_uv import patch_combined

shaders.deps(root)
stage = root / "build-m3/raw_stage/ab"
source, = stage.glob("package_7e971*.ab")
target = work / "hub-variant" / source.name
if not target.exists():
    rows = shaders.scan_file(source, source.name)
    row, = [r for r in rows if r["shader"] == "Hidden/PostProcessing/Uber" and r["sampler"] == "_MainTex"]
    print(shaders.patch_file(source, target, row))
print(target.name, shaders.sha(source), shaders.sha(target))
if sys.argv[1:] == ["install"]:
    adb = [os.environ.get("ADB", "adb")]
    if os.environ.get("ANDROID_SERIAL"):
        adb += ["-s", os.environ["ANDROID_SERIAL"]]
    def run(*args):
        return subprocess.check_output([*adb, *map(str, args)], text=True).strip()
    pkg = "org.gosrecomp.unityhostprobe"
    remote = f"/sdcard/Android/data/{pkg}/files/data/cache/ab/{source.name}"
    installed = run("shell", "sha256sum", remote).split()[0]
    if installed != shaders.sha(source):
        raise SystemExit("On-device baseline differs from preserved source")
    print(run("push", target, remote + ".gos-stage"))
    if run("shell", "sha256sum", remote + ".gos-stage").split()[0] != shaders.sha(target):
        raise SystemExit("Staged transfer digest mismatch")
    run("shell", "am", "force-stop", pkg)
    run("shell", "mv", remote + ".gos-stage", remote)
    print(run("shell", "am", "start", "-W", "-n", pkg + "/com.unity3d.player.UnityPlayerActivity"))
