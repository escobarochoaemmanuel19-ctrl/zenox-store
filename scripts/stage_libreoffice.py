#!/usr/bin/env python3
"""Stage unmodified Ubuntu Jammy LibreOffice 7.3 for LinuxRT on Zenox OS.

The pinned .deb packages in scripts/libreoffice-packages.json are verified by
SHA-256 and unpacked into the guest root /compat/linux (build/esp/COMPAT/LINUX)
at the paths LibreOffice was built for:

  /usr/lib/libreoffice              program (oosplash, soffice.bin, components), share, presets
  /usr/share/libreoffice, /etc/libreoffice   the targets of its symlinks
  /usr/lib/x86_64-linux-gnu         the libraries LinuxRT lacks (ICU, Boost, NSS, ...)

FAT32 has no symlinks. LibreOffice's packaging links whole folders across the
tree (/usr/lib/libreoffice/share -> /usr/share/libreoffice/share, registry and
config under /etc), so links are resolved inside the merged package root and
both file and folder links are materialised as copies. Libraries LinuxRT
already serves are not shadowed.

The package set comes from --resolve: LibreOffice's own packages plus the
library packages reachable through Depends that provide a DT_NEEDED of some
staged ELF file, and Avahi for LinuxRT's libcups. GStreamer and the GTK/Qt
VCL plug-ins are not staged (SKIPPED_COMPONENTS). After staging, the DT_NEEDED
closure of every staged ELF and the LinuxRT libraries it reaches is checked.

dpkg maintainer scripts do not run here; their effects are reproduced: the
.xcd configuration files that ucf copies into /etc/libreoffice/registry.

Zenox-specific files:

  /usr/lib/libreoffice/program/zenox.env   environment read by the Linux launcher
  /tmp/libreoffice/README.TXT              user profile folder (HOME)
  LOFFICE.APP                              desktop shortcut on the volume root

Usage:
  python3 scripts/stage_libreoffice.py --resolve        # (re)pin the package list
  python3 scripts/stage_libreoffice.py                  # download, verify, stage into build/esp
  python3 scripts/stage_libreoffice.py --usb /Volumes/ZENOX
  python3 scripts/stage_libreoffice.py --deploy-only --usb /Volumes/ZENOX
"""
import argparse
import json
import posixpath
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stage_gimp import (  # noqa: E402  shared helpers (no GIMP state)
    sha256, copy_data, up_to_date, write_if_changed, base_runtime_leaves,
    GUEST, GUEST_PREFIX, GUEST_PATH_MAX, FAT_FORBIDDEN, LIB_DIRS,
)

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "build/libreoffice"
CACHE = WORK / "cache"
EXTRACT = WORK / "extract"
ESP = ROOT / "build/esp"
PACKAGES = ROOT / "scripts/libreoffice-packages.json"
INDEX = ROOT / "build/gimp/jammy-index.json"
MIRROR = "https://archive.ubuntu.com/ubuntu/"
STAGED_LIST = WORK / "staged-files.json"

ROOTS = (
    "libreoffice-core", "libreoffice-common", "libreoffice-writer", "libreoffice-calc",
    "libreoffice-base-core", "libreoffice-style-colibre", "ure", "uno-libs-private",
    "fonts-opensymbol", "lp-solve",
    # LinuxRT's libcups.so.2 (linked by vcl) needs Avahi, which LinuxRT lacks.
    "libavahi-client3",
)
# Packages LibreOffice's Depends name that are not libraries (tools, config
# frameworks) or that LinuxRT provides as a whole.
NOT_STAGED = {
    "libc6", "libgcc-s1", "libstdc++6", "ucf", "fontconfig", "fontconfig-config",
    "debconf", "dpkg", "perl", "python3", "dbus",
}

PROGRAM = "usr/lib/libreoffice/program"
# Optional components whose libraries are not staged: media playback
# (GStreamer), printing (CUPS dialog lives in vcl, which links cups; kept),
# digital signatures with GPG, the KDE/Qt/GTK VCL plug-ins (gen is used).
SKIPPED_COMPONENTS = (
    f"{PROGRAM}/libavmediagst.so",
    f"{PROGRAM}/libvclplug_gtk3lo.so",
    f"{PROGRAM}/libvclplug_kf5lo.so",
    f"{PROGRAM}/libvclplug_qt5lo.so",
)
EXCLUDED_PREFIXES = (
    "usr/bin/", "usr/sbin/", "usr/include/", "usr/share/man/", "usr/share/lintian/",
    "usr/share/bug/", "usr/share/metainfo/", "usr/share/applications/",
    "usr/share/gtk-doc/", "usr/share/bash-completion/", "usr/share/mime/",
    "usr/share/icons/", "usr/share/application-registry/", "usr/share/mime-info/",
    "usr/share/apport/", "usr/lib/mime/", "etc/apparmor.d/", "usr/share/zsh/",
)
KEPT_LOCALES = ("es",)
REGISTRY_SOURCE = "usr/lib/libreoffice/share/.registry/"

