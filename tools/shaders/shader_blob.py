"""Unity 2020.3 SerializedShader binary subprogram blob reader & writer."""
from __future__ import annotations

import struct

METAL_HEADER = 56  # 0xF00DCAFE container before the MSL text
_StructError = struct.error


class _Reader:
    def __init__(self, b: bytes, p: int = 0) -> None:
        self.b, self.p = b, p

    def i32(self) -> int:
        v = struct.unpack_from("<i", self.b, self.p)[0]
        self.p += 4
        return v

    def align(self) -> None:
        self.p = (self.p + 3) & ~3

    def string(self) -> str:
        n = self.i32()
        v = self.b[self.p : self.p + n].decode("utf-8", "replace")
        self.p += n
        self.align()
        return v

    def blob(self) -> bytes:
        n = self.i32()
        v = self.b[self.p : self.p + n]
        self.p += n
        self.align()
        return v


class _Writer:
    def __init__(self) -> None:
        self.parts: list[bytes] = []
        self.size = 0

    def raw(self, b: bytes) -> None:
        self.parts.append(b)
        self.size += len(b)

    def i32(self, v: int) -> None:
        self.raw(struct.pack("<i", v))

    def align(self) -> None:
        pad = (-self.size) & 3
        if pad:
            self.raw(bytes(pad))

    def string(self, s: str) -> None:
        b = s.encode("utf-8")
        self.i32(len(b))
        self.raw(b)
        self.align()

    def blob(self, b: bytes) -> None:
        self.i32(len(b))
        self.raw(b)
        self.align()

    def bytes(self) -> bytes:
        return b"".join(self.parts)


def read_entries(raw: bytes) -> list[tuple[int, int, int]]:
    n = struct.unpack_from("<i", raw, 0)[0]
    return [struct.unpack_from("<3i", raw, 4 + 12 * i) for i in range(n)]


def read_subprogram(sub: bytes) -> dict:
    r = _Reader(sub)
    o: dict = {"version": r.i32(), "type": r.i32(), "stats": [r.i32() for _ in range(4)]}
    o["keywords"] = [r.string() for _ in range(r.i32())]
    o["local_keywords"] = [r.string() for _ in range(r.i32())]
    o["code"] = r.blob()
    o["source_map"] = r.i32()
    o["channels"] = [(r.i32(), r.i32()) for _ in range(r.i32())]
    cbs = []
    for _ in range(r.i32()):
        cb: dict = {"name": r.string(), "size": r.i32(), "params": []}
        for _ in range(r.i32()):
            cb["params"].append(
                {
                    "name": r.string(),
                    "type": r.i32(),
                    "rows": r.i32(),
                    "cols": r.i32(),
                    "matrix": r.i32(),
                    "array": r.i32(),
                    "offset": r.i32(),
                }
            )
        cb["struct_params"] = r.i32()
        cbs.append(cb)
    o["cbuffers"] = cbs
    binds = []
    for _ in range(r.i32()):
        b: dict = {"name": r.string(), "kind": r.i32(), "index": r.i32(), "extra": r.i32()}
        if b["kind"] == 0:
            b["dim"] = r.i32()
        binds.append(b)
    o["bindings"] = binds
    if r.p != len(sub):
        raise ValueError("unparsed subprogram tail")
    return o


def write_subprogram(o: dict) -> bytes:
    w = _Writer()
    w.i32(o["version"])
    w.i32(o["type"])
    for s in o["stats"]:
        w.i32(s)
    w.i32(len(o["keywords"]))
    for k in o["keywords"]:
        w.string(k)
    w.i32(len(o["local_keywords"]))
    for k in o["local_keywords"]:
        w.string(k)
    w.blob(o["code"])
    w.i32(o["source_map"])
    w.i32(len(o["channels"]))
    for s, t in o["channels"]:
        w.i32(s)
        w.i32(t)
    w.i32(len(o["cbuffers"]))
    for cb in o["cbuffers"]:
        w.string(cb["name"])
        w.i32(cb["size"])
        w.i32(len(cb["params"]))
        for p in cb["params"]:
            w.string(p["name"])
            for k in ("type", "rows", "cols", "matrix", "array", "offset"):
                w.i32(p[k])
        w.i32(cb["struct_params"])
    w.i32(len(o["bindings"]))
    for b in o["bindings"]:
        w.string(b["name"])
        w.i32(b["kind"])
        w.i32(b["index"])
        w.i32(b["extra"])
        if b["kind"] == 0:
            w.i32(b["dim"])
    return w.bytes()


def write_entries(subs: list[bytes]) -> bytes:
    head = 4 + 12 * len(subs)
    w = _Writer()
    w.i32(len(subs))
    off = head
    for s in subs:
        w.i32(off)
        w.i32(len(s))
        w.i32(0)
        off += len(s)
    for s in subs:
        w.raw(s)
    return w.bytes()


def msl_of(sub: dict) -> str:
    return sub["code"][METAL_HEADER:].decode("utf-8", "replace").rstrip("\0")
# >>> rust-anything: shader-blob-rs is on. `rust-anything disable ../../rust/shader-blob-rs` removes this block.
def _rust_anything_shader_blob_rs():
    import importlib, os, sys
    mode = os.environ.get("RUST_ANYTHING_MODE")
    if mode == "old" or os.environ.get("RUST_ANYTHING_UNIT_SHADER_BLOB") == "original":
        return
    at = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../rust/shader-blob-rs/python"))
    sys.path.insert(0, at)
    try:
        native = importlib.import_module("shader_blob_rs")
    except ImportError:
        if mode == "new":
            raise
        return
    finally:
        sys.path.remove(at)
    globals().update({name: getattr(native, name) for name in ["write_entries"]})


_rust_anything_shader_blob_rs()
del _rust_anything_shader_blob_rs
# <<< rust-anything: shader-blob-rs
