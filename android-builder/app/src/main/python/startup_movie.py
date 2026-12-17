"""Shared by Chaquopy and the Windows provider. No decoder required at build time."""
import base64
import hashlib
import io
import re
import struct
import zipfile

# FFmpeg 9.0.2, synthetic video and silence only. Multiple frames give the
# player time to prepare before EOF. Both original startup videos have audio.
# ffmpeg -f lavfi -i color=black:s=512x288:r=30:d=0.5 \
#   -f lavfi -i anullsrc=r=48000:cl=stereo:d=0.5 -c:v libx264 -profile:v baseline \
#   -pix_fmt yuv420p -bsf:v filter_units=remove_types=6 -c:a aac -b:a 64k \
#   -movflags +faststart skip.mp4
SKIP_CLIP = base64.b64decode(
    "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"
    "AAAAAQAAABkAAAABAAAAYXVkdGEAAABZbWV0YQAAAAAAAAAhaGRscgAAAAAAAAAAbWRpcmFwcGwAAAAAAAAAAAAAAAAsaWxz"
    "dAAAACSpdG9vAAAAHGRhdGEAAAABAAAAAExhdmY2My4xLjEwMgAAAAhmcmVlAAADDW1kYXTcAExhdmM2My4xLjEwMgBCIAjB"
    "GDgAAAHBZYiEC/JigACrzJycnJycnJycnJycnJycnJycnJycnJycnJycnJycnJ1111111111111111111111111111111111"
    "111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111"
    "111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111"
    "111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111"
    "111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111"
    "111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111"
    "1111111111111111111111111111114hEARgjBwhEARgjBwAAAAHQZo4F+AJBiEQBGCMHCEQBGCMHAAAAAhBmlQF+AJBgCEQ"
    "BGCMHAAAAAdBmmAvwBIMIRAEYIwcIRAEYIwcAAAAB0GagC/AEgwhEARgjBwAAAAHQZqgL8ASDCEQBGCMHCEQBGCMHAAAAAdB"
    "msAvwBIMIRAEYIwcAAAAB0Ga4C/AEgwhEARgjBwhEARgjBwAAAAHQZsAL8ASDCEQBGCMHCEQBGCMHAAAAAdBmyAvwBIMIRAE"
    "YIwcAAAAB0GbQC/AEgwhEARgjBwhEARgjBwAAAAHQZtgL8ASDCEQBGCMHAAAAAdBm4AvwBIMIRAEYIwcIRAEYIwcAAAAB0Gb"
    "oCvAEgwhEARgjBwAAAAHQZvAJ8ASDCEQBGCMHCEQBGCMHA=="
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
        with (io.BytesIO(SKIP_CLIP) if replace else path.open("rb")) as source:
            for prefix in prefixes:
                source.seek(0)
                entry = aligned_entry(archive, prefix + name)
                with archive.open(entry, "w") as dest:
                    for block in iter(lambda: source.read(1024 * 1024), b""):
                        if prefix == "assets/gos-payload/":
                            digest.update(block)
                        dest.write(block)
        rows.append(f"{digest.hexdigest()}\t{entry.file_size}\t{name}")
