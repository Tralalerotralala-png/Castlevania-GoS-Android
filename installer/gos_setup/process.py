"""Cancellable argv-only child processes; private stdout is never put in UI errors."""
from __future__ import annotations

import os
import re
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

from .common import SetupError


# Only fixed Android status names and fixed guidance may leave the private log.
_INSTALL_HINTS = {
    "INSTALL_FAILED_UPDATE_INCOMPATIBLE": "Compare the installed and candidate signing certificates; do not uninstall to force an update.",
    "INSTALL_FAILED_VERSION_DOWNGRADE": "Compare the installed and candidate version codes; do not force a downgrade.",
    "INSTALL_FAILED_INSUFFICIENT_STORAGE": "Check free space on the phone for package staging and native-library extraction.",
    "INSTALL_FAILED_INVALID_APK": "Verify the transferred APK checksum, signature and package structure.",
    "INSTALL_PARSE_FAILED_NOT_APK": "Verify the transferred APK checksum and package structure.",
    "INSTALL_PARSE_FAILED_BAD_MANIFEST": "Check the candidate Android manifest.",
    "INSTALL_PARSE_FAILED_NO_CERTIFICATES": "Verify the transferred APK signature.",
    "INSTALL_PARSE_FAILED_INCONSISTENT_CERTIFICATES": "Verify the candidate signing certificates.",
    "INSTALL_FAILED_NO_MATCHING_ABIS": "Check the device ABI and packaged native libraries.",
    "INSTALL_FAILED_CPU_ABI_INCOMPATIBLE": "Check the device ABI and packaged native libraries.",
    "INSTALL_FAILED_OLDER_SDK": "Check the Android SDK level against the candidate minimum SDK.",
    "INSTALL_FAILED_DEPRECATED_SDK_VERSION": "Check the candidate target SDK and the device installation policy.",
    "INSTALL_FAILED_USER_RESTRICTED": "Check the device installation policy and user authorization.",
    "INSTALL_FAILED_VERIFICATION_FAILURE": "Check signature verification and device installation policy.",
    "INSTALL_FAILED_INTERNAL_ERROR": "Collect a sanitized package-manager error and verify the candidate identity.",
    "INSTALL_FAILED_MISSING_SPLIT": "Check that the candidate is a complete standalone APK.",
    "INSTALL_FAILED_CONFLICTING_PROVIDER": "Check manifest provider authorities against installed packages.",
    "INSTALL_FAILED_MISSING_SHARED_LIBRARY": "Check the manifest's required shared libraries against the device.",
}


def _installation_failure(output: str, returncode: int) -> str | None:
    codes = set(re.findall(
        r"(?m)^(?:adb: failed to install [^\r\n]*?: )?Failure \[([A-Z][A-Z0-9_]{1,79})(?=[:\]])",
        output,
    ))
    if len(codes) == 1:
        code = next(iter(codes))
        if code in _INSTALL_HINTS:
            return "Android installation failed (" + code + "). " + _INSTALL_HINTS[code]
    if codes or returncode:
        return ("Android installation failed without an unambiguous recognized package-manager status. "
                "Collect the sanitized installation status locally; no successful installation was confirmed.")
    return None


class ProcessRunner:
    def __init__(self, cancelled: threading.Event):
        self.cancelled = cancelled

    @staticmethod
    def _stop(process: subprocess.Popen) -> None:
        if process.poll() is not None:
            return
        if os.name == "nt":
            taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/taskkill.exe"
            subprocess.run([str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=15)
        else:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                process.kill()
            else:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.wait(timeout=5)

    def run(self, argv: list[str], *, cwd: Path, label: str,
            env: dict[str, str] | None = None, timeout: float = 14400,
            on_tick: Callable[[], None] | None = None) -> str:
        if self.cancelled.is_set():
            raise SetupError("Setup was cancelled. Existing installations and saves were not removed.")
        if not argv or any("\0" in str(x) for x in argv):
            raise SetupError("Invalid tool arguments.")
        if Path(str(argv[0])).suffix.lower() in (".bat", ".cmd", ".ps1"):
            # Windows can implicitly route a batch file through cmd.exe even
            # when shell=False. Only direct executables enter this runner.
            raise SetupError("Tool wrappers that invoke a shell are unsupported. Use a direct executable.")
        child_env = dict(os.environ if env is None else env)
        child_env.update({"LC_ALL": "C", "LANG": "C"})
        kwargs = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
        try:
            with tempfile.TemporaryFile(mode="w+b") as output:
                process = subprocess.Popen([str(x) for x in argv], cwd=cwd, env=child_env,
                                           stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                                           shell=False, **kwargs)
                deadline = time.monotonic() + timeout
                try:
                    while process.poll() is None:
                        if self.cancelled.is_set() or time.monotonic() > deadline:
                            self._stop(process)
                            raise SetupError("Setup was cancelled." if self.cancelled.is_set() else label + " timed out.")
                        # Bound captured logs as well as returned logs.
                        if os.fstat(output.fileno()).st_size > 16 * 1024 * 1024:
                            self._stop(process)
                            raise SetupError(label + " produced too much output; inspect the provider locally.")
                        if on_tick is not None:
                            try:
                                on_tick()
                            except Exception:
                                pass
                        self.cancelled.wait(0.1)
                finally:
                    if process.poll() is None:
                        self._stop(process)
                output.seek(0)
                raw = output.read(16 * 1024 * 1024 + 1)
                if len(raw) > 16 * 1024 * 1024 or os.fstat(output.fileno()).st_size > 16 * 1024 * 1024:
                    raise SetupError(label + " produced an oversized result.")
                text = raw.decode("utf-8", errors="replace")
                if label == "Android installation":
                    failure = _installation_failure(text, process.returncode)
                    if failure is not None:
                        raise SetupError(failure)
                if process.returncode:
                    raise SetupError(label + " failed (exit " + str(process.returncode) + "). No successful build was recorded. Inspect the trusted toolchain locally.")
                return text
        except (OSError, subprocess.SubprocessError) as exc:
            raise SetupError(label + " could not run. Check the installed build-provider tools.") from exc