# oosplash, as /usr/bin/libreoffice does: it runs soffice.bin and starts it again
# when it exits with 81 (the restart LibreOffice asks for after creating the
# user profile on first start).
GUEST_EXE = f"{GUEST_PREFIX}/{PROGRAM}/oosplash"

ZENOX_ENV = """\
# Entorno de LibreOffice 7.3 en Zenox OS (lo lee el lanzador Linux, una variable por linea).
HOME=/tmp/libreoffice
# Como en Ubuntu, donde program/libuno_*.so.3 son enlaces: la carpeta del programa va
# primero para que $ORIGIN de las bibliotecas UNO sea program/ (alli esta libreglo.so).
LD_LIBRARY_PATH=/usr/lib/libreoffice/program:/lib64:/lib/x86_64-linux-gnu:/usr/lib64:/usr/lib/x86_64-linux-gnu:/lib:/usr/lib
LANG=C.UTF-8
# VCL dibuja directamente con Xlib: sin GTK, sin D-Bus ni temas.
SAL_USE_VCLPLUGIN=gen
SAL_DISABLE_OPENGL=1
SAL_DISABLEGL=1
SAL_NO_NWF=1
SAL_ENABLESKIA=0
SAL_DISABLESKIA=1
SAL_DISABLE_JAVA=1
SAL_NO_MOUSEGRABS=1
CAIRO_DEBUG=xrender-version=-1.-1
NO_AT_BRIDGE=1
GIO_USE_VFS=local
GSETTINGS_BACKEND=memory
DBUS_SESSION_BUS_ADDRESS=unix:path=/run/zenox-no-session-bus
"""

SHORTCUT = f"""\
NAME=LibreOffice 7.3
CMD=linux runloop startx {GUEST_EXE} --writer --norestore --nologo
"""


# ---------------------------------------------------------------- packages --

def split_depends(field: str) -> list[list[str]]:
    groups = []
    for group in field.split(","):
        alts = [re.sub(r"\s*\(.*?\)|:any|\s+", "", alt) for alt in group.split("|")]
        groups.append([a for a in alts if a])
    return [g for g in groups if g]


def package_record(index: dict, name: str) -> dict | None:
    packages, providers = index["packages"], index["providers"]
    if name in packages:
        return packages[name]
    for real in providers.get(name, []):
        if real in packages:
            return packages[real]
    return None


def pinned(record: dict) -> dict:
    return {"package": record["Package"], "version": record["Version"],
            "url": MIRROR + record["Filename"], "sha256": record["SHA256"],
            "size": int(record["Size"])}


def fetch(package: dict) -> Path:
    archive = CACHE / package["url"].rsplit("/", 1)[1]
    if not archive.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        temporary = archive.with_suffix(".download")
        # curl over IPv4: urllib stalls on this mirror's IPv6 route for every package.
        subprocess.run(["curl", "-4", "-sSfL", "--retry", "3", "-o", str(temporary), package["url"]],
                       check=True)
        if sha256(temporary) != package["sha256"]:
            temporary.unlink()
            raise SystemExit("SHA-256 del paquete no coincide: " + package["package"])
        temporary.replace(archive)
    if sha256(archive) != package["sha256"]:
        raise SystemExit("SHA-256 del paquete en cache no coincide: " + package["package"])
    return archive


def unpack(package: dict) -> Path:
    tree = EXTRACT / package["package"]
    stamp = tree / ".zenox-sha256"
    if stamp.is_file() and stamp.read_text() == package["sha256"]:
        return tree
    archive = fetch(package)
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


# --------------------------------------------------------------------- ELF --

