#!/usr/bin/env python3
"""Build the Linux x86_64 shared libraries used by Firefox for H.264 and AAC."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

RELEASE = "ffmpeg-7.1.6"
ARCHIVE = RELEASE + ".tar.xz"
SHA256 = "d1406dea139dba8b99409d78222272fe25fe30cc5dad7e11c70874f45e4ed17f"
LIBS = ("libavcodec.so.61", "libavutil.so.59")
FILES = (*LIBS, "ffmpeg/COPYING.LGPLv2.1", "ffmpeg/README.txt",
         "ffmpeg/build_firefox_codecs.py", "ffmpeg/" + ARCHIVE)
RECIPE = Path(__file__).resolve()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(work):
    work.mkdir(parents=True, exist_ok=True)
    dest = work / "codecs"
    stamp = work / "codecs.json"
    if stamp.is_file() and all((dest / f).is_file() for f in FILES):
        cached = json.loads(stamp.read_text())
        if cached.get("recipe") == digest(RECIPE) and all(
                cached.get(f) == digest(dest / f) for f in FILES):
            return dest

    archive = work / "download" / ARCHIVE
    archive.parent.mkdir(exist_ok=True)
    if not archive.is_file():
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            source = RECIPE.with_name(ARCHIVE)
            if not source.is_file():
                source = Path(tmp) / ARCHIVE
                with urllib.request.urlopen("https://ffmpeg.org/releases/" + ARCHIVE, timeout=45) as response:
                    with source.open("wb") as out:
                        shutil.copyfileobj(response, out)
            if digest(source) != SHA256:
                raise SystemExit("SHA-256 incorrecto para " + ARCHIVE)
            shutil.copyfile(source, archive)
    if digest(archive) != SHA256:
        raise SystemExit("SHA-256 incorrecto para " + str(archive))

    with tempfile.TemporaryDirectory(dir=work) as tmp:
        subprocess.run(["tar", "-xJf", archive, "-C", tmp], check=True)
        src = Path(tmp) / RELEASE
        subprocess.run([
            "./configure", "--enable-cross-compile", "--arch=x86_64", "--target-os=linux",
            "--cc=zig cc -target x86_64-linux-gnu.2.31", "--ar=x86_64-linux-gnu-ar",
            "--nm=x86_64-linux-gnu-nm", "--ranlib=x86_64-linux-gnu-ranlib",
            "--strip=x86_64-linux-gnu-strip", "--disable-autodetect", "--disable-static",
            "--enable-shared", "--enable-pic", "--disable-programs", "--disable-doc",
            "--disable-debug", "--disable-network", "--disable-avdevice", "--disable-avfilter",
            "--disable-avformat", "--disable-postproc", "--disable-swresample", "--disable-swscale",
            "--disable-everything", "--enable-decoder=h264,aac,aac_latm",
            "--enable-parser=h264,aac,aac_latm", "--enable-pthreads", "--disable-iconv",
            "--disable-symver", "--prefix=/usr",
        ], cwd=src, check=True)
        # Zig links the legacy glibc sysctl symbol but lacks sys/sysctl.h on Linux.
        config = src / "config.h"
        config.write_text(config.read_text().replace("#define HAVE_SYSCTL 1", "#define HAVE_SYSCTL 0"))
        subprocess.run(["make", "-j5"], cwd=src, check=True)
        docs = dest / "ffmpeg"
        docs.mkdir(parents=True, exist_ok=True)
        for lib in LIBS:
            shutil.copyfile(src / lib.split(".")[0] / lib, dest / lib)
            subprocess.run(["x86_64-linux-gnu-strip", "--strip-unneeded", dest / lib], check=True)
        shutil.copyfile(src / "COPYING.LGPLv2.1", docs / "COPYING.LGPLv2.1")
        shutil.copyfile(archive, docs / ARCHIVE)
        shutil.copyfile(RECIPE, docs / RECIPE.name)
        (docs / "README.txt").write_text(
            f"Firefox uses shared libraries from {RELEASE} (https://ffmpeg.org), LGPL 2.1 or later.\n"
            "The original source, license and build script are included here. The script disables\n"
            "the obsolete sysctl probe in the generated configuration for the Linux target.\n"
            "Use Python 3.11+, tar, make, NASM, Zig 0.15.2 and x86_64-linux-gnu binutils.\n"
            "Run python3 build_firefox_codecs.py /path/to/work in this folder.\n"
            "Replace libavcodec.so.61 and libavutil.so.59 next to firefox-bin with the files\n"
            "from /path/to/work/codecs while Firefox is closed.\n")
    stamp.write_text(json.dumps({"recipe": digest(RECIPE), **{f: digest(dest / f) for f in FILES}}))
    return dest


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python3 build_firefox_codecs.py WORK_DIR")
    print(build(Path(sys.argv[1]).resolve()))
