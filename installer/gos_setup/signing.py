"""Persistent per-installation signing identity; no passwords in argv or reports."""
from __future__ import annotations

import os
import secrets
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .common import SetupError, reject_links, sha256_file


@contextmanager
def exclusive_setup_lock(data_root: Path):
    data_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_path = reject_links(data_root / "setup.lock")
    stream = lock_path.open("a+b")
    locked = False
    try:
        stream.seek(0)
        stream.write(b"\0")
        stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
        except OSError as exc:
            raise SetupError("Another setup process is already using this local build and signing identity.") from exc
        yield
    finally:
        if locked:
            stream.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        stream.close()


def secret_file(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def signing_identity(data_root: Path, provider, runner) -> tuple[Path, dict, str]:
    keys = reject_links(data_root / "signing")
    keys.mkdir(mode=0o700, exist_ok=True)
    store = reject_links(keys / provider.package_id)
    if not store.exists():
        stage = Path(tempfile.mkdtemp(prefix="new-key-", dir=keys))
        try:
            password = secrets.token_urlsafe(48)
            secret_file(stage / "password", password.encode("ascii"))
            env = {**os.environ, "GOS_SETUP_KEY_PASSWORD": password}
            runner.run([str(provider.tool("keytool")), "-genkeypair", "-noprompt",
                        "-storetype", "PKCS12", "-keystore", str(stage / "signing.p12"),
                        "-alias", "gos-local", "-keyalg", "RSA", "-keysize", "3072",
                        "-validity", "10000", "-dname", "CN=GoSRecomp Local Installation",
                        "-storepass:env", "GOS_SETUP_KEY_PASSWORD", "-keypass:env", "GOS_SETUP_KEY_PASSWORD"],
                       cwd=stage, label="Local signing-key creation", env=env, timeout=120)
            os.chmod(stage / "signing.p12", 0o600)
            runner.run([str(provider.tool("keytool")), "-exportcert", "-keystore", str(stage / "signing.p12"),
                        "-alias", "gos-local", "-storepass:env", "GOS_SETUP_KEY_PASSWORD",
                        "-file", str(stage / "certificate.der")],
                       cwd=stage, label="Signing-certificate verification", env=env, timeout=60)
            secret_file(stage / "certificate.sha256", sha256_file(stage / "certificate.der").encode("ascii"))
            (stage / "certificate.der").unlink()
            stage.rename(store)
        finally:
            if stage.exists():
                shutil.rmtree(stage)
    for name in ("password", "signing.p12", "certificate.sha256"):
        item = reject_links(store / name)
        if not item.is_file():
            raise SetupError("The existing signing identity is incomplete. Restore its backup; setup will not generate a replacement key.")
    try:
        password = (store / "password").read_text("ascii")
        certificate = (store / "certificate.sha256").read_text("ascii")
    except (OSError, UnicodeError) as exc:
        raise SetupError("The existing signing identity cannot be read. Restore its backup.") from exc
    if not 32 <= len(password) <= 256 or len(certificate) != 64:
        raise SetupError("The existing signing identity is damaged. Restore its backup.")
    return store / "signing.p12", {**os.environ, "GOS_SETUP_KEY_PASSWORD": password}, certificate
