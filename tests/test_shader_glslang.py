from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools" / "shaders"))
import msl2gles3  # noqa: E402


def tmp_pair(full=True):
    """Use the real MSL parser and rewriter, including a shared atlas sampler."""
    atlas = "texture2d<float, access::sample> _MainTex [[texture(7)]]"
    vertex = msl2gles3.parse_msl("""
        struct VOut { float4 pos [[position]]; };
        vertex VOut xlatMtlMain(uint id [[vertex_id]], """ + atlas + """) {
            VOut output;
            output.pos = float4(float(id == 1u) * 4.0 - 1.0,
                                float(id == 2u) * 4.0 - 1.0, 0.0, 1.0);
            return output;
        }""")
    names = ["_MainTex", "_FaceTex", "_OutlineTex"] if full else ["_MainTex"]
    args = [atlas] + [atlas.replace("_MainTex", n).replace("(7)", f"({i})")
                      for i, n in enumerate(names[1:])]
    if full:
        args.append("constant Params& params [[buffer(0)]]")
    samples = ", ".join(f"{n}.sample(s, float2(0.5)).{channel}"
                        for n, channel in zip(names, ("r", "g", "b")))
    fragment = msl2gles3.parse_msl(
        "struct FOut { float4 col [[color(0)]]; };\n"
        "struct Params { float4 values[52]; };\n"
        "fragment FOut xlatMtlMain(sampler s [[sampler(0)]], " + ", ".join(args) + ") {\n"
        "FOut output; output.col = float4(" + samples +
        (", 1.0)" if full else ", 0.0, 0.0, 1.0)") +
        (" + params.values[int(mtl_FragCoord.x) % 52]" if full else "") +
        "; return output; }")
    return vertex, fragment


def stages(code):
    vs, fs = code.split("#ifdef FRAGMENT\n")
    return vs.split("#ifdef VERTEX\n")[1].rsplit("#endif", 1)[0], fs.rsplit("#endif", 1)[0]


def sampler_probe(version):
    declarations = [f"#version {version} es", "precision highp float;",
                    msl2gles3._select_helpers(""), "uniform vec4 values[52];"]
    declarations.extend(f"UNITY_LOCATION({i}) uniform sampler2D tex{i};" for i in range(3))
    declarations.append("out vec4 color; void main(){color=values[int(gl_FragCoord.x)%52];")
    declarations.extend(f"color += texture(tex{i}, vec2(0.5));" for i in range(3))
    return "\n".join(declarations + ["}"])


class ShaderGlslangTests(unittest.TestCase):
    def test_link_emitted_tmp_and_control(self):
        tool = shutil.which("glslangValidator") or shutil.which("glslang")
        if not tool:
            if os.environ.get("PORTKIT_REQUIRE_GLSLANG") == "1":
                self.fail("missing GLSL compiler")
            self.skipTest("missing GLSL compiler")
        with tempfile.TemporaryDirectory() as td:
            vert, frag = Path(td)/"tmp.vert", Path(td)/"tmp.frag"
            for enabled in (False, True):
                for family in ("TextMeshPro", "TextMeshPro Fixed", "TextMeshPro/Mobile"):
                    full = family != "TextMeshPro/Mobile"
                    units = {"_MainTex": 0, "_FaceTex": 1, "_OutlineTex": 2}
                    with patch.object(msl2gles3, "TMP_ES31", enabled):
                        code = msl2gles3.emit_pair_gles3(*tmp_pair(full), units, family + "/Distance Field")
                    explicit = enabled and full
                    self.assertEqual(code.count("#version 310 es" if explicit else "#version 300 es"), 2)
                    for name, i in units.items():
                        prefix = f"layout(location = {i})" if explicit else f"UNITY_LOCATION({i})"
                        self.assertEqual(code.count(f"{prefix} uniform sampler2D {name};"),
                                         2 if i == 0 else int(full))
                    for file, stage in zip((vert, frag), stages(code)):
                        file.write_text(stage.replace("UNITY_SUPPORTS_UNIFORM_LOCATION 1",
                                                      "UNITY_SUPPORTS_UNIFORM_LOCATION 0"), encoding="utf8")
                    result = subprocess.run([tool, "-l", str(vert), str(frag)], capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_representative_translated_stages_validate(self):
        tool = shutil.which("glslangValidator") or shutil.which("glslang")
        if not tool:
            if os.environ.get("PORTKIT_REQUIRE_GLSLANG") == "1":
                self.fail("glslangValidator is required for this gate")
            self.skipTest("glslangValidator is not installed")
        helper_text = msl2gles3._select_helpers("_sel(a,b,c); _safe_rsqrt(x); _sanitize_out(v);")
        self.assertIn("_sel", helper_text)
        vertex = """#version 300 es
        layout(location=0) in vec3 a_position;
        void main() { gl_Position = vec4(a_position, 1.0); }
        """
        fragment = """#version 300 es
        precision highp float;
        out vec4 fragColor;
        void main() { fragColor = vec4(0.5, 0.25, 0.75, 1.0); }
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            v = root / "stage.vert"
            f = root / "stage.frag"
            v.write_text(vertex, encoding="utf-8")
            f.write_text(fragment, encoding="utf-8")
            for stage, path in (("vert", v), ("frag", f)):
                result = subprocess.run([tool, "-S", stage, str(path)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for version in (300, 310):
                f.write_text(sampler_probe(version), encoding="utf-8")
                result = subprocess.run([tool, "-S", "frag", str(f)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
