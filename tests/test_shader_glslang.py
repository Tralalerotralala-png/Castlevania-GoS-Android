from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools" / "shaders"))
import msl2gles3  # noqa: E402


def sampler_probe(version):
    declarations = [f"#version {version} es", "precision highp float;",
                    msl2gles3._select_helpers(""), "uniform vec4 values[52];"]
    declarations.extend(f"UNITY_LOCATION({i}) uniform sampler2D tex{i};" for i in range(3))
    declarations.append("out vec4 color; void main(){color=values[int(gl_FragCoord.x)%52];")
    declarations.extend(f"color += texture(tex{i}, vec2(0.5));" for i in range(3))
    return "\n".join(declarations + ["}"])


class ShaderGlslangTests(unittest.TestCase):
    def test_representative_translated_stages_validate(self):
        tool = shutil.which("glslangValidator")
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
