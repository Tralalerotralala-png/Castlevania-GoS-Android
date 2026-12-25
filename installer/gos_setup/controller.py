"""Coordinates a verified local image, trusted builder, signing and explicit install.

The public preview intentionally has no original-image provider. It never feeds
the source-only diagnostic APK into this pipeline or calls a private repackager
an original-image rebuild.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import shutil
import sys
import tempfile
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .apk import audit_apk, parse_badging, payload_transition, read_payload_index, signer_digest
from .common import (SetupError, canonical_json, contained_file, hash_string,
                     reject_links, require_private_directory, sha256_file,
                     strict_json, write_json)
from .donor import DonorError, inspect_donor, extract_donor, DonorPolicy, SUPPORTED_POLICIES, inspect_supported_donor
from .process import ProcessRunner
from .provider import BuildProvider, load_provider
from .signing import exclusive_setup_lock, secret_file, signing_identity


def default_data_root() -> Path:
    if os.name == "nt":
        location = os.environ.get("LOCALAPPDATA")
        if not location:
            raise SetupError("Windows local application storage is unavailable.")
        return Path(location) / "GoSRecomp" / "Setup"
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "gosrecomp-setup"


def installed_apk_path(output: str) -> str:
    paths = [line.removeprefix("package:") for line in output.splitlines() if line.startswith("package:")]
    if (len(paths) != 1 or not re.fullmatch(r"/data/app/[A-Za-z0-9_./+=~\-]+/base\.apk", paths[0])
            or any(part in (".", "..", "") for part in paths[0].split("/")[1:])):
        raise SetupError("The installation is split or has an unsupported package location. It was left intact.")
    return paths[0]


def validate_provider_result(result: dict, *, request_id: str, donor, output: Path,
                             package_id: str) -> Path:
    if (result.get("schema") != 1 or result.get("request_id") != request_id
            or result.get("kind") != "game-self-contained-unsigned"
            or result.get("package_id") != package_id
            or result.get("donor_archive_sha256") != donor.archive_sha256
            or result.get("framework_sha256") != donor.framework_sha256
            or result.get("metadata_sha256") != donor.policy.metadata_sha256):
        raise SetupError("The builder result does not match this image and build request.")
    apk = contained_file(output, result.get("apk"))
    if apk.suffix.lower() != ".apk" or sha256_file(apk) != hash_string(result.get("sha256")):
        raise SetupError("The builder APK is missing or its checksum changed.")
    return apk


def allows_legacy_zipalign(audit: dict) -> bool:
    # A mixed APK still contains directly mapped native libraries requiring
    # 16 KiB ZIP alignment. Old receipts cannot prove every library is deflated.
    return (audit.get("all_native_libraries_compressed") is True
            and audit.get("all_native_libraries_stored") is False
            and audit.get("elf_16k_compatible") is True)


class SetupController:
    def __init__(self, app_root: Path, data_root: Path | None = None,
                 event: Callable[[dict], None] | None = None, *, donor_policy=None):
        self.app_root = Path(app_root).resolve()
        self.data_root = Path(data_root) if data_root is not None else default_data_root()
        self.event = event or (lambda _: None)
        self._cancel = threading.Event()
        self._operation = threading.Lock()
        self._runner = ProcessRunner(self._cancel)
        self._provider: BuildProvider | None = None
        self._donor_policy = donor_policy
        self._donor_policies = (SUPPORTED_POLICIES if (self._donor_policy is None or self._donor_policy == DonorPolicy()) else (self._donor_policy,))

    def _emit(self, message: str, phase: str, progress: float | None = None):
        data = {"type": "phase", "message": message, "phase": phase}
        if progress is not None:
            data["progress"] = progress
        self.event(data)

    @contextmanager
    def _busy(self):
        if not self._operation.acquire(blocking=False):
            raise SetupError("Another setup action is still running.")
        self._cancel.clear()
        try:
            yield
        except DonorError as exc:
            raise SetupError(str(exc)) from exc
        except (OSError, ValueError) as exc:
            if isinstance(exc, SetupError):
                raise
            raise SetupError("A local file could not be processed. Check available space, permissions and the selected input.") from exc
        finally:
            self._operation.release()

    def cancel(self):
        self._cancel.set()

    def _check_cancelled(self):
        if self._cancel.is_set():
            raise SetupError("Setup was cancelled. No completed build was recorded.")

    def _default_provider(self) -> Path:
        for root in (self.app_root, Path(getattr(sys, "_MEIPASS", self.app_root))):
            candidate = root / "providers/default.json"
            if candidate.is_file():
                return candidate
        return self.app_root / "providers/default.json"

    def capabilities(self) -> dict:
        # UI capability reads do not execute a provider.
        try:
            provider = self._provider or load_provider(self._default_provider())
            return {"build_available": True, "install_available": "adb" in provider.manifest["tools"],
                    "reason": "A local original-image builder is available."}
        except SetupError as exc:
            return {"build_available": False, "install_available": False, "reason": str(exc)}

    def inspect(self, path: Path) -> dict:
        with self._busy():
            self._emit("Checking the original game image…", "inspect")
            report = inspect_supported_donor(Path(path), policies=self._donor_policies, cancelled=self._cancel)
            self._check_cancelled()
            result = report.to_dict()
            result["status"] = "verified"
            result["build_available"] = self.capabilities()["build_available"]
            self._emit("Original image verified.", "verified", 1.0)
            return result

    def _signer(self, provider: BuildProvider) -> list[str]:
        return [str(provider.tool("java")), "-jar", str(provider.tool("apksigner_jar"))]

    def _verify_signed(self, apk: Path, provider: BuildProvider, expected_certificate: str,
                       *, allow_compressed_4k_align: bool = False) -> dict:
        output = self._runner.run(self._signer(provider) + ["verify", "--verbose", "--print-certs", str(apk)],
                                  cwd=apk.parent, label="APK signature verification", timeout=600)
        if signer_digest(output) != expected_certificate:
            raise SetupError("The APK signer changed. The existing signing key will be preserved.")
        try:
            self._runner.run([str(provider.tool("zipalign")), "-c", "-P", "16", "4", str(apk)],
                             cwd=apk.parent, label="APK alignment verification", timeout=600)
        except SetupError:
            if not allow_compressed_4k_align:
                raise
            self._runner.run([str(provider.tool("zipalign")), "-c", "-p", "4", str(apk)],
                             cwd=apk.parent, label="APK alignment verification", timeout=600)
        badging = self._runner.run([str(provider.tool("aapt2")), "dump", "badging", str(apk)],
                                   cwd=apk.parent, label="Android manifest verification", timeout=120)
        return parse_badging(badging, provider.package_id)

    def _receipt_key(self, create: bool = False) -> bytes:
        path = reject_links(self.data_root / "receipt-auth.key")
        if create and not path.exists():
            secret_file(path, secrets.token_bytes(32))
        try:
            value = path.read_bytes()
        except OSError as exc:
            raise SetupError("The local setup receipt identity is unavailable. Use the original setup profile.") from exc
        if len(value) != 32:
            raise SetupError("The local setup receipt identity is damaged.")
        return value

    def _text_es31(self, provider, device_id):
        """Run the Android builder's offscreen compile/link probe on one chosen target."""
        if not device_id or not re.fullmatch(r"[A-Za-z0-9_.:\-]+", device_id):
            return False
        remote = "/data/local/tmp/gos-text-" + uuid.uuid4().hex + ".jar"
        try:
            if not any(d["device_id"] == device_id and d["status"] == "device"
                       for d in self._devices(provider)):
                return False
            def adb(*args):
                return self._runner.run([str(provider.tool("adb")), "-s", device_id, *args],
                                        cwd=provider.root, label="Text shader check", timeout=20)
            probe = str(provider.tool("text_probe"))
            try:
                adb("push", probe, remote)
                adb("shell", "chmod", "444", remote)
                output = adb("shell", "CLASSPATH=" + remote, "app_process", "/",
                             "org.gosrecomp.builder.TextShaderProbe")
                return output.strip().splitlines()[-1:] == ["GOS_TEXT_310"]
            finally:
                adb("shell", "rm", "-f", remote)
        except SetupError:
            self._check_cancelled()
            return False

    def build(self, path: Path, output_directory: Path, provider_path: Path | None = None,
              *, skip_startup_splash: bool = False, skip_opening_video: bool = False,
              device_id: str | None = None) -> dict:
        from .provider import splash_options
        options = splash_options(skip_startup_splash, skip_opening_video)
        with self._busy():
            self._emit("Checking the local build tools…", "preflight", 0.0)
            provider = load_provider(Path(provider_path) if provider_path is not None else self._default_provider())
            self._provider = provider
            data_root = require_private_directory(self.data_root)
            output_directory = require_private_directory(Path(output_directory))
            input_path = reject_links(Path(path))
            # A source archive cannot be treated as a provider or modified in place.
            if input_path == provider.path:
                raise SetupError("Choose the original game image separately from the trusted build provider.")
            with exclusive_setup_lock(data_root):
                self._emit("Verifying the original game image…", "inspect", 0.05)
                donor = inspect_supported_donor(input_path, policies=self._donor_policies, cancelled=self._cancel)
                self._check_cancelled()
                if donor.profile_id != provider.manifest["profile_id"]:
                    raise SetupError("This build provider does not support the selected image.")
                output_directory.mkdir(parents=True, exist_ok=True)
                jobs = reject_links(data_root / "jobs")
                jobs.mkdir(mode=0o700, exist_ok=True)
                # Translation objects, extracted inputs, unsigned/aligned/signed
                # APKs and one final copy coexist. Check both volumes up front.
                needed = max(8 * 1024**3, donor.expanded_bytes * 6)
                if shutil.disk_usage(jobs).free < needed or shutil.disk_usage(output_directory).free < donor.expanded_bytes * 3:
                    raise SetupError("There is not enough free space for the local game build and output. Free space and retry.")
                request_id = uuid.uuid4().hex
                final_dir = output_directory / ("GoSRecomp-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + request_id[:8])
                with tempfile.TemporaryDirectory(prefix="image-build-", dir=jobs) as job_name:
                    job = Path(job_name)
                    self._emit("Preparing private local game files…", "extract", 0.15)
                    app = extract_donor(donor, job / "input", cancelled=self._cancel)
                    self._check_cancelled()
                    build_output = job / "build-output"
                    build_output.mkdir()
                    request = {"schema": 1, "request_id": request_id, "profile_id": donor.profile_id,
                               "donor_archive_sha256": donor.archive_sha256,
                               "framework_sha256": donor.framework_sha256,
                               "metadata_sha256": donor.policy.metadata_sha256,
                               "app_directory": str(app), "output_directory": str(build_output),
                               "package_id": provider.package_id, "target_abi": "arm64-v8a",
                               "output_kind": "game-self-contained-unsigned"}
                    request.update(options)
                    provider.verify()
                    text_es31 = self._text_es31(provider, device_id)
                    if text_es31:
                        request["text_es31"] = True
                    request_file, result_file = job / "request.json", job / "result.json"
                    write_json(request_file, request)
                    self._emit("Building the Android game locally…", "build", 0.30)
                    progress_file = job / "progress.json"
                    last_progress: tuple[float, str] | None = None

                    def _poll_progress() -> None:
                        nonlocal last_progress
                        if not progress_file.is_file():
                            return
                        data = strict_json(reject_links(progress_file))
                        frac = data.get("fraction")
                        msg = data.get("message")
                        if isinstance(frac, (int, float)) and isinstance(msg, str) and msg:
                            clamped = max(0.0, min(1.0, float(frac)))
                            state = (round(0.30 + 0.28 * clamped, 3), msg)
                            if state != last_progress:
                                last_progress = state
                                self._emit(msg, "build", state[0])

                    run_kwargs = {}
                    if getattr(self._runner.run, "__func__", None) is ProcessRunner.run:
                        run_kwargs["on_tick"] = _poll_progress
                    self._runner.run(provider.command(request_file, result_file), cwd=provider.root,
                                     label="Original-image Android build", **run_kwargs)
                    self._check_cancelled()
                    if not result_file.is_file():
                        raise SetupError("The build provider did not return a completed result.")
                    result = strict_json(reject_links(result_file))
                    if result.get("text_es31", False) is not text_es31:
                        raise SetupError("The builder returned a different text mode. Update the builder.")
                    unsigned = validate_provider_result(result, request_id=request_id,
                                                        donor=donor, output=build_output, package_id=provider.package_id)
                    self._emit("Checking the complete game payload…", "audit", 0.60)
                    for option in ("skip_startup_splash", "skip_opening_video"):
                        if result.get(option, False) is not options.get(option, False):
                            raise SetupError("This provider did not confirm the selected startup videos. Update the builder.")
                    audit = audit_apk(unsigned, framework_sha256=donor.framework_sha256,
                                      metadata_sha256=donor.policy.metadata_sha256, cancelled=self._cancel)
                    badging = self._runner.run([str(provider.tool("aapt2")), "dump", "badging", str(unsigned)],
                                               cwd=job, label="Unsigned APK manifest verification", timeout=120)
                    parse_badging(badging, provider.package_id)
                    self._check_cancelled()
                    self._emit("Aligning and signing with your persistent local key…", "sign", 0.75)
                    # Do not give a changed tool access to the persistent key.
                    provider.verify()
                    key, env, certificate = signing_identity(data_root, provider, self._runner)
                    aligned, signed = job / "aligned.apk", job / "signed.apk"
                    allow_compressed_4k = allows_legacy_zipalign(audit)
                    try:
                        self._runner.run([str(provider.tool("zipalign")), "-P", "16", "4", str(unsigned), str(aligned)],
                                         cwd=job, label="APK alignment", timeout=900)
                    except SetupError:
                        if not allow_compressed_4k:
                            raise
                        self._runner.run([str(provider.tool("zipalign")), "-p", "4", str(unsigned), str(aligned)],
                                         cwd=job, label="APK alignment", timeout=900)
                    self._runner.run(self._signer(provider) + ["sign", "--ks", str(key), "--ks-key-alias", "gos-local",
                                     "--ks-pass", "env:GOS_SETUP_KEY_PASSWORD", "--key-pass", "env:GOS_SETUP_KEY_PASSWORD",
                                     "--v1-signing-enabled", "false", "--v2-signing-enabled", "true",
                                     "--v3-signing-enabled", "true", "--v4-signing-enabled", "false", "--out", str(signed), str(aligned)],
                                     cwd=job, label="APK signing", env=env, timeout=900)
                    self._emit("Verifying the signed APK…", "verify", 0.90)
                    signed_audit = audit_apk(signed, framework_sha256=donor.framework_sha256,
                                             metadata_sha256=donor.policy.metadata_sha256, cancelled=self._cancel)
                    # Resource-table alignment is the one property zipalign is
                    # allowed to repair between these audits; everything else must
                    # survive signing untouched.
                    if ({k: v for k, v in signed_audit.items() if k != "resources_arsc_aligned"}
                            != {k: v for k, v in audit.items() if k != "resources_arsc_aligned"}):
                        raise SetupError("APK packaging properties changed during alignment or signing.")
                    if signed_audit.get("resources_arsc_aligned") is False:
                        raise SetupError("The stored Android resource table is not 4-byte aligned. Package installers that enforce the targetSdk >= 30 rule reject it (Recompa error -124).")
                    manifest = self._verify_signed(signed, provider, certificate,
                                                   allow_compressed_4k_align=allows_legacy_zipalign(signed_audit))
                    self._check_cancelled()
                    apk_sha = sha256_file(signed, cancelled=self._cancel)
                    receipt = {"schema": 1, "status": "built", "request_id": request_id,
                               "text_es31": text_es31,
                               "apk": "GoSRecomp.apk", "sha256": apk_sha, "apk_bytes": signed.stat().st_size,
                               "certificate_sha256": certificate, **manifest, "profile_id": donor.profile_id,
                               "donor_archive_sha256": donor.archive_sha256,
                               "framework_sha256": donor.framework_sha256,
                               "metadata_sha256": donor.policy.metadata_sha256,
                               "provider_id": provider.manifest["id"], "provider_version": provider.manifest["version"],
                               "provider_manifest": str(provider.path), "provider_sha256": provider.manifest_sha256,
                               "created_utc": datetime.now(timezone.utc).isoformat(), "audit": signed_audit,
                               "device_tested": False, "gameplay_verified": False}
                    receipt["hmac_sha256"] = hmac.new(self._receipt_key(create=True), canonical_json(receipt), hashlib.sha256).hexdigest()
                    # A random new directory is the only final output this run owns.
                    final_dir.mkdir()
                    try:
                        target = final_dir / "GoSRecomp.apk"
                        with signed.open("rb") as source, target.open("xb") as destination:
                            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                                self._check_cancelled()
                                destination.write(chunk)
                            destination.flush()
                            os.fsync(destination.fileno())
                        if sha256_file(target, cancelled=self._cancel) != apk_sha:
                            raise SetupError("The final APK copy failed verification.")
                        self._check_cancelled()
                        write_json(final_dir / "build-receipt.json", receipt)
                    except BaseException:
                        shutil.rmtree(final_dir)
                        raise
                self._emit("APK built and verified. Installation is a separate action.", "complete", 1.0)
                return {"status": "built", "apk_path": str(final_dir / "GoSRecomp.apk"), "sha256": apk_sha,
                        "text_es31": text_es31,
                        "receipt_path": str(final_dir / "build-receipt.json"), "device_tested": False}

    def _install_provider(self) -> BuildProvider:
        provider = self._provider or load_provider(self._default_provider())
        provider.tool("adb")
        provider.verify()
        return provider

    def _devices(self, provider: BuildProvider) -> list[dict]:
        output = self._runner.run([str(provider.tool("adb")), "devices"], cwd=provider.root,
                                  label="Device detection", timeout=30)
        devices = []
        for line in output.splitlines():
            match = re.fullmatch(r"([A-Za-z0-9_.:\-]+)\s+(device|offline|unauthorized)", line.strip())
            if match:
                devices.append({"device_id": match[1], "status": match[2],
                                "label": "Connected device " + str(len(devices) + 1) + " (" + match[2] + ")"})
        return devices

    def devices(self) -> list[dict]:
        with self._busy():
            return self._devices(self._install_provider())

    def saves(self, device_id: str, path: Path, *, restore: bool) -> dict:
        from .saves import transfer
        with self._busy():
            provider = self._install_provider()
            if not any(d["device_id"] == device_id and d["status"] == "device"
                       for d in self._devices(provider)):
                raise SetupError("Choose an authorized device and refresh the device list.")
            def adb(*args):
                return self._runner.run([str(provider.tool("adb")), "-s", device_id, *args],
                                        cwd=provider.root, label="Save transfer", timeout=90)
            if not restore:
                require_private_directory(path.parent)
            return transfer(adb, path, restore)

    def install(self, receipt_path: Path, device_id: str) -> dict:
        with self._busy():
            data_root = require_private_directory(self.data_root)
            with exclusive_setup_lock(data_root):
                receipt_path = reject_links(Path(receipt_path))
                receipt = strict_json(receipt_path)
                signature = receipt.pop("hmac_sha256", "")
                if not isinstance(signature, str) or not hmac.compare_digest(signature, hmac.new(self._receipt_key(), canonical_json(receipt), hashlib.sha256).hexdigest()):
                    raise SetupError("This build receipt was changed or belongs to a different setup profile.")
                if receipt.get("status") != "built" or receipt.get("schema") != 1:
                    raise SetupError("Select a completed build receipt from this installer.")
                provider = load_provider(Path(receipt["provider_manifest"]))
                self._provider = provider
                if provider.manifest_sha256 != receipt["provider_sha256"]:
                    raise SetupError("The build provider changed since this APK was created.")
                adb = str(provider.tool("adb"))
                if not isinstance(device_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:\-]+", device_id):
                    raise SetupError("Choose one authorized connected device.")
                if not any(d["device_id"] == device_id and d["status"] == "device" for d in self._devices(provider)):
                    raise SetupError("The selected device is unavailable or not authorized. Check the phone's USB authorization prompt.")
                apk = contained_file(receipt_path.parent, receipt.get("apk"))
                if receipt.get("text_es31") and not self._text_es31(provider, device_id):
                    raise SetupError("This phone could not run the ES 3.1 text test. Rebuild without a selected phone for ES 3.0.")
                if sha256_file(apk) != hash_string(receipt.get("sha256")):
                    raise SetupError("The APK changed after it was built. Installation was stopped.")
                manifest = self._verify_signed(apk, provider, receipt["certificate_sha256"],
                                               allow_compressed_4k_align=allows_legacy_zipalign(receipt["audit"]))
                if any(receipt.get(key) != manifest[key] for key in ("package_id", "min_sdk", "version_code")):
                    raise SetupError("The package differs from its completed build receipt.")
                def shell(*args):
                    return self._runner.run([adb, "-s", device_id, "shell", *args], cwd=provider.root,
                                            label="Device compatibility check", timeout=45).strip()
                self._emit("Checking the selected Android device…", "device-preflight")
                if "arm64-v8a" not in shell("getprop", "ro.product.cpu.abilist").split(","):
                    raise SetupError("The selected phone does not support Android ARM64 applications.")
                sdk = shell("getprop", "ro.build.version.sdk")
                if not sdk.isdigit() or int(sdk) < manifest["min_sdk"]:
                    raise SetupError("The selected phone's Android version is not supported by this APK.")
                try:
                    pagesize = shell("getconf", "PAGESIZE")
                except SetupError:
                    # Pie images may ship without getconf. Read the kernel's actual
                    # page size from the shell process, never guess it from the API.
                    page_line = shell("grep", "-m", "1", "^KernelPageSize", "/proc/self/smaps")
                    match = re.fullmatch(r"KernelPageSize:\s+(4|16)\s+kB", page_line)
                    pagesize = str(int(match[1]) * 1024) if match else ""
                if pagesize not in ("4096", "16384") or (pagesize == "16384" and not receipt["audit"]["elf_16k_compatible"]):
                    raise SetupError("This build has not passed native alignment checks for the selected phone's memory-page size.")
                # `pm path` returns nonzero for an absent package. A successful
                # exact list query distinguishes a fresh install from adb failure.
                listed = shell("pm", "list", "packages", provider.package_id)
                expected = "package:" + provider.package_id
                if any(line and not line.startswith("package:") for line in listed.splitlines()):
                    raise SetupError("The existing application list could not be inspected safely.")
                payload_state = "fresh"
                if expected in listed.splitlines():
                    existing_path = installed_apk_path(shell("pm", "path", provider.package_id))
                    with tempfile.TemporaryDirectory(prefix="installed-check-", dir=data_root) as location:
                        installed = Path(location) / "installed.apk"
                        self._runner.run([adb, "-s", device_id, "pull", existing_path, str(installed)],
                                         cwd=provider.root, label="Existing package inspection", timeout=900)
                        certs = self._runner.run(self._signer(provider) + ["verify", "--print-certs", str(installed)],
                                                 cwd=provider.root, label="Existing signer verification", timeout=600)
                        if signer_digest(certs) != receipt["certificate_sha256"]:
                            raise SetupError("The installed app uses a different signing key. Use the original builder and device. Back up saves before switching. Do not uninstall.")
                        old_text = self._runner.run([str(provider.tool("aapt2")), "dump", "badging", str(installed)],
                                                    cwd=provider.root, label="Installed version verification", timeout=120)
                        old = parse_badging(old_text, provider.package_id, enforce_launcher=False)
                        if old["version_code"] > manifest["version_code"]:
                            raise SetupError("A newer app is already installed. Setup will not downgrade it.")
                        previous_rows = read_payload_index(installed)[1]
                        proposed_digest, proposed_rows = read_payload_index(apk)
                        recorded = receipt.get("audit", {}).get("payload_index_sha256")
                        if isinstance(recorded, str) and recorded != proposed_digest:
                            raise SetupError("The APK payload index does not match its build receipt. Installation was stopped.")
                        transition = payload_transition(previous_rows, proposed_rows)
                        if not transition["compatible"] and manifest["version_code"] >= 117:
                            old_rows = {name.casefold(): (digest, size, name) for digest, size, name in previous_rows}
                            # v17 can refresh indexed cache files, never the original executable.
                            if all((name.startswith(("ab/", "Movie/")) and old_rows[name.casefold()][2] == name)
                                   or old_rows[name.casefold()] == (digest, size, name)
                                   for digest, size, name in proposed_rows if name.casefold() in old_rows):
                                transition = {"compatible": True, "kind": "cache-refresh"}
                        if not transition["compatible"]:
                            raise SetupError("This build changes game files that are already prepared. Installation was stopped before any phone writes. The installed app and existing files were left intact.")
                        payload_state = transition["kind"]
                self._check_cancelled()
                self._emit("Installing the selected build while retaining app data…", "install")
                response = self._runner.run([adb, "-s", device_id, "install", "-r", str(apk)],
                                            cwd=provider.root, label="Android installation", timeout=1200)
                if not re.search(r"^Success\s*$", response, re.M):
                    raise SetupError("Android did not report a successful installation. Existing app data was not explicitly cleared.")
                # Read back the installed identity. Installation alone is not a play test.
                try:
                    installed_path = installed_apk_path(shell("pm", "path", provider.package_id))
                except SetupError as exc:
                    raise SetupError("Android installed the app, but its installed package location could not be verified.") from exc
                digest_output = shell("sha256sum", installed_path)
                match = re.match(r"([0-9a-fA-F]{64})\s", digest_output)
                if not match or match[1].lower() != receipt["sha256"]:
                    raise SetupError("Android installed the app, but the installed APK checksum was not confirmed.")
                self._emit("Installed APK verified. Open GoSRecomp on the phone to prepare its files.", "installed", 1.0)
                return {"status": "installed", "sha256": receipt["sha256"],
                        "package_id": provider.package_id, "payload_transition": payload_state,
                        "gameplay_verified": False}
