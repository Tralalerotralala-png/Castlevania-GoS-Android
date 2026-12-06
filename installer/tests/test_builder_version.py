"""Keep the visible desktop and Android builder identities in sync."""
from __future__ import annotations

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]


class BuilderVersionTests(unittest.TestCase):
    def test_desktop_and_android_builder_versions_are_visible_and_match(self):
        init = (ROOT / "installer" / "gos_setup" / "__init__.py").read_text(encoding="utf-8")
        match = re.search(r'^__version__\s*=\s*["\']([^"\']+)', init, re.M)
        self.assertIsNotNone(match)
        version = match.group(1)
        gui = (ROOT / "installer" / "gos_setup" / "gui.py").read_text(encoding="utf-8")
        self.assertIn('text=f"BUILDER VERSION  {INSTALLER_VERSION}"', gui)
        self.assertIn('root.title(f"GoSRecomp · Android Setup · Builder v{INSTALLER_VERSION}")', gui)
        gradle = (ROOT / "android-builder" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
        android = re.search(r'\bversionName\s*=\s*"([^"]+)"', gradle)
        self.assertIsNotNone(android)
        self.assertEqual(version, android.group(1))
        self.assertRegex(gradle, r"buildFeatures\s*\{[\s\S]*?buildConfig\s*=\s*true")
        java = (ROOT / "android-builder" / "app" / "src" / "main" / "java" / "org" / "gosrecomp" / "builder" / "MainActivity.java").read_text(encoding="utf-8")
        self.assertIn('"BUILDER VERSION  " + BuildConfig.VERSION_NAME', java)


if __name__ == "__main__":
    unittest.main()