def elf_dynamic(path: Path) -> tuple[str | None, list[str]] | None:
    """(DT_SONAME, [DT_NEEDED]) of a 64-bit little-endian ELF, else None."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        return None
    phoff, = struct.unpack_from("<Q", data, 0x20)
    phentsize, phnum = struct.unpack_from("<HH", data, 0x36)
    loads, dynamic = [], None
    for i in range(phnum):
        p_type, _, p_offset, p_vaddr, _, p_filesz, _, _ = struct.unpack_from(
            "<IIQQQQQQ", data, phoff + i * phentsize)
        if p_type == 1:
            loads.append((p_vaddr, p_offset, p_filesz))
        elif p_type == 2:
            dynamic = (p_offset, p_filesz)
    if not dynamic:
        return None

    def offset(vaddr: int) -> int:
        for start, off, size in loads:
            if start <= vaddr < start + size:
                return off + vaddr - start
        raise ValueError(vaddr)

    strtab, needed, soname = None, [], None
    for i in range(dynamic[1] // 16):
        tag, value = struct.unpack_from("<qQ", data, dynamic[0] + i * 16)
        if tag == 0:
            break
        if tag == 5:
            strtab = offset(value)
        elif tag == 1:
            needed.append(value)
        elif tag == 14:
            soname = value

    def string(at: int) -> str:
        end = data.index(b"\0", strtab + at)
        return data[strtab + at:end].decode()

    if strtab is None:
        return None
    return (string(soname) if soname is not None else None), [string(n) for n in needed]


def resolve() -> None:
    """Pin LibreOffice's packages and the library packages its ELF files need."""
    index = json.loads(INDEX.read_text())
    base = base_runtime_leaves()
    # Library packages reachable from the roots through Depends.
    chosen: dict[str, dict] = {}
    queue = list(ROOTS)
    while queue:
        name = queue.pop()
        record = package_record(index, name)
        if record is None or record["Package"] in chosen or record["Package"] in NOT_STAGED:
            continue
        if record["Package"] not in ROOTS and not record["Package"].startswith(("lib", "uno-", "ure")):
            continue
        chosen[record["Package"]] = record
        for group in split_depends(record.get("Depends", "") + "," + record.get("Pre-Depends", "")):
            queue.append(group[0])
    trees = {name: unpack(pinned(record)) for name, record in chosen.items()}
    # soname -> (package, ELF) over every candidate library.
    provided: dict[str, tuple[str, Path]] = {}
    elves: dict[tuple[str, str], list[str]] = {}
    for name, tree in trees.items():
        for path in tree.rglob("*"):
            if path.is_symlink() or not path.is_file():
                continue
            rel = path.relative_to(tree).as_posix()
            info = elf_dynamic(path)
            if info is None:
                continue
            soname, needed = info
            elves[(name, rel)] = needed
            provided.setdefault(soname or path.name, (name, path))
    # Closure from every ELF of LibreOffice's own packages.
    needed_packages = set(n for n in ROOTS if n in chosen)
    work = [needs for (name, rel), needs in elves.items()
            if name in needed_packages and rel not in SKIPPED_COMPONENTS]
    seen: set[str] = set()
    missing: dict[str, int] = {}
    while work:
        for soname in work.pop():
            if soname in seen:
                continue
            seen.add(soname)
            if soname.lower() in base:
                continue
            if soname not in provided:
                missing[soname] = missing.get(soname, 0) + 1
                continue
            name, path = provided[soname]
            needed_packages.add(name)
            work.append(elves[(name, path.relative_to(trees[name]).as_posix())])
    pins = [pinned(chosen[n]) for n in sorted(needed_packages)]
    PACKAGES.write_text(json.dumps(pins, indent=1) + "\n")
    print(f"{len(pins)} paquetes ({sum(p['size'] for p in pins) / 1e6:.1f} MB .deb) en {PACKAGES}")
    for soname in sorted(missing):
        print("sin proveedor:", soname)


# ------------------------------------------------------------------- stage --

def excluded(rel: str) -> bool:
    if rel.startswith(EXCLUDED_PREFIXES) or rel in SKIPPED_COMPONENTS:
        return True
    if rel.startswith("usr/share/doc/"):
        return not rel.endswith("/copyright")
    if rel.startswith("usr/share/locale/"):
        parts = rel.split("/")
        return len(parts) > 3 and parts[3] not in KEPT_LOCALES
    return False


def merged_root(trees: list[Path]) -> tuple[dict[str, Path], dict[str, str], set[str]]:
    """Files, symlinks (rel -> link text) and folders of all packages together."""
    files: dict[str, Path] = {}
    links: dict[str, str] = {}
    folders: set[str] = {""}
    for tree in trees:
        for path in tree.rglob("*"):
            rel = path.relative_to(tree).as_posix()
            if rel.startswith(".zenox"):
                continue
            if path.is_symlink():
                links[rel] = str(path.readlink())
            elif path.is_dir():
                folders.add(rel)
            elif path.is_file():
                files[rel] = path
    return files, links, folders


