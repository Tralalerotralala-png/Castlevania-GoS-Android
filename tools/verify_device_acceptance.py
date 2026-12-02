#!/usr/bin/env python3
"""Check a manually curated, private candidate acceptance record, never a device.

Usage: verify_device_acceptance.py approved-candidate.json observations.json
The approved identity must be obtained independently of the tester reports.
The observations are assertions by the tester, not authenticated hardware proof.
No ADB commands, raw logs, paths, identifiers or digests are emitted.

Approved identity: sha256, bytes, package, version_code, version_name,
signer_sha256. Observations: affected and known_good, each null or a record
with identity (observed transferred APK), installed_sha256 (base APK readback
or null if not confirmed), sdk, abi, page_size, stages, install_error.
The ordered startup stages refer to one observed attempt; mark later stages
not_tested after the first failed or unobserved startup stage. Launch means
observed Unity activity handoff, not a rendered frame. clean_start requires
an authorized isolated fresh installation and first visible title, never
clearing existing data. Gameplay includes responsive touch and stage play;
save_reload requires an authorized disposable profile. Use pass/fail/not_tested
only, and a fixed INSTALL_* status or null for install_error. Unrecognized
status tokens are classified as unclassified and never echoed. The output
includes the validated stage matrix and recognized status only for records
with matching candidate identity (and installed identity if applicable).
Keep inputs local.
"""
import argparse
import json
import re
import sys
from pathlib import Path

STARTUP = ("install", "prepare", "launch", "first_frame", "title")
STAGES = STARTUP + ("clean_start", "cold_1", "cold_2", "warm_resume", "gameplay", "save_reload")
IDENTITY = {"sha256", "bytes", "package", "version_code", "version_name", "signer_sha256"}
PACKAGES = {"org.gosrecomp.android", "org.gosrecomp.unityhostprobe"}
ROLES = ("affected", "known_good")
MAX_RECORD = 65536
# Fixed Android statuses also recognized by the installer diagnostics. Never
# echo arbitrary tokens from a tester record, even if they look like statuses.
INSTALL_STATUSES = frozenset({
    "INSTALL_FAILED_UPDATE_INCOMPATIBLE", "INSTALL_FAILED_VERSION_DOWNGRADE",
    "INSTALL_FAILED_INSUFFICIENT_STORAGE", "INSTALL_FAILED_INVALID_APK",
    "INSTALL_PARSE_FAILED_NOT_APK", "INSTALL_PARSE_FAILED_BAD_MANIFEST",
    "INSTALL_PARSE_FAILED_NO_CERTIFICATES", "INSTALL_PARSE_FAILED_INCONSISTENT_CERTIFICATES",
    "INSTALL_FAILED_NO_MATCHING_ABIS", "INSTALL_FAILED_CPU_ABI_INCOMPATIBLE",
    "INSTALL_FAILED_OLDER_SDK", "INSTALL_FAILED_DEPRECATED_SDK_VERSION",
    "INSTALL_FAILED_USER_RESTRICTED", "INSTALL_FAILED_VERIFICATION_FAILURE",
    "INSTALL_FAILED_INTERNAL_ERROR", "INSTALL_FAILED_MISSING_SPLIT",
    "INSTALL_FAILED_CONFLICTING_PROVIDER", "INSTALL_FAILED_MISSING_SHARED_LIBRARY",
})


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate record key")
        result[key] = value
    return result


def load(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_RECORD + 1)
    if len(data) > MAX_RECORD:
        raise ValueError("Record too large")
    return json.loads(data, object_pairs_hook=unique)


def identity(value):
    if not isinstance(value, dict) or set(value) != IDENTITY:
        raise ValueError("Invalid candidate identity")
    for field in ("sha256", "signer_sha256"):
        if not isinstance(value[field], str) or not re.fullmatch(r"[0-9a-f]{64}", value[field]):
            raise ValueError("Invalid candidate digest")
    if (type(value["bytes"]) is not int or value["bytes"] <= 0
            or type(value["version_code"]) is not int or value["version_code"] <= 0
            or not isinstance(value["package"], str) or value["package"] not in PACKAGES
            or not isinstance(value["version_name"], str) or not value["version_name"]
            or len(value["version_name"]) > 128
            or value["version_name"] in ("0.1-unity-probe", "0.2-touch")):
        raise ValueError("Invalid candidate metadata")
    return value


