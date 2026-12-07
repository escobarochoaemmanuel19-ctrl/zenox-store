#!/usr/bin/env python3
"""Stage unmodified Ubuntu Jammy GIMP 2.10 (GTK2) for LinuxRT on Zenox OS.

The pinned .deb packages in scripts/gimp-packages.json are verified by SHA-256 and
unpacked into the guest root /compat/linux (build/esp/COMPAT/LINUX), with long file
names, exactly where GIMP's compiled-in paths expect them:

  /usr/lib/x86_64-linux-gnu         GIMP, GEGL, babl, GTK2 and the libraries LinuxRT lacks
  /usr/lib/gimp/2.0                 plug-ins, modules, interpreters, environ
  /usr/share/gimp/2.0, /etc/gimp    data (brushes, patterns, icons, themes, menus, ...)

FAT32 has no symlinks: every library symlink (the SONAME ld.so opens) is materialised
as a copy of its target, and a versioned file reached only through such a link is not
copied twice. Libraries that RTBASE/RT*.LST already provide are not shadowed.

Zenox-specific files are added next to it:

  /opt/gimp/gimp-2.10    the unmodified executable (its folder carries zenox.env)
  /opt/gimp/zenox.env    environment read by the Linux launcher
  /opt/gimp/loaders.cache  gdk-pixbuf cache for the staged SVG loader
  /tmp/gimp/gimprc       first-run preferences (GIMP2_DIRECTORY=/tmp/gimp)
  /tmp/gimp/modulerc     modules GIMP must not load (udev, MIDI)
  GIMP.APP               desktop shortcut on the volume root

Usage:
  python3 scripts/stage_gimp.py                        # download, verify, stage into build/esp
  python3 scripts/stage_gimp.py --offline              # only use build/gimp/cache
  python3 scripts/stage_gimp.py --usb /Volumes/ZENOX   # also sync changed files to the USB
  python3 scripts/stage_gimp.py --deploy-only --usb /Volumes/ZENOX
"""
import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "build/gimp"
CACHE = WORK / "cache"
EXTRACT = WORK / "extract"
ESP = ROOT / "build/esp"
GUEST = Path("COMPAT/LINUX")
GUEST_PREFIX = "/compat/linux"
STAGED_LIST = WORK / "staged-files.json"
# Kernel LINUX_PATH_MAX (192) counts the trailing NUL.
GUEST_PATH_MAX = 191
LIB_DIRS = (
    "lib/x86_64-linux-gnu",
    "usr/lib/x86_64-linux-gnu",
)
FAT_FORBIDDEN = set('"*:<>?\\|')

# Pieces whose dependencies are not staged: Ghostscript (file-ps), FFmpeg
# (GEGL ff-load/ff-save) and SuiteSparse (GEGL matting-levin). GIMP and GEGL
# skip a missing plug-in or operation module; nothing else needs them.
EXCLUDED_PREFIXES = (
    "usr/lib/gimp/2.0/plug-ins/file-ps/",
    "usr/lib/x86_64-linux-gnu/gegl-0.4/ff-load.so",
    "usr/lib/x86_64-linux-gnu/gegl-0.4/ff-save.so",
    "usr/lib/x86_64-linux-gnu/gegl-0.4/matting-levin.so",
    "usr/bin/",
    "usr/include/",
    "usr/share/man/",
    "usr/share/lintian/",
    "usr/share/bug/",
    "usr/share/metainfo/",
    "usr/share/applications/",
    "usr/share/gtk-doc/",
)
KEPT_LOCALES = ("es",)

# Plug-ins queried on first start (each one is a fork+exec). The rest stay
# installed: add their folders to plug-in-path in /tmp/gimp/gimprc.
PLUG_INS = (
    "file-png", "file-jpeg", "file-bmp", "file-gif-load", "file-gif-save",
    "file-pnm", "file-tiff", "file-webp", "file-ico",
)
# Modules that probe udev/MIDI devices Zenox does not expose to Linux apps.
# GIMP matches each loaded module's full path (strstr + separator check in
# gimpmoduledb.c), so a bare file name never inhibits anything.
INHIBITED_MODULES = tuple(f"/usr/lib/gimp/2.0/modules/{m}"
                          for m in ("libcontroller-linux-input.so", "libcontroller-midi.so"))

