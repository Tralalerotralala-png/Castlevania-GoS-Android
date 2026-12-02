"""Synthetic evidence records only; no device observations or game data."""
import copy
import tempfile
import unittest
from pathlib import Path
from tools import verify_device_acceptance as gate


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.expected = dict(sha256="a" * 64, bytes=2000000000,
                             package="org.gosrecomp.android", version_code=2,
                             version_name="fixture", signer_sha256="b" * 64)
        device = dict(identity=self.expected.copy(), installed_sha256=self.expected["sha256"],
                      sdk=35, abi="arm64-v8a", page_size=16384,
                      stages=dict.fromkeys(gate.STAGES, "pass"), install_error=None)
        self.observations = {"affected": device, "known_good": copy.deepcopy(device)}

    def stop_at(self, stage, status="fail"):
        stages = self.observations["affected"]["stages"]
        stages[stage] = status
        if stage == "install":
            self.observations["affected"]["installed_sha256"] = None
        for later in gate.STAGES[gate.STAGES.index(stage)+1:]:
            stages[later] = "not_tested"

    def result(self):
        result = gate.evaluate(self.expected, self.observations)
        self.assertFalse(result["release_authorized"])
        return result

    def test_matching_two_device_records_only_consistency_pass(self):
        self.assertTrue(self.result()["all_reported_gates_pass"])
        self.observations["known_good"] = None
        self.assertFalse(self.result()["all_reported_gates_pass"])

    def test_each_identity_field_blocks_cross_candidate_reuse(self):
        for key, value in (("sha256", "c" * 64), ("bytes", 1), ("package", "org.gosrecomp.unityhostprobe"),
                           ("version_code", 3), ("version_name", "different"), ("signer_sha256", "d" * 64)):
            with self.subTest(key=key):
                self.observations["affected"]["identity"] = dict(self.expected, **{key: value})
                self.assertEqual(self.result()["results"]["affected"], "candidate_identity_mismatch")
                self.assertFalse(self.result()["all_reported_gates_pass"])

    def test_transferred_identity_alone_does_not_verify_installed_candidate(self):
        for digest, result in ((None, "installed_identity_unverified"), ("c" * 64, "installed_identity_mismatch")):
            self.observations["affected"]["installed_sha256"] = digest
            self.assertEqual(self.result()["results"]["affected"], result)
            self.assertFalse(self.result()["all_reported_gates_pass"])

    def test_package_manager_failure_is_not_launch_failure(self):
        self.stop_at("install")
        self.assertEqual(self.result()["results"]["affected"], "install_failure_unclassified")
        self.observations["affected"]["install_error"] = "INSTALL_FAILED_INVALID_APK"
        self.assertEqual(self.result()["results"]["affected"], "package_manager_rejected")

    def test_install_success_does_not_imply_preparation_or_frame(self):
        self.stop_at("prepare")
        self.assertEqual(self.result()["results"]["affected"], "prepare_fail")
        self.observations["affected"]["stages"]["prepare"] = "pass"
        self.stop_at("launch")
        self.assertEqual(self.result()["results"]["affected"], "launch_fail")
        self.observations["affected"]["stages"]["launch"] = "pass"
        self.stop_at("first_frame", "not_tested")
        self.assertEqual(self.result()["results"]["affected"], "first_frame_not_tested")
        self.assertFalse(self.result()["all_reported_gates_pass"])

    def test_cold_warm_and_save_gates_are_independent(self):
        for stage in gate.STAGES[len(gate.STARTUP):]:
            with self.subTest(stage=stage):
                self.observations["affected"]["stages"] = dict.fromkeys(gate.STAGES, "pass")
                self.observations["affected"]["stages"][stage] = "not_tested"
                self.assertEqual(self.result()["results"]["affected"], stage + "_not_tested")
                self.assertFalse(self.result()["all_reported_gates_pass"])

    def test_conflicting_install_and_startup_rejected(self):
        self.observations["affected"]["install_error"] = "INSTALL_FAILED_INVALID_APK"
        with self.assertRaises(ValueError):
            self.result()
        self.observations["affected"]["install_error"] = None
        self.observations["affected"]["stages"]["install"] = "fail"
        self.observations["affected"]["installed_sha256"] = None
        with self.assertRaises(ValueError):
            self.result()

    def test_raw_log_and_unknown_keys_rejected(self):
        self.stop_at("install")
        self.observations["affected"]["install_error"] = "Failure [INSTALL_FAILED_INVALID_APK: raw detail]"
        with self.assertRaises(ValueError):
            self.result()
        self.observations["affected"]["install_error"] = None
        self.observations["affected"]["raw_log"] = "fixture"
        with self.assertRaises(ValueError):
            self.result()

    def test_probe_identity_is_not_a_playable_candidate(self):
        self.expected.update(package="org.gosrecomp.unityhostprobe", version_name="0.1-unity-probe")
        with self.assertRaises(ValueError):
            self.result()

    def test_known_package_manager_status_retained(self):
        self.stop_at("install")
        for code in ("INSTALL_FAILED_INSUFFICIENT_STORAGE", "INSTALL_PARSE_FAILED_NO_CERTIFICATES",
                     "INSTALL_FAILED_NO_MATCHING_ABIS", "INSTALL_FAILED_UPDATE_INCOMPATIBLE"):
            with self.subTest(code=code):
                self.observations["affected"]["install_error"] = code
                report = self.result()
                self.assertEqual(report["results"]["affected"], "package_manager_rejected")
                self.assertEqual(report["install_status"]["affected"], code)
                self.assertIsNone(report["install_status"]["known_good"])

    def test_unknown_status_is_not_proof_of_package_manager_rejection(self):
        self.stop_at("install")
        code = "INSTALL_FAILED_FIXTURE_SECRET"
        self.observations["affected"]["install_error"] = code
        report = self.result()
        self.assertEqual(report["results"]["affected"], "install_failure_unclassified")
        self.assertIsNone(report["install_status"]["affected"])
        self.assertNotIn(code, str(report))

    def test_matrix_retains_independent_failures_after_title(self):
        stages = self.observations["affected"]["stages"]
        stages.update(clean_start="not_tested", warm_resume="fail", save_reload="fail")
        report = self.result()
        self.assertEqual(report["results"]["affected"], "clean_start_not_tested")
        self.assertEqual(report["stage_matrix"]["affected"], stages)
        self.assertEqual(report["stage_matrix"]["known_good"], dict.fromkeys(gate.STAGES, "pass"))
        self.assertFalse(report["all_reported_gates_pass"])

    def test_unverified_identity_never_exports_stage_or_install_status(self):
        self.observations["affected"]["installed_sha256"] = None
        self.observations["known_good"] = None
        report = self.result()
        for role in gate.ROLES:
            self.assertIsNone(report["stage_matrix"][role])
            self.assertIsNone(report["install_status"][role])
        self.stop_at("install")
        self.observations["affected"]["install_error"] = "INSTALL_FAILED_INVALID_APK"
        self.observations["affected"]["identity"]["sha256"] = "c" * 64
        report = self.result()
        self.assertEqual(report["results"]["affected"], "candidate_identity_mismatch")
        self.assertIsNone(report["stage_matrix"]["affected"])
        self.assertIsNone(report["install_status"]["affected"])

    def test_record_size_and_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "fixture.json"
            for data in (b'{"a":1,"a":2}', b" " * (gate.MAX_RECORD + 1)):
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    gate.load(path)


if __name__ == "__main__":
    unittest.main()
