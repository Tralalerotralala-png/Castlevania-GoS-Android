"""Source/merged manifest preservation and rejection checks; no Android run implied."""
from pathlib import Path
import importlib.util
import unittest

SPEC = importlib.util.spec_from_file_location("prepare_bootstrap_manifest", Path(__file__).resolve().parents[1] / "tools/prepare_bootstrap_manifest.py")
manifest = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(manifest)

SOURCE = b'''<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="org.gos.test">
<uses-sdk android:minSdkVersion="26"/><uses-permission android:name="android.permission.VIBRATE"/>
<application android:name="org.example.KeepApplication" android:label="Keep label">
<meta-data android:name="unity.build-id" android:value="keep"/>
<activity android:name="com.unity3d.player.UnityPlayerActivity" android:screenOrientation="sensorLandscape" android:exported="true">
<meta-data android:name="unityplayer.UnityActivity" android:value="true"/>
<intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter>
</activity></application></manifest>'''


class BootstrapManifestTests(unittest.TestCase):
    def test_preserves_application_metadata_permissions_and_orientation(self):
        result = manifest.prepare(SOURCE)
        self.assertTrue(manifest.validate(result, require_sdk=True))
        _, root, app = manifest.parse(result)
        self.assertEqual(manifest.attribute(app, "name"), "org.example.KeepApplication")
        self.assertEqual(manifest.attribute(app, "label"), "Keep label")
        self.assertEqual(manifest.attribute(app, "appCategory"), "game")
        self.assertEqual(manifest.attribute(app, "isGame"), "true")
        self.assertEqual(len(manifest.children(root, "uses-permission")), 1)
        self.assertIn(b'unity.build-id', result)
        self.assertIn(b'unityplayer.UnityActivity', result)
        boot = [n for n in manifest.children(app, "activity") if manifest.attribute(n, "name") == manifest.BOOTSTRAP][0]
        self.assertEqual(manifest.attribute(boot, "screenOrientation"), "sensorLandscape")

    def test_merged_manifest_cannot_drop_game_category(self):
        result = manifest.prepare(SOURCE)
        for replacement in (b'', b'android:appCategory="productivity"'):
            with self.assertRaisesRegex(ValueError, "game classification"):
                manifest.validate(result.replace(b'android:appCategory="game"', replacement), require_sdk=True)

    def test_retains_oem_game_mode_interventions(self):
        result = manifest.prepare(SOURCE)
        _, _, app = manifest.parse(result)
        self.assertEqual(manifest.attribute(app, "largeHeap"), "true")
        for activity in manifest.children(app, "activity"):
            self.assertEqual(set(manifest.attribute(activity, "configChanges").split("|")),
                             set("mcc|mnc|locale|touchscreen|keyboard|keyboardHidden|navigation|orientation|screenLayout|uiMode|screenSize|smallestScreenSize|layoutDirection|density|fontScale".split("|")))
        self.assertIn(b'android.game_mode_config', result)
        self.assertIn(b'@xml/game_mode_config', result)
        self.assertNotIn(b'supportsPerformanceGameMode', result)
        self.assertNotIn(b'supportsBatteryGameMode', result)

    def test_rejects_repeat_preparation(self):
        with self.assertRaises(ValueError):
            manifest.prepare(manifest.prepare(SOURCE))

    def test_rejects_extra_launcher(self):
        extra = b'<activity android:name=".Other"><intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter></activity>'
        with self.assertRaises(ValueError):
            manifest.prepare(SOURCE.replace(b'</application>', extra + b'</application>'))

    def test_rejects_unity_alias(self):
        alias = b'<activity-alias android:name=".Other" android:targetActivity="com.unity3d.player.UnityPlayerActivity"/>'
        with self.assertRaises(ValueError):
            manifest.prepare(SOURCE.replace(b'</application>', alias + b'</application>'))

    def test_rejects_separate_unity_process(self):
        with self.assertRaises(ValueError):
            manifest.prepare(SOURCE.replace(b'android:screenOrientation=', b'android:process=":game" android:screenOrientation='))

    def test_rejects_disabled_application(self):
        with self.assertRaises(ValueError):
            manifest.prepare(SOURCE.replace(b'<application ', b'<application android:enabled="false" '))

    def test_rejects_legacy_min_sdk(self):
        with self.assertRaises(ValueError):
            manifest.prepare(SOURCE.replace(b'minSdkVersion="26"', b'minSdkVersion="25"'))

    def test_source_can_omit_sdk_but_merged_must_prove_it(self):
        without = SOURCE.replace(b'<uses-sdk android:minSdkVersion="26"/>', b'')
        result = manifest.prepare(without)
        with self.assertRaises(ValueError):
            manifest.validate(result, require_sdk=True)

    def test_rejects_complex_launch_filter(self):
        with self.assertRaises(ValueError):
            manifest.prepare(SOURCE.replace(b'<intent-filter>', b'<intent-filter android:priority="1">'))

    def test_rejects_dtd_and_entities(self):
        with self.assertRaises(ValueError):
            manifest.prepare(b'<!DOCTYPE manifest [<!ENTITY x "x">]>' + SOURCE)
        with self.assertRaises(ValueError):
            manifest.prepare(('<!DOCTYPE manifest [<!ENTITY x "x">]>' + SOURCE.decode()).encode("utf-16"))

    def test_verification_catches_export_bypass(self):
        result = manifest.prepare(SOURCE)
        with self.assertRaises(ValueError):
            manifest.validate(result.replace(b'android:exported="false"', b'android:exported="true"'), require_sdk=True)

    def test_additional_unity_filters_are_not_discarded(self):
        with self.assertRaises(ValueError):
            manifest.prepare(SOURCE.replace(b'</activity>', b'<intent-filter><action android:name="custom.action"/></intent-filter></activity>'))


if __name__ == "__main__":
    unittest.main()