GUEST_EXE = f"{GUEST_PREFIX}/opt/gimp/gimp-2.10"

ZENOX_ENV = """\
# Entorno de GIMP 2.10 en Zenox OS (lo lee el lanzador Linux, una variable por linea).
GIMP2_DIRECTORY=/tmp/gimp
HOME=/tmp
LANG=C.UTF-8
# El servidor X11 de Zenox no implementa glifos/trapecios RENDER: cairo-xlib usa su
# compositor de respaldo (imagen local + PutImage), que solo requiere el protocolo base.
CAIRO_DEBUG=xrender-version=-1.-1
GDK_PIXBUF_MODULE_FILE=/opt/gimp/loaders.cache
GTK_IM_MODULE=gtk-im-context-simple
NO_AT_BRIDGE=1
GIO_USE_VFS=local
GIO_USE_VOLUME_MONITOR=unix
GSETTINGS_BACKEND=memory
DBUS_SESSION_BUS_ADDRESS=unix:path=/run/zenox-no-session-bus
"""

GIMPRC = """\
# GIMP 2.10 en Zenox OS: preferencias iniciales (GIMP las reescribe al salir).
(num-processors 1)
(tile-cache-size 512M)
(swap-path "/tmp/gimp")
(temp-path "/tmp/gimp/tmp")
(use-opencl no)
(check-updates no)
(show-tips no)
(icon-theme "Legacy")
(theme "System")
(module-load-inhibit "{inhibit}")
(plug-in-path "${{gimp_dir}}/plug-ins:{plug_ins}")
"""

# gdk-pixbuf-query-loaders output for librsvg's loader (librsvg2-common 2.52).
LOADERS_CACHE = """\
# GdkPixbuf Image Loader Modules file (Zenox OS, GIMP)
"/usr/lib/x86_64-linux-gnu/gdk-pixbuf-2.0/2.10.0/loaders/libpixbufloader-svg.so"
"svg" 6 "gdk-pixbuf" "Scalable Vector Graphics" "LGPL"
"image/svg+xml" "image/svg" "image/svg-xml" "image/vnd.adobe.svg+xml" "text/xml-svg" "image/svg+xml-compressed" ""
"svg" "svgz" "svg.gz" ""
" <svg" "*    " 100
" <!DOCTYPE svg" "*             " 100

"""

SHORTCUT = f"""\
NAME=GIMP 2.10
CMD=linux runloop startx {GUEST_EXE} --new-instance --no-splash --no-shm
"""


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch(package: dict, offline: bool) -> Path:
    archive = CACHE / package["url"].rsplit("/", 1)[1]
    if not archive.exists():
        if offline:
            raise SystemExit(f"Falta {archive} (modo --offline).")
        CACHE.mkdir(parents=True, exist_ok=True)
        # A stalled IPv6 route otherwise costs minutes per package before
        # urllib falls back to the mirror's IPv4 address.
        socket.setdefaulttimeout(20)
        temporary = archive.with_suffix(".download")
        urllib.request.urlretrieve(package["url"], temporary)
        if sha256(temporary) != package["sha256"]:
            temporary.unlink()
            raise SystemExit("SHA-256 del paquete no coincide: " + package["package"])
        temporary.replace(archive)
    if sha256(archive) != package["sha256"]:
        raise SystemExit("SHA-256 del paquete en cache no coincide: " + package["package"])
    return archive


def unpack(package: dict, archive: Path) -> Path:
    tree = EXTRACT / package["package"]
    stamp = tree / ".zenox-sha256"
    if stamp.is_file() and stamp.read_text() == package["sha256"]:
        return tree
    shutil.rmtree(tree, ignore_errors=True)
    tree.mkdir(parents=True)
    subprocess.run(["ar", "-x", str(archive)], cwd=tree, check=True)
    payload = next(tree.glob("data.tar.*"))
    subprocess.run(["tar", "-xf", payload.name], cwd=tree, check=True)
    for member in tree.glob("*.tar.*"):
        member.unlink()
    (tree / "debian-binary").unlink(missing_ok=True)
    stamp.write_text(package["sha256"])
    return tree


