"""Run each builder in a fresh interpreter to avoid sharing same-named modules."""
from collections import Counter
from hashlib import sha256
import importlib
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
if not __debug__ or sys.argv[1:2] not in (["android"], ["windows"]):
    raise SystemExit("Use python tests/tmp_sampler_fixture.py android|windows [existing-output-dir]")
android = sys.argv[1] == "android"
if not android and importlib.util.find_spec("UnityPy") is None:
    # The minimal CI environment has the project's bundled UnityPy. The
    # serializer doesn't call the optional native audio or image codecs.
    from types import ModuleType
    sys.path.append(str(root / "android-builder/app/src/main/python"))
    for name in ("etcpak", "texture2ddecoder", "astc_encoder", "fmod_toolkit",
                 "brotli", "PIL", "PIL.Image", "UnityPy.UnityPyBoost"):
        sys.modules.setdefault(name, ModuleType(name))
folder = root / ("android-builder/app/src/main/python" if android else "tools/builder")
sys.path.insert(0, str(folder))
builder = importlib.import_module("gos_android_ondevice" if android else "gos_builder")
converter = builder.convert_shaders_gles3
msl = converter.msl2gles3
with patch.object(sys, "path", sys.path.copy()):
    from test_shader_glslang import tmp_pair, stages


def serialize(raw):
    # Substitute the outer bundle only. Pair conversion and Unity serialization are real.
    sub = dict(version=201806140, keywords=[], local_keywords=[], bindings=[])
    full = raw == b"full"
    family = "TextMeshPro" if full else "TextMeshPro/Mobile"
    program, stub = converter.make_gles3_subprogram(
        sub, sub, *tmp_pair(full), Counter(), family + "/Distance Field")
    assert not stub
    return converter.convert_shaders.write_subprogram(program)


def check(cache, full):
    name = "full" if full else "mobile"
    src, dst = cache / name, cache / (name + ".out")
    src.write_bytes(name.encode())
    seen = {}
    with patch.object(builder, "_convert_ab_single_pass", side_effect=serialize) as convert:
        for version, enabled in [("", False), ("OpenGL ES 3.1", True), ("OpenGL ES 3.2 vendor", True),
                                 ("OpenGL ES 3.0", False), ("3.10", False)]:
            os.environ["GOS_TMP_VERIFIED_GL_VERSION"] = version
            importlib.reload(msl)
            assert Path(msl.__file__).resolve().parent == (folder if android else root / "tools/shaders")
            assert msl.TMP_ES31 == enabled
            for _ in range(2):
                dst.unlink(missing_ok=True)
                builder._process_ab_cached(src, dst, name, cache, "fixed-fingerprint")
                output = dst.read_bytes()
                assert seen.setdefault(enabled, output) == output
                assert convert.call_count == len(seen)
            program = converter.convert_shaders.read_subprogram(output)
            code = program["code"].decode()
            explicit = full and enabled
            assert code.count("#version 310 es" if explicit else "#version 300 es") == 2
            assert [(b["name"], b["index"], b["extra"]) for b in program["bindings"]] == [
                ("_MainTex", 0, 0), ("_FaceTex", 1, 1), ("_OutlineTex", 2, 2)][:3 if full else 1]
            if len(sys.argv) == 3:
                stem = ("candidate" if explicit else "legacy") if full else "mobile"
                for ext, stage in zip(("vert", "frag"), stages(code)):
                    (Path(sys.argv[2]) / f"{stem}.{ext}").write_bytes(stage.encode())
    assert (seen[False] != seen[True]) == full
    print(*(sha256(output).hexdigest() for output in seen.values()))


with tempfile.TemporaryDirectory() as tmp:
    check(Path(tmp), True)
    check(Path(tmp), False)
