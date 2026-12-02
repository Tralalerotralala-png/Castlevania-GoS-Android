from pathlib import Path
import io
import os
import subprocess
import sys
from PIL import Image

adb = [os.environ.get("ADB", "adb")]
if os.environ.get("ANDROID_SERIAL"):
    adb += ["-s", os.environ["ANDROID_SERIAL"]]
work = Path(__file__).resolve().parent
pkg = "org.gosrecomp.unityhostprobe"
def shell(*args):
    return subprocess.check_output([*adb, "shell", *args], text=True, errors="replace").strip()

def foreground():
    state = shell("dumpsys", "activity", "activities")
    return any(pkg in row and "topResumedActivity=" in row for row in state.splitlines())

if not foreground():
    sys.exit("Game is not in foreground")
if sys.argv[1] == "tap":
    print(shell("input", "tap", sys.argv[2], sys.argv[3]))
elif sys.argv[1] == "capture":
    raw = subprocess.check_output([*adb, "exec-out", "screencap", "-p"])
    img = Image.open(io.BytesIO(raw))
    print(img.size)
    (work / (sys.argv[2] + ".png")).write_bytes(raw)
    img.thumbnail((1000, 580))
    img.convert("RGB").save(work / "preview.jpg", quality=87)