def base_runtime_leaves() -> set[str]:
    """Library leaf names that the LinuxRT manifests already serve (lower case)."""
    leaves = set()
    for folder in (ROOT / "LINUXRT", ESP / "LINUXRT"):
        for manifest in folder.glob("RT*.LST"):
            if manifest.name.upper() == "RTGIMP.LST":
                continue
            for line in manifest.read_text(errors="ignore").splitlines():
                if "<-" in line:
                    leaves.add(line.split("<-", 1)[1].strip().rsplit("/", 1)[-1].lower())
    return leaves


def excluded(rel: str) -> bool:
    if rel.startswith(EXCLUDED_PREFIXES):
        return True
    if rel.startswith("usr/share/doc/"):
        return not rel.endswith("/copyright")
    if rel.startswith("usr/share/locale/"):
        parts = rel.split("/")
        return len(parts) > 3 and parts[3] not in KEPT_LOCALES
    return False


def in_lib_dir(rel: str) -> bool:
    return rel.rsplit("/", 1)[0] in LIB_DIRS if "/" in rel else False


def collect(trees: list[Path], base: set[str]) -> tuple[dict[str, Path], list[str]]:
    """Guest path -> source file, after exclusions, symlink materialisation and dedupe."""
    files: dict[str, Path] = {}
    aliased: set[str] = set()
    notes: list[str] = []
    for tree in trees:
        for path in sorted(tree.rglob("*")):
            rel = path.relative_to(tree).as_posix()
            if rel.startswith(".zenox") or path.is_dir() and not path.is_symlink():
                continue
            if excluded(rel):
                continue
            if path.is_symlink():
                target = path.resolve()
                if not target.is_file():
                    notes.append(f"enlace sin archivo destino omitido: {rel}")
                    continue
                if target.parent == path.parent.resolve():
                    aliased.add((path.parent / target.name).relative_to(tree).as_posix())
                files[rel] = target
            elif path.is_file():
                files[rel] = path
    for rel in sorted(files):
        if in_lib_dir(rel) and rel in aliased and not rel.endswith(".so"):
            del files[rel]  # versioned real name; ld.so opens the SONAME copy
    for rel in sorted(files):
        leaf = rel.rsplit("/", 1)[-1].lower()
        if in_lib_dir(rel) and leaf in base:
            del files[rel]
            notes.append(f"ya en LinuxRT, no se duplica: {rel}")
    for rel in sorted(files):
        guest = f"{GUEST_PREFIX}/{rel}"
        if len(guest) > GUEST_PATH_MAX or FAT_FORBIDDEN & set(rel):
            del files[rel]
            notes.append(f"ruta no valida para LinuxRT/FAT32 omitida: {rel}")
    return files, notes