def evaluate_device(expected, record):
    if not isinstance(record, dict) or set(record) != {"identity", "installed_sha256", "sdk", "abi", "page_size", "stages", "install_error"}:
        raise ValueError("Invalid device record")
    if identity(record["identity"]) != expected:
        return "candidate_identity_mismatch"
    if (type(record["sdk"]) is not int or record["sdk"] < 26
            or record["abi"] != "arm64-v8a" or type(record["page_size"]) is not int
            or record["page_size"] not in (4096, 16384)):
        raise ValueError("Invalid device platform")
    stages = record["stages"]
    if not isinstance(stages, dict) or set(stages) != set(STAGES):
        raise ValueError("Incomplete acceptance matrix")
    if any(v not in ("pass", "fail", "not_tested") for v in stages.values()):
        raise ValueError("Invalid stage status")
    installed = record["installed_sha256"]
    if installed is not None and (not isinstance(installed, str) or not re.fullmatch(r"[0-9a-f]{64}", installed)):
        raise ValueError("Invalid installed APK digest")
    if stages["install"] == "pass" and installed != expected["sha256"]:
        return "installed_identity_unverified" if installed is None else "installed_identity_mismatch"
    if stages["install"] != "pass" and installed is not None:
        raise ValueError("Conflicting installed identity evidence")
    error = record["install_error"]
    if error is not None and (not isinstance(error, str) or not re.fullmatch(r"INSTALL_(?:FAILED|PARSE_FAILED)_[A-Z0-9_]{1,64}", error)):
        raise ValueError("Invalid sanitized installation status")
    if error is not None and stages["install"] != "fail":
        raise ValueError("Conflicting installation evidence")
    # The startup chain is ordered. A later observed stage cannot be used to
    # fill in an earlier unobserved/failed stage. Subsequent independent cold,
    # warm and gameplay checks may be reported separately after title passes.
    for i, stage in enumerate(STARTUP):
        if stages[stage] != "pass":
            if any(stages[s] != "not_tested" for s in STAGES[i+1:]):
                raise ValueError("Conflicting startup stage evidence")
            if stage == "install" and stages[stage] == "fail":
                return "package_manager_rejected" if error in INSTALL_STATUSES else "install_failure_unclassified"
            return stage + "_" + stages[stage]
    for stage in STAGES[len(STARTUP):]:
        if stages[stage] != "pass":
            return stage + "_" + stages[stage]
    return "reported_pass"


def evaluate(expected, observations):
    expected = identity(expected)
    if not isinstance(observations, dict) or set(observations) != set(ROLES):
        raise ValueError("Both device roles are required")
    results = {role: evaluate_device(expected, observations[role]) if observations[role] is not None
               else "not_tested" for role in ROLES}
    # Early identity returns do not validate later fields. Do not expose any
    # of those observations as evidence for the approved candidate.
    unverified = {"not_tested", "candidate_identity_mismatch", "installed_identity_unverified",
                  "installed_identity_mismatch"}
    stage_matrix = {role: (dict(observations[role]["stages"]) if results[role] not in unverified
                           else None) for role in ROLES}
    install_status = {role: (observations[role]["install_error"]
                             if results[role] == "package_manager_rejected" else None)
                      for role in ROLES}
    return {"classification": "manual evidence consistency only; not independent device verification",
            "results": results, "stage_matrix": stage_matrix, "install_status": install_status,
            "all_reported_gates_pass": all(v == "reported_pass" for v in results.values()),
            "release_authorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("approved_candidate")
    parser.add_argument("observations")
    args = parser.parse_args()
    try:
        report = evaluate(load(args.approved_candidate), load(args.observations))
    except (OSError, ValueError, UnicodeError, RecursionError):
        print("Invalid or unavailable private acceptance record; no release authorized.", file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0 if report["all_reported_gates_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
