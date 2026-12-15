# Windows builds must be produced on Windows; PyInstaller is not a cross-compiler.
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

builder_dir = Path(SPECPATH)
shader_dir = builder_dir.parent / "shaders"

datas, binaries, hiddenimports = collect_all("UnityPy")
for _rs_pkg in ("gles3_rewrite_rs", "shader_blob_rs"):
    try:
        _d, _b, _h = collect_all(_rs_pkg)
        datas += _d
        binaries += _b
        hiddenimports += _h
    except Exception:
        pass
hiddenimports += [
    "convert_shaders_gles3",
    "convert_shaders",
    "gles3_rewrite",
    "msl2gles3",
    "msl2hlsl",
    "shader_blob",
    "lz4",
    "lz4.block",
    "PIL",
    "PIL.Image",
]

a = Analysis(
    [str(builder_dir / "gos_builder.py")],
    pathex=[str(builder_dir), str(shader_dir), str(builder_dir.parents[1] / "android-builder/app/src/main/python")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "numpy", "matplotlib", "tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], [], [],
    name="gos_builder",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False, upx=False, console=True, exclude_binaries=True,
)
coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False, upx=False, name="gos_builder",
)