def follow(rel: str, links: dict[str, str], depth: int = 0) -> str:
    """`rel` with every symlinked component resolved inside the merged root."""
    if depth > 40:
        return rel
    parts = rel.split("/")
    for i in range(1, len(parts) + 1):
        head = "/".join(parts[:i])
        if head in links:
            target = links[head]
            base = "" if target.startswith("/") else posixpath.dirname(head)
            joined = posixpath.normpath(posixpath.join(base, target.lstrip("/")))
            rest = "/".join(parts[i:])
            return follow(posixpath.join(joined, rest) if rest else joined, links, depth + 1)
    return rel


def collect(trees: list[Path], base: set[str]) -> tuple[dict[str, Path], list[str]]:
    files, links, folders = merged_root(trees)
    notes: list[str] = []
    out = dict(files)
    for link in sorted(links):
        target = follow(link, links)
        if target in files:
            out[link] = files[target]
        elif target in folders:
            prefix = target + "/"
            for rel, src in files.items():
                if rel.startswith(prefix):
                    out[link + "/" + rel[len(prefix):]] = src
            # Links inside the linked folder.
            for inner in links:
                if inner.startswith(prefix):
                    resolved = follow(inner, links)
                    if resolved in files:
                        out[link + "/" + inner[len(prefix):]] = files[resolved]
        else:
            notes.append(f"enlace sin destino omitido: {link} -> {links[link]}")
    # dpkg's postinst (ucf) installs share/.registry/*.xcd as real files in
    # /etc/libreoffice/registry, the configuration layer fundamentalrc names;
    # share/registry is a link to that folder.
    for rel, src in list(out.items()):
        if rel.startswith(REGISTRY_SOURCE):
            sub = rel[len(REGISTRY_SOURCE):]
            del out[rel]
            out[f"etc/libreoffice/registry/{sub}"] = src
            out[f"usr/lib/libreoffice/share/registry/{sub}"] = src
    for rel in sorted(out):
        if excluded(rel):
            del out[rel]
    # A versioned library reached through its SONAME link is copied once.
    for rel in sorted(out):
        if rel.rsplit("/", 1)[0] in LIB_DIRS and rel not in links and not rel.endswith(".so") \
                and any(l.rsplit("/", 1)[0] == rel.rsplit("/", 1)[0] and out.get(l) == out[rel]
                        for l in links if l in out):
            del out[rel]
    for rel in sorted(out):
        leaf = rel.rsplit("/", 1)[-1].lower()
        if rel.rsplit("/", 1)[0] in LIB_DIRS and leaf in base:
            del out[rel]
            notes.append(f"ya en LinuxRT, no se duplica: {rel}")
    for rel in sorted(out):
        guest = f"{GUEST_PREFIX}/{rel}"
        if len(guest) > GUEST_PATH_MAX or FAT_FORBIDDEN & set(rel):
            del out[rel]
            notes.append(f"ruta no valida para LinuxRT/FAT32 omitida: {rel}")
    return out, notes


# Provided by LinuxRT's libc6/libgcc/libstdc++ (never in the RT*.LST closure walk).
LIBC_SONAMES = {
    "libc.so.6", "libm.so.6", "libdl.so.2", "libpthread.so.0", "librt.so.1",
    "ld-linux-x86-64.so.2", "libgcc_s.so.1", "libstdc++.so.6", "libresolv.so.2",
    "libutil.so.1",
}


def runtime_library_files() -> dict[str, Path | None]:
    """Leaf name (lower case) -> LinuxRT file serving it, from the RT*.LST manifests."""
    found: dict[str, Path | None] = {}
    for folder in (ROOT / "LINUXRT", ESP / "LINUXRT"):
        for manifest in folder.glob("RT*.LST"):
            if manifest.name.upper() == "RTGIMP.LST":
                continue
            for line in manifest.read_text(errors="ignore").splitlines():
                if "<-" not in line:
                    continue
                short = line.split()[1]
                leaf = line.split("<-", 1)[1].strip().rsplit("/", 1)[-1].lower()
                if found.get(leaf) is None:
                    found[leaf] = next((q for q in folder.rglob(short) if q.is_file()), None)
    return found


