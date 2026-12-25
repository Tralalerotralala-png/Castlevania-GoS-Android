"""Optional local trace. Only synthetic inputs belong in CI or the repository."""
import argparse
from hashlib import sha256
import importlib
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

import UnityPy
import lz4.block

parser = argparse.ArgumentParser()
parser.add_argument("target", choices=("android", "windows"))
parser.add_argument("ipa", type=Path)
args = parser.parse_args()
if not __debug__:
    parser.error("Run without -O so binding assertions are active")
compiler = shutil.which("glslangValidator") or shutil.which("glslang")
if not compiler:
    parser.error("glslang is required")
android = args.target == "android"
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / ("android-builder/app/src/main/python" if android else "tools/builder")))
builder = importlib.import_module("gos_android_ondevice" if android else "gos_builder")
from test_shader_glslang import stages
import gles3_rewrite
import shader_blob

converter = builder.convert_shaders_gles3
codec = converter.convert_shaders
print(gles3_rewrite.rewrite_body_to_glsl.__module__, shader_blob.write_entries.__module__)
families = {"TextMeshPro/Distance Field", "TextMeshPro Fixed/Distance Field",
            "TextMeshPro/Mobile/Distance Field"}
with tempfile.TemporaryDirectory() as td:
    scratch = Path(td)
    src, dst = scratch / "source.assets", scratch / "globalgamemanagers.assets"
    with zipfile.ZipFile(args.ipa) as archive:
        src.write_bytes(archive.read("Payload/castlevania.app/Data/globalgamemanagers.assets"))
    builder._convert_core_shader_asset(src, dst, None)
    vert, frag = scratch / "stage.vert", scratch / "stage.frag"
    # Round-trip the one data member with each builder's packaging rules. No APK or key.
    member = "assets/bin/Data/" + dst.name
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        stored = builder._should_store(member)
        if android and stored:
            archive.writestr(builder._aligned_zipinfo(archive, member, align=4), dst.read_bytes())
        else:
            archive.write(dst, member, compress_type=zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(output) as archive:
        packaged = archive.read(member)
    assert packaged == dst.read_bytes()
    for obj in UnityPy.load(packaged).objects:
        if obj.type.name != "Shader":
            continue
        shader = obj.read()
        name = shader.m_ParsedForm.m_Name
        if name not in families:
            continue
        families.remove(name)
        data = lz4.block.decompress(bytes(shader.compressedBlob),
                                    uncompressed_size=shader.decompressedLengths[0][0])
        entries = codec.read_entries(data)
        distinct = set()
        bindings = set()
        for offset, size, _ in entries:
            program = codec.read_subprogram(data[offset:offset + size])
            code = program["code"].decode()
            explicit = converter.msl2gles3.TMP_ES31 and "/Mobile/" not in name
            assert code.count("#version 310 es" if explicit else "#version 300 es") == 2
            for b in program["bindings"]:
                unit = b["index"]
                assert unit == b["extra"]
                prefix = f"layout(location = {unit})" if explicit else f"UNITY_LOCATION({unit})"
                assert any(line.startswith(prefix + " uniform ") and line.endswith(" " + b["name"] + ";")
                           for line in code.splitlines())
                bindings.add((unit, b["name"]))
            if code in distinct:
                continue
            distinct.add(code)
            for path, stage in zip((vert, frag), stages(code)):
                path.write_bytes(stage.encode())
            result = subprocess.run([compiler, "-l", str(vert), str(frag)],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if result.returncode:
                raise RuntimeError(f"{name} at {offset}: {result.stdout}")
        assert distinct and (0, "_MainTex") in bindings
        print(name, len(entries), len(distinct), sha256(data).hexdigest()[:12], sorted(bindings))
    assert not families, families
