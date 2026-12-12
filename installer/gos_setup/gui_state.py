"""Small UI state machine; contains no Tk calls or filesystem side effects."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import platform
import re
from typing import Any

from . import __version__ as INSTALLER_VERSION


@dataclass
class ViewState:
    image: Path | None = None
    output: Path | None = None
    provider: Path | None = None
    verified: bool = False
    build_available: bool = False
    install_available: bool = False
    busy: str | None = None
    generation: int = 0
    receipt: Path | None = None
    result: dict[str, Any] = field(default_factory=dict)
    devices: list[dict[str, Any]] = field(default_factory=list)
    error_type: str | None = None
    last_operation: str | None = None

    def select_image(self, path: Path) -> None:
        if self.busy:
            raise RuntimeError("An operation is already running")
        self.image = Path(path)
        self.verified = False
        self.receipt = None
        self.result = {}
        self.error_type = None
        self.generation += 1

    def select_provider(self, path: Path | None) -> None:
        if self.busy:
            raise RuntimeError("An operation is already running")
        self.provider = path
        self.receipt = None
        self.result = {}
        self.generation += 1

    @property
    def can_inspect(self) -> bool:
        return self.image is not None and self.busy is None

    @property
    def can_build(self) -> bool:
        return bool(self.can_inspect and self.verified and self.output and self.build_available)

    @property
    def can_install(self) -> bool:
        return bool(self.receipt and self.busy is None and self.install_available)

    def begin(self, operation: str) -> int:
        if self.busy:
            raise RuntimeError("An operation is already running")
        if operation == "inspect" and not self.can_inspect:
            raise RuntimeError("Choose a game image first")
        if operation == "build" and not self.can_build:
            raise RuntimeError("Verify the image and install a trusted build provider first")
        if operation == "install" and not self.can_install:
            raise RuntimeError("Build an APK before installation")
        if operation not in {"inspect", "build", "install", "devices", "backup", "restore"}:
            raise ValueError("Unknown operation")
        self.generation += 1
        self.busy = operation
        self.last_operation = operation
        self.error_type = None
        if operation == "inspect":
            self.verified = False
            self.receipt = None
            self.result = {}
        if operation == "build":
            self.receipt = None
            self.result = {}
        return self.generation

    def complete(self, token: int, result: Any = None, error: BaseException | None = None) -> bool:
        if token != self.generation or self.busy is None:
            return False
        operation = self.busy
        self.busy = None
        if error is not None:
            self.error_type = type(error).__name__
            return True
        if operation == "inspect":
            if not isinstance(result, dict) or result.get("status") != "verified":
                self.error_type = "InvalidVerificationResult"
                return True
            self.verified = True
        elif operation == "build":
            if not isinstance(result, dict) or result.get("status") != "built" or not all(
                isinstance(result.get(key), str) and result[key]
                for key in ("apk_path", "sha256", "receipt_path")
            ) or not re.fullmatch(r"[0-9a-f]{64}", result.get("sha256", "")):
                self.error_type = "InvalidBuildResult"
                return True
            self.receipt = Path(result["receipt_path"])
            self.result = dict(result)
        elif operation == "devices":
            self.devices = [dict(item) for item in result if isinstance(item, dict)] if isinstance(result, list) else []
        elif operation == "install" and (not isinstance(result, dict) or result.get("status") != "installed"):
            self.error_type = "InvalidInstallResult"
        elif operation in {"backup", "restore"}:
            expected = "backed_up" if operation == "backup" else "staged"
            if (not isinstance(result, dict) or result.get("status") != expected
                    or not re.fullmatch(r"[A-F0-9]{12}", str(result.get("backup_id", "")))):
                self.error_type = "InvalidSaveResult"
        return True

    def diagnostic(self) -> dict[str, Any]:
        """Allowlisted support report: no paths, game data, serials, or raw logs."""
        return {
            "installer_version": INSTALLER_VERSION,
            "platform": platform.system(),
            "python_version": platform.python_version(),
            "last_operation": self.last_operation,
            "busy": self.busy is not None,
            "image_verified": self.verified,
            "build_provider_available": self.build_available,
            "install_tools_available": self.install_available,
            "completed_build_receipt": self.receipt is not None,
            "error_type": self.error_type,
        }
