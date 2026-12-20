"""Local, path-free backup format shared with SaveArchive.java."""
import hashlib
import hmac
from pathlib import Path
import struct
import tempfile

from .common import SetupError, reject_links

GAME = "org.gosrecomp.android"
ROOT = "/sdcard/Android/data/" + GAME + "/files/"
NAMES = ["gdUserSaveDataSystem.json", "title.json"] + [
    f"gdUserSaveData{i:02d}{suffix}.json" for i in range(4) for suffix in ("", "_backup")]
MAGIC = b"GOSSAVE\x01"
LIMIT = 4 * 1024**2
TOTAL = 16 * 1024**2


def encode(files):
    if (not set(files).issubset(NAMES) or not all(n in files for n in NAMES[:2])
            or not any(n in files for n in NAMES[2::2])
            or any(b in files and a not in files for a, b in zip(NAMES[2::2], NAMES[3::2]))
            or any(not 0 < len(v) <= LIMIT for v in files.values())
            or sum(map(len, files.values())) > TOTAL):
        raise SetupError("This save set is incomplete or unsupported. No files were replaced.")
    body = bytearray(MAGIC)
    for name in NAMES:
        data = files.get(name, b"")
        body.extend(struct.pack(">I", len(data)))
        body.extend(data)
    return bytes(body) + hashlib.sha256(body).digest()


def read_archive(path):
    with reject_links(Path(path)).open("rb") as stream:
        data = stream.read(TOTAL + 81)
    error = "Invalid or damaged save backup. Your game was left alone."
    if len(data) > TOTAL + 80 or not data.startswith(MAGIC):
        raise SetupError(error)
    pos, files = len(MAGIC), {}
    for name in NAMES:
        if pos + 4 > len(data) - 32:
            raise SetupError(error)
        size, = struct.unpack_from(">I", data, pos)
        pos += 4
        if size > LIMIT or pos + size > len(data) - 32:
            raise SetupError(error)
        if size:
            files[name] = data[pos:pos + size]
        pos += size
    if not hmac.compare_digest(data, encode(files)):
        raise SetupError(error)
    return data


def transfer(adb, path, restore):
    """Only write to staging. SaveActivity owns confirmation, swap and rollback."""
    def shell(*args):
        return adb("shell", *args).strip()

    if shell("pm", "list", "packages", GAME).splitlines().count("package:" + GAME) != 1:
        raise SetupError("Install the game on this device first.")
    # Android can write during pause. Never stop a running game or copy a live profile.
    if any(p == GAME or p.startswith(GAME + ":") for p in shell("ps", "-A", "-o", "NAME").split()):
        raise SetupError("Close the game fully before managing saves. Use Force stop if needed.")
    if restore:
        data = read_archive(path)
        component = GAME + "/org.gosrecomp.bootstrap.SaveActivity"
        if "org.gosrecomp.bootstrap.SaveActivity" not in shell("cmd", "package", "resolve-activity", "--brief", "-n", component):
            raise SetupError("Update the game with the original signing key before restoring.")
        remote = ROOT + "gos-incoming.gosbak"
        digest = hashlib.sha256(data).hexdigest()
        pending = remote + ".part"
        try:
            with tempfile.TemporaryDirectory() as folder:
                checked = Path(folder) / "checked.gosbak"
                checked.write_bytes(data)
                adb("push", str(checked), pending)
            if not shell("sha256sum", pending).startswith(digest + " "):
                raise SetupError("USB transfer verification failed. No saves were replaced.")
            shell("mv", "-f", pending, remote)
        except (SetupError, OSError):
            try:
                shell("rm", "-f", pending)
            except (SetupError, OSError):
                pass  # A disconnected device may retain a partial file. It cannot be reviewed.
            raise
        result = shell("am", "start", "-W", "-n", component)
        if "Status: ok" not in result:
            raise SetupError("Open the game's save manager to review the transferred backup.")
        return {"status": "staged", "backup_id": digest[:12].upper()}

    path = reject_links(Path(path))
    if path.exists():
        raise SetupError("Choose a new filename. Existing backups are never overwritten.")

    def inventory():
        names = shell("ls", "-1", ROOT).splitlines()
        if any(n.startswith("gdUserSaveData") and n not in NAMES for n in names):
            raise SetupError("Unknown save files detected. Backup stopped to avoid missing a slot.")
        return [n for n in NAMES if n in names]

    names = inventory()
    files = {}
    with tempfile.TemporaryDirectory() as folder:
        for name in names:
            remote = ROOT + name
            size = shell("stat", "-c", "%s", remote)
            if not size.isdigit() or not 0 < int(size) <= LIMIT or sum(map(len, files.values())) + int(size) > TOTAL:
                raise SetupError("Unexpected save size. Backup stopped.")
            target = Path(folder) / name
            adb("pull", remote, str(target))
            files[name] = target.read_bytes()
    data = encode(files)
    if inventory() != names or any(not shell("sha256sum", ROOT+n).startswith(hashlib.sha256(b).hexdigest() + " ")
                                   for n, b in files.items()):
        raise SetupError("Saves changed during backup. Close the game and retry.")
    with path.open("xb") as out:
        out.write(data)
    if read_archive(path) != data:
        raise SetupError("Backup readback failed.")
    return {"status": "backed_up", "files": len(files),
            "backup_id": hashlib.sha256(data).hexdigest()[:12].upper()}
