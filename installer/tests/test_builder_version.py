"""Keep the visible desktop and Android builder identities in sync."""
from __future__ import annotations

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]


class BuilderVersionTests(unittest.TestCase):
    def test_desktop_and_android_builder_versions_are_visible_and_match(self):
        desktop_init = (ROOT / "installer" / "gos_setup" / "__init__.py").read_text(encoding="utf-8")
        desktop_version = re.search(r'^__version__\s*=\s*["\']([^"\']+)', desktop_init, re.M)
        self.assertIsNotNone(desktop_version)
        version = desktop_version.group(1)

        gui = (ROOT / "installer" / "gos_setup" / "gui.py").read_text(encoding="utf-8")
        self.assertIn('text=f"BUILDER VERSION  {INSTALLER_VERSION}"', gui)
        self.assertIn('root.title(f"GoSRecomp · Android Setup · Builder v{INSTALLER_VERSION}")', gui)

        gradle = (ROOT / "android-builder" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
        android_version = re.search(r'\bversionName\s*=\s*"([^"]+)"', gradle)
        self.assertIsNotNone(android_version)
        self.assertEqual(version, android_version.group(1))
        self.assertRegex(gradle, r"buildFeatures\s*\{[\s\S]*?buildConfig\s*=\s*true")

        activity = (ROOT / "android-builder" / "app" / "src" / "main" / "java" / "org" / "gosrecomp" / "builder" / "MainActivity.java").read_text(encoding="utf-8")
        self.assertIn('"BUILDER VERSION  " + BuildConfig.VERSION_NAME', activity)

    def test_portable_readme_names_same_builder_version(self):
        text = (ROOT / "installer" / "tools" / "package_portable.py").read_text(encoding="utf-8")
        version = (ROOT / "installer/gos_setup/__init__.py").read_text(encoding="utf-8").split('__version__ = "')[1].split('"')[0]
        self.assertIn(f"Builder v{version}", text)
        self.assertIn(f"BUILDER VERSION {version}", text)


if __name__ == "__main__":
    unittest.main()