def copy_data(src: Path, dst: Path) -> None:
    """Copy bytes and mtime only: no xattrs, so no AppleDouble ._ files on FAT32."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    stat = src.stat()
    os.utime(dst, (stat.st_atime, stat.st_mtime))


def up_to_date(src: Path, dst: Path) -> bool:
    # FAT32 stores modification times with 2-second granularity.
    return dst.is_file() and dst.stat().st_size == src.stat().st_size \
        and dst.stat().st_mtime + 2 >= src.stat().st_mtime


def write_if_changed(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file() or path.read_text() != text:
        path.write_text(text)


def zenox_files(files: dict[str, Path]) -> dict[str, str]:
    plug_in_root = "/usr/lib/gimp/2.0/plug-ins"
    plug_ins = [f"{plug_in_root}/{name}" for name in PLUG_INS
                if f"usr/lib/gimp/2.0/plug-ins/{name}/{name}" in files]
    return {
        "opt/gimp/zenox.env": ZENOX_ENV,
        "opt/gimp/loaders.cache": LOADERS_CACHE,
        "tmp/gimp/gimprc": GIMPRC.format(inhibit=":".join(INHIBITED_MODULES),
                                         plug_ins=":".join(plug_ins)),
        # gimp_modules_load() takes the inhibit list from modulerc, which it
        # rewrites on exit; gimprc's module-load-inhibit alone is not applied.
        "tmp/gimp/modulerc": ("# GIMP modulerc\n\n(module-load-inhibit \"{}\")\n\n"
                              "# end of modulerc\n").format(":".join(INHIBITED_MODULES)),
        "tmp/gimp/tmp/README.TXT": "Archivos temporales de GIMP en Zenox OS.\n",
    }


def stage(packages: list[dict], offline: bool) -> None:
    trees = [unpack(p, fetch(p, offline)) for p in packages]
    files, notes = collect(trees, base_runtime_leaves())
    exe = next(t / "usr/bin/gimp-2.10" for t in trees if (t / "usr/bin/gimp-2.10").is_file())
    files["opt/gimp/gimp-2.10"] = exe
    copied = skipped = 0
    for rel, src in sorted(files.items()):
        dst = ESP / GUEST / rel
        if up_to_date(src, dst):
            skipped += 1
            continue
        copy_data(src, dst)
        copied += 1
    generated = zenox_files(files)
    for rel, text in generated.items():
        write_if_changed(ESP / GUEST / rel, text)
    write_if_changed(ESP / "GIMP.APP", SHORTCUT)
    staged = sorted(set(files) | set(generated))
    STAGED_LIST.write_text(json.dumps(staged, indent=1) + "\n")
    total = sum(src.stat().st_size for src in files.values())
    (WORK / "provenance.json").write_text(json.dumps({
        "packages": packages, "binary_modified": False,
        "excluded": list(EXCLUDED_PREFIXES), "notes": notes,
        "files": len(staged), "bytes": total,
        "launch": SHORTCUT.splitlines()[1].removeprefix("CMD="),
    }, indent=2) + "\n")
    for note in notes:
        if not note.startswith("ya en LinuxRT"):
            print("aviso:", note)
    print(f"GIMP 2.10 staged en {ESP / GUEST}: {len(staged)} archivos, {total / 1e6:.1f} MB "
          f"({copied} copiados, {skipped} sin cambios, "
          f"{sum(n.startswith('ya en LinuxRT') for n in notes)} libs ya presentes en LinuxRT).")


def deploy(usb: Path) -> None:
    if not (usb / "EFI/BOOT").is_dir():
        raise SystemExit(f"{usb}/EFI/BOOT no existe: ¿esta montada la USB?")
    if not STAGED_LIST.is_file() or not (ESP / GUEST / "opt/gimp/gimp-2.10").is_file():
        raise SystemExit("GIMP no esta staged: ejecuta make stage-gimp.")
    copied = skipped = 0
    for rel in json.loads(STAGED_LIST.read_text()):
        src, dst = ESP / GUEST / rel, usb / GUEST / rel
        if rel.startswith("tmp/gimp/") and dst.exists():
            skipped += 1  # keep the user's preferences after the first deploy
            continue
        if up_to_date(src, dst):
            skipped += 1
            continue
        copy_data(src, dst)
        copied += 1
    copy_data(ESP / "GIMP.APP", usb / "GIMP.APP")
    # macOS writes AppleDouble "._name" companions on FAT32; GIMP would try to
    # parse them as brushes, plug-ins or rc files.
    for folder in ("opt/gimp", "tmp/gimp", "usr/lib/gimp", "usr/share/gimp", "etc/gimp"):
        for junk in (usb / GUEST / folder).rglob("._*"):
            junk.unlink(missing_ok=True)
    (usb / "._GIMP.APP").unlink(missing_ok=True)
    print(f"GIMP 2.10 desplegado en {usb / GUEST} ({copied} copiados, {skipped} sin cambios).")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--usb", type=Path, help="volumen de datos de la USB (p. ej. /Volumes/ZENOX)")
    parser.add_argument("--offline", action="store_true", help="no descargar; usar build/gimp/cache")
    parser.add_argument("--deploy-only", action="store_true", help="no re-stage; solo sincroniza a --usb")
    args = parser.parse_args()
    if not args.deploy_only:
        packages = json.loads((ROOT / "scripts/gimp-packages.json").read_text())
        stage(packages, args.offline)
    if args.usb:
        deploy(args.usb)


if __name__ == "__main__":
    main()
