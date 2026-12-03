# Unit tests for dual iOS 1.4.1 build-93 / iOS 1.4.2 iOS 1.4.2 GoSSetup profiles and auto-selection.
from __future__ import annotations

import hashlib
import json
import plistlib
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path

from gos_setup import controller, donor, provider


def _make_arm64_macho(payload: bytes = b"ios142-fw") -> bytes:
    # Valid 64-bit ARM64 Mach-O dylib with full file-backed LC_SEGMENT_64 + unencrypted LC_ENCRYPTION_INFO_64 (cryptid=0)
    total_size = 4096
    hdr = struct.pack("<IIIIIIII", 0xFEEDFACF, 0x0100000C, 0, 6, 2, 72 + 24, 0, 0)
    seg = struct.pack(
        "<II16sQQQQIIII",
        0x19, 72, b"__TEXT".ljust(16, b"\x00"),
        0, total_size, 0, total_size, 5, 5, 0, 0,
    )
    enc = struct.pack("<IIIIII", 0x2C, 24, 0, 0, 0, 0)
    return (hdr + seg + enc + payload).ljust(total_size, b"\x00")


def _make_il2cpp_metadata_v27(payload: bytes = b"ios142-meta") -> bytes:
    # Valid IL2CPP global-metadata.dat v27 header (>= 256 bytes)
    return struct.pack("<II", 0xFAB11BAF, 27) + (b"\x00" * 256) + payload


def _write_synthetic_ipa(dst: Path, *, version: str, build: str, fw_bytes: bytes, meta_bytes: bytes) -> None:
    info_plist = plistlib.dumps({
        "CFBundleIdentifier": "jp.konami.castlevaniagos",
        "CFBundleShortVersionString": version,
        "CFBundleVersion": build,
    })
    with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("Payload/GoS.app/Info.plist", info_plist)
        zf.writestr("Payload/GoS.app/Frameworks/UnityFramework.framework/UnityFramework", fw_bytes)
        zf.writestr("Payload/GoS.app/Data/Managed/Metadata/global-metadata.dat", meta_bytes)


class ios142ProfileTests(unittest.TestCase):
    def test_ios142_policy_pins_match_verified_donor_contract(self) -> None:
        p = donor.policy_for_profile("ios-1.4.2")
        self.assertEqual(p.profile_id, "ios-1.4.2")
        self.assertEqual(p.version, "1.4.2")
        self.assertEqual(p.build, "101")
        self.assertEqual(
            p.framework_sha256,
            "f331e11ebefafb926135003a1b101b23bbd2ec278f586ffbe1a0be23301c1ffb",
        )
        self.assertEqual(
            p.metadata_sha256,
            "d24ac3c50cdcef981d69519ef7f695be39763472495708efcbee5a6cf8df3250",
        )
        self.assertIn(
            "7405318fbf7dd777b55243f4ca513020230edd60ccc907dee3d6d2d084f6c528",
            p.framework_sha256s,
        )
        self.assertEqual(donor.DonorPolicy().profile_id, "ios-1.4.2")
        self.assertEqual(donor.SUPPORTED_POLICIES[0], donor.IOS142_POLICY)
        self.assertEqual(donor.BUILD93_POLICY.profile_id, "ios-1.4.1-build93")
        self.assertEqual(provider.PROFILE, "ios-1.4.2")
        with self.assertRaises(donor.DonorError):
            donor.policy_for_profile("ios-9.9.9-unknown")

    def test_provider_loader_accepts_ios142_profile(self) -> None:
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
            mp = root / "provider.json"
            mp.write_text(json.dumps(manifest), encoding="utf-8")
            loaded = provider.load_provider(mp)
            self.assertEqual(loaded.profile_id, "ios-1.4.2")
            self.assertEqual(loaded.manifest["profile_id"], "ios-1.4.2")

    def test_inspect_supported_donor_auto_selects_build93_or_ios142(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gos-dual-ipa-") as td:
            root = Path(td)
            fw93, meta93 = _make_arm64_macho(b"fw93"), _make_il2cpp_metadata_v27(b"meta93")
            fw101, meta101 = _make_arm64_macho(b"fw101"), _make_il2cpp_metadata_v27(b"meta101")
            pol93 = donor.DonorPolicy(
                profile_id="ios-1.4.1-build93",
                version="1.4.1",
                build="93",
                framework_sha256=hashlib.sha256(fw93).hexdigest(),
                metadata_sha256=hashlib.sha256(meta93).hexdigest(),
            )
            pol101 = donor.DonorPolicy(
                profile_id="ios-1.4.2",
                version="1.4.2",
                build="101",
                framework_sha256=hashlib.sha256(fw101).hexdigest(),
                metadata_sha256=hashlib.sha256(meta101).hexdigest(),
            )
            ipa93 = root / "gos141.ipa"
            ipa101 = root / "gos142.ipa"
            _write_synthetic_ipa(ipa93, version="1.4.1", build="93", fw_bytes=fw93, meta_bytes=meta93)
            _write_synthetic_ipa(ipa101, version="1.4.2", build="101", fw_bytes=fw101, meta_bytes=meta101)

            rep93 = donor.inspect_supported_donor(ipa93, policies=(pol93, pol101))
            self.assertEqual(rep93.profile_id, "ios-1.4.1-build93")
            self.assertEqual(rep93.framework_sha256, pol93.framework_sha256)

            rep101 = donor.inspect_supported_donor(ipa101, policies=(pol93, pol101))
            self.assertEqual(rep101.profile_id, "ios-1.4.2")
            self.assertEqual(rep101.framework_sha256, pol101.framework_sha256)

            # Default SetupController enables both Build 93 and iOS 1.4.2 policies
            ctrl = controller.SetupController(app_root=root / "app", data_root=root / "data")
            self.assertEqual(len(ctrl._donor_policies), 2)
            ctrl._donor_policies = (pol93, pol101)
            inspected = ctrl.inspect(ipa101)
            self.assertEqual(inspected["profile_id"], "ios-1.4.2")
            self.assertEqual(inspected["build"], "101")

            # Explicit custom donor_policy remains single-policy scoped
            custom_ctrl = controller.SetupController(app_root=root / "app2", data_root=root / "data2", donor_policy=pol93)
            self.assertEqual(custom_ctrl._donor_policies, (pol93,))


if __name__ == "__main__":
    unittest.main()
