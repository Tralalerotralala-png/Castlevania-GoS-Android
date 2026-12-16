"""Load an explicitly trusted, hash-pinned local build provider.

Checksums establish identity, not trust or permission to redistribute a provider.
The release deliberately has no enabled image-to-game provider yet.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .common import SetupError, contained_file, hash_string, reject_links, sha256_file, strict_json

PROFILE = "ios-1.4.2"
SUPPORTED_PROFILES = (PROFILE,)
PUBLIC_PACKAGE = "org.gosrecomp.android"
REQUIRED_TOOLS = {"java", "keytool", "zipalign", "apksigner_jar", "aapt2"}


@dataclass(frozen=True)
class BuildProvider:
    path: Path
    manifest: dict
    manifest_sha256: str

    @property
    def root(self) -> Path:
        return self.path.parent

    @property
    def package_id(self) -> str:
        return self.manifest["package_id"]

    @property
    def profile_id(self) -> str:
        return self.manifest["profile_id"]

    def verify(self) -> None:
        reject_links(self.path)
        if sha256_file(self.path) != self.manifest_sha256:
            raise SetupError("The selected build provider changed. Select it again.")
        for name, digest in self.manifest["files"].items():
            if sha256_file(contained_file(self.root, name)) != digest:
                raise SetupError("A build-provider component failed its checksum check. Restore the trusted provider package.")

    def tool(self, name: str) -> Path:
        relative = self.manifest["tools"].get(name)
        if relative is None:
            raise SetupError("The selected provider does not include the required Android tool: " + name)
        return contained_file(self.root, relative)

    def command(self, request: Path, result: Path) -> list[str]:
        values = {"{request}": str(request), "{result}": str(result)}
        args = [values.get(arg, arg) for arg in self.manifest["command"]]
        args[0] = str(contained_file(self.root, args[0]))
        return args


def load_provider(path: Path) -> BuildProvider:
    path = reject_links(path)
    if not path.is_file():
        raise SetupError("This installer preview has no complete original-image build provider. Image checking works; APK creation needs the reproducible Android build pipeline from the project maintainer.")
    data = strict_json(path)
    if data.get("schema") != 1 or data.get("enabled") is not True:
        raise SetupError("The selected build provider is disabled or uses an unsupported format.")
    if data.get("kind") != "original-image" or data.get("profile_id") not in SUPPORTED_PROFILES:
        raise SetupError("This provider cannot rebuild Android from the supported original iOS game image. Prebuilt private APK repackagers are a separate maintainer workflow.")
    if data.get("package_id") != PUBLIC_PACKAGE:
        raise SetupError("The public installer uses its own application ID so it cannot replace the existing private diagnostic installation.")
    if data.get("output_kind") != "self-contained-apk":
        raise SetupError("The builder must include the complete verified first-launch payload.")
    for field in ("id", "version"):
        if not isinstance(data.get(field), str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", data[field]):
            raise SetupError("The build-provider identity is invalid.")
    files = data.get("files")
    if not isinstance(files, dict) or not files or len(files) > 100000:
        raise SetupError("The provider needs a checksum inventory of its executable components.")
    folded = set()
    for name, digest in files.items():
        contained_file(path.parent, name)
        if name.casefold() in folded:
            raise SetupError("The provider has conflicting filenames.")
        folded.add(name.casefold())
        hash_string(digest)
    tools = data.get("tools")
    if not isinstance(tools, dict) or not REQUIRED_TOOLS.issubset(tools):
        raise SetupError("The provider is missing Android packaging or signing tools.")
    for name in tools.values():
        if not isinstance(name, str) or name not in files:
            raise SetupError("Every Android tool must be included in the provider checksum inventory.")
    command = data.get("command")
    if (not isinstance(command, list) or not 3 <= len(command) <= 40
            or any(not isinstance(arg, str) or not arg or len(arg) > 4096 or "\0" in arg for arg in command)
            or command.count("{request}") != 1 or command.count("{result}") != 1
            or command[0] not in files):
        raise SetupError("The provider must expose a direct executable with request and result JSON arguments.")
    if Path(command[0]).suffix.lower() in (".bat", ".cmd", ".ps1"):
        raise SetupError("Build providers must use a direct executable, not a shell script.")
    provider = BuildProvider(path, data, sha256_file(path))
    provider.verify()
    return provider


def splash_options(skip_startup_splash: bool, skip_opening_video: bool = False) -> dict:
    """Keep legacy requests unchanged unless the user opts in."""
    if type(skip_startup_splash) is not bool:
        raise SetupError("The startup splash option must be boolean.")
    if type(skip_opening_video) is not bool:
        raise SetupError("The opening video option must be boolean.")
    return {key: True for key, enabled in (("skip_startup_splash", skip_startup_splash),
                                          ("skip_opening_video", skip_opening_video)) if enabled}
