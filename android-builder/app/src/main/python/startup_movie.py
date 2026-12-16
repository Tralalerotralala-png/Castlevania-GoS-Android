"""Shared by Chaquopy and the Windows provider. No decoder required at build time."""
import base64
import hashlib
import io
import re
import struct
import zipfile

# FFmpeg 9.0.2, generated solely from a synthetic color source:
# ffmpeg -f lavfi -i color=black:s=64x64:r=30 -frames:v 1 -an -c:v libx264 \
#   -profile:v baseline -pix_fmt yuv420p -movflags +faststart black.mp4
BLACK_FRAME = base64.b64decode(
    "AAAAIGZ0eXBpc29tAAACAGlzb21pc28yYXZjMW1wNDEAAAMPbW9vdgAAAGxtdmhkAAAAAAAAAAAAAAAAAAAD6AAAACIAAQAA"
    "AQAAAAAAAAAAAAAAAAEAAAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAgAAAjp0cmFrAAAAXHRraGQAAAADAAAAAAAAAAAAAAABAAAAAAAAACIAAAAAAAAAAAAAAAAAAAAAAAEAAAAAAAAAAAAA"
    "AAAAAAABAAAAAAAAAAAAAAAAAABAAAAAAEAAAABAAAAAAAAkZWR0cwAAABxlbHN0AAAAAAAAAAEAAAAiAAAAAAABAAAAAAGy"
    "bWRpYQAAACBtZGhkAAAAAAAAAAAAAAAAAAA8AAAAAgBVxAAAAAAALWhkbHIAAAAAAAAAAHZpZGUAAAAAAAAAAAAAAABWaWRl"
    "b0hhbmRsZXIAAAABXW1pbmYAAAAUdm1oZAAAAAEAAAAAAAAAAAAAACRkaW5mAAAAHGRyZWYAAAAAAAAAAQAAAAx1cmwgAAAA"
    "AQAAAR1zdGJsAAAAuXN0c2QAAAAAAAAAAQAAAKlhdmMxAAAAAAAAAAEAAAAAAAAAAAAAAAAAAAAAAEAAQABIAAAASAAAAAAA"
    "AAABFExhdmM2My4xLjEwMiBsaWJ4MjY0AAAAAAAAAAAAAAAAGP//AAAAL2F2Y0MBQsAK/+EAF2dCwArZBCbARAAAAwAEAAAD"
    "APA8SJkgAQAFaMuDyyAAAAAQcGFzcAAAAAEAAAABAAAAFGJ0cnQAAAAAAAJmEAAAAAAAAAAYc3R0cwAAAAAAAAABAAAAAQAA"
    "AgAAAAAcc3RzYwAAAAAAAAABAAAAAQAAAAEAAAABAAAAFHN0c3oAAAAAAAACjwAAAAEAAAAUc3RjbwAAAAAAAAABAAADPwAA"
    "AGF1ZHRhAAAAWW1ldGEAAAAAAAAAIWhkbHIAAAAAAAAAAG1kaXJhcHBsAAAAAAAAAAAAAAAALGlsc3QAAAAkqXRvbwAAABxk"
    "YXRhAAAAAQAAAABMYXZmNjMuMS4xMDIAAAAIZnJlZQAAApdtZGF0AAACcQYF//9t3EXpvebZSLeWLNgg2SPu73gyNjQgLSBj"
    "b3JlIDE2NSByMzIyMyAwNDgwY2IwIC0gSC4yNjQvTVBFRy00IEFWQyBjb2RlYyAtIENvcHlsZWZ0IDIwMDMtMjAyNSAtIGh0"
    "dHA6Ly93d3cudmlkZW9sYW4ub3JnL3gyNjQuaHRtbCAtIG9wdGlvbnM6IGNhYmFjPTAgcmVmPTMgZGVibG9jaz0xOjA6MCBh"
    "bmFseXNlPTB4MToweDExMSBtZT1oZXggc3VibWU9NyBwc3k9MSBwc3lfcmQ9MS4wMDowLjAwIG1peGVkX3JlZj0xIG1lX3Jh"
    "bmdlPTE2IGNocm9tYV9tZT0xIHRyZWxsaXM9MSA4eDhkY3Q9MCBjcW09MCBkZWFkem9uZT0yMSwxMSBmYXN0X3Bza2lwPTEg"
    "Y2hyb21hX3FwX29mZnNldD0tMiB0aHJlYWRzPTIgbG9va2FoZWFkX3RocmVhZHM9MSBzbGljZWRfdGhyZWFkcz0wIG5yPTAg"
    "ZGVjaW1hdGU9MSBpbnRlcmxhY2VkPTAgYmx1cmF5X2NvbXBhdD0wIGNvbnN0cmFpbmVkX2ludHJhPTAgYmZyYW1lcz0wIHdl"
    "aWdodHA9MCBrZXlpbnQ9MjUwIGtleWludF9taW49MjUgc2NlbmVjdXQ9NDAgaW50cmFfcmVmcmVzaD0wIHJjX2xvb2thaGVh"
    "ZD00MCByYz1jcmYgbWJ0cmVlPTEgY3JmPTIzLjAgcWNvbXA9MC42MCBxcG1pbj0wIHFwbWF4PTY5IHFwc3RlcD00IGlwX3Jh"
    "dGlvPTEuNDAgYXE9MToxLjAwAIAAAAAWZYiECfJigAChbJycnXXXXXXXXXXXXg=="
)


