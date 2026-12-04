# Unit tests for the single supported iOS 1.4.2 / iOS 1.4.2 GoSSetup profile.
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from gos_setup import donor, provider


class ios142ProfileTests(unittest.TestCase):
    def test_ios142_policy_is_the_only_supported_profile(self) -> None:
        policy = donor.policy_for_profile("ios-1.4.2")
        self.assertEqual(policy.profile_id, "ios-1.4.2")
        self.assertEqual(policy.version, "1.4.2")
        self.assertEqual(policy.build, "101")
        self.assertEqual(
            policy.framework_sha256,
            "f331e11ebefafb926135003a1b101b23bbd2ec278f586ffbe1a0be23301c1ffb",
        )
        self.assertEqual(
            policy.metadata_sha256,
            "d24ac3c50cdcef981d69519ef7f695be39763472495708efcbee5a6cf8df3250",
        )
        self.assertIn(
            "7405318fbf7dd777b55243f4ca513020230edd60ccc907dee3d6d2d084f6c528",
            policy.framework_sha256s,
        )
        self.assertEqual(donor.DonorPolicy().profile_id, "ios-1.4.2")
        self.assertEqual(donor.SUPPORTED_POLICIES, (donor.IOS142_POLICY,))
        self.assertEqual(provider.SUPPORTED_PROFILES, ("ios-1.4.2",))
        with self.assertRaises(donor.DonorError):
            donor.policy_for_profile("ios-9.9.9-unknown")

    def test_provider_loader_accepts_only_ios142(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gos-b101-prov-") as td:
            root = Path(td)
            files = {}
            tools = {}
            for name in ("java", "keytool", "zipalign", "apksigner_jar", "aapt2"):
                rel = f"tools/{name}.bin"
                fp = root / rel
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_bytes(f"stub-{name}".encode("ascii"))
                files[rel] = hashlib.sha256(fp.read_bytes()).hexdigest()
                tools[name] = rel
            runner = root / "run_provider.exe"
            runner.write_bytes(b"stub-runner")
            files["run_provider.exe"] = hashlib.sha256(runner.read_bytes()).hexdigest()
            manifest = {
                "schema": 1,
                "enabled": True,
                "kind": "original-image",
                "profile_id": "ios-1.4.2",
                "package_id": "org.gosrecomp.android",
                "output_kind": "self-contained-apk",
                "id": "ios142-local-test",
                "version": "1.4.2-v7.2",
                "files": files,
                "tools": tools,
                "command": ["run_provider.exe", "--request", "{request}", "--result", "{result}"],
            }
            manifest_path = root / "provider.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            loaded = provider.load_provider(manifest_path)
            self.assertEqual(loaded.profile_id, "ios-1.4.2")

    def test_provider_rejects_retired_profile(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gos-retired-prov-") as td:
            root = Path(td)
            manifest = {
                "schema": 1, "enabled": True, "kind": "original-image",
                "profile_id": "retired-profile", "package_id": "org.gosrecomp.android",
            }
            path = root / "provider.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(provider.SetupError):
                provider.load_provider(path)


if __name__ == "__main__":
    unittest.main()