def check_closure(staged: list[str]) -> list[str]:
    """DT_NEEDED that nothing serves, walking staged ELFs and the LinuxRT libraries they reach."""
    avail = runtime_library_files()
    for folder in ("usr/lib/x86_64-linux-gnu", "lib/x86_64-linux-gnu", PROGRAM, "usr/lib/lp_solve"):
        for path in (ESP / GUEST / folder).glob("*.so*"):
            if path.is_file():
                avail.setdefault(path.name.lower(), path)
    todo = [ESP / GUEST / rel for rel in staged if ".so" in rel or rel.endswith(".bin")]
    seen: set[Path] = set()
    missing: set[str] = set()
    while todo:
        path = todo.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        info = elf_dynamic(path)
        if info is None:
            continue
        for soname in info[1]:
            if soname in LIBC_SONAMES:
                continue
            if soname.lower() not in avail:
                missing.add(f"{soname} (de {path.name})")
            elif avail[soname.lower()] is not None:
                todo.append(avail[soname.lower()])
    return sorted(missing)


def stage() -> None:
    packages = json.loads(PACKAGES.read_text())
    trees = [unpack(p) for p in packages]
    files, notes = collect(trees, base_runtime_leaves())
    copied = skipped = 0
    for rel, src in sorted(files.items()):
        dst = ESP / GUEST / rel
        if up_to_date(src, dst):
            skipped += 1
            continue
        copy_data(src, dst)
        copied += 1
    generated = {
        f"{PROGRAM}/zenox.env": ZENOX_ENV,
        "tmp/libreoffice/README.TXT": "Perfil de LibreOffice en Zenox OS (HOME).\n",
    }
    for rel, text in generated.items():
        write_if_changed(ESP / GUEST / rel, text)
    write_if_changed(ESP / "LOFFICE.APP", SHORTCUT)
    staged = sorted(set(files) | set(generated))
    STAGED_LIST.parent.mkdir(parents=True, exist_ok=True)
    STAGED_LIST.write_text(json.dumps(staged, indent=1) + "\n")
    total = sum(src.stat().st_size for src in files.values())
    (WORK / "provenance.json").write_text(json.dumps({
        "packages": packages, "binary_modified": False,
        "skipped_components": list(SKIPPED_COMPONENTS), "notes": notes,
        "files": len(staged), "bytes": total,
        "launch": SHORTCUT.splitlines()[1].removeprefix("CMD="),
    }, indent=2) + "\n")
    for note in notes:
        if not note.startswith("ya en LinuxRT"):
            print("aviso:", note)
    for soname in check_closure(staged):
        print("aviso: DT_NEEDED sin proveedor:", soname)
    print(f"LibreOffice 7.3 staged en {ESP / GUEST}: {len(staged)} archivos, {total / 1e6:.1f} MB "
          f"({copied} copiados, {skipped} sin cambios).")


def deploy(usb: Path) -> None:
    if not (usb / "EFI/BOOT").is_dir():
        raise SystemExit(f"{usb}/EFI/BOOT no existe: ¿esta montada la USB?")
    if not STAGED_LIST.is_file() or not (ESP / GUEST / PROGRAM / "soffice.bin").is_file():
        raise SystemExit("LibreOffice no esta staged: ejecuta make stage-libreoffice.")
    copied = skipped = 0
    for rel in json.loads(STAGED_LIST.read_text()):
        src, dst = ESP / GUEST / rel, usb / GUEST / rel
        if up_to_date(src, dst):
            skipped += 1
            continue
        copy_data(src, dst)
        copied += 1
    copy_data(ESP / "LOFFICE.APP", usb / "LOFFICE.APP")
    for folder in ("usr/lib/libreoffice", "usr/share/libreoffice", "etc/libreoffice", "tmp/libreoffice"):
        for junk in (usb / GUEST / folder).rglob("._*"):
            junk.unlink(missing_ok=True)
    (usb / "._LOFFICE.APP").unlink(missing_ok=True)
    print(f"LibreOffice 7.3 desplegado en {usb / GUEST} ({copied} copiados, {skipped} sin cambios).")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--resolve", action="store_true", help="recalcular libreoffice-packages.json")
    parser.add_argument("--usb", type=Path, help="volumen de datos de la USB (p. ej. /Volumes/ZENOX)")
    parser.add_argument("--deploy-only", action="store_true", help="no re-stage; solo sincroniza a --usb")
    args = parser.parse_args()
    if args.resolve:
        resolve()
        return
    if not args.deploy_only:
        stage()
    if args.usb:
        deploy(args.usb)


if __name__ == "__main__":
    main()
