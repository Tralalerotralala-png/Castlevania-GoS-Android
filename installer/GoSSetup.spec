# Windows builds must be produced on Windows; PyInstaller is not a cross-compiler.
from pathlib import Path
from PyInstaller.utils.hooks import copy_metadata

root = Path(SPECPATH)
# tkinterdnd2 0.7.0 provides an official PyInstaller entry-point hook that
# selects the matching OS/CPU/Tcl binaries. Do not recursively bundle a workspace.
a = Analysis(
    [str(root / "GoSSetup.py")],
    pathex=[str(root)],
    binaries=[],
    datas=copy_metadata("tkinterdnd2"),
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "numpy", "matplotlib"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], [], [],
    name="GoSSetup", debug=False, bootloader_ignore_signals=False,
    strip=False, upx=False, console=False, exclude_binaries=True,
)
coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False, upx=False, name="GoSSetup",
)