def aligned_entry(archive, name):
    entry = zipfile.ZipInfo(name)
    padding = -(archive.fp.tell() + 30 + len(name.encode("utf-8"))) % 4
    if padding:
        entry.extra = struct.pack("<HH", 0xD935, padding) + bytes(padding)
    entry.compress_type = zipfile.ZIP_STORED
    return entry


def write_movies(archive, movie_dir, rows, skip_startup_splash=False, skip_opening_video=False):
    if type(skip_startup_splash) is not bool:
        raise ValueError("skip_startup_splash must be boolean")
    if type(skip_opening_video) is not bool:
        raise ValueError("skip_opening_video must be boolean")
    movies = [p for p in sorted(movie_dir.rglob("*")) if p.is_file()]
    if skip_opening_video and not any(p.relative_to(movie_dir).as_posix() == "Opening.mp4" for p in movies):
        raise ValueError("Expected Movie/Opening.mp4")
    targets = {p for p in movies if re.fullmatch(
        r"AppleLogo/(?:[^/]+/)*mv_splash_[^/]+\.mp4", p.relative_to(movie_dir).as_posix())}
    if skip_startup_splash and len(targets) != 9:
        raise ValueError("Expected nine Apple Arcade splash clips")
    for path in movies:
        name = "Movie/" + path.relative_to(movie_dir).as_posix()
        opening = name == "Movie/Opening.mp4"
        replace = (skip_startup_splash and path in targets) or (skip_opening_video and opening)
        # Startup may resolve either APK assets or the indexed cache. Stream both
        # copies from the same source without buffering the full opening in RAM.
        prefixes = ["assets/gos-payload/"]
        if opening or name.startswith("Movie/AppleLogo/"):
            prefixes.insert(0, "assets/")
        digest = hashlib.sha256()
        with (io.BytesIO(BLACK_FRAME) if replace else path.open("rb")) as source:
            for prefix in prefixes:
                source.seek(0)
                entry = aligned_entry(archive, prefix + name)
                with archive.open(entry, "w") as dest:
                    for block in iter(lambda: source.read(1024 * 1024), b""):
                        if prefix == "assets/gos-payload/":
                            digest.update(block)
                        dest.write(block)
        rows.append(f"{digest.hexdigest()}\t{entry.file_size}\t{name}")
