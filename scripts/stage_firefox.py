#!/usr/bin/env python3
"""Stage Mozilla Firefox ESR (official Linux x86_64 build) for LinuxRT on Zenox OS.

The unmodified Mozilla tree is placed at /compat/linux/opt/firefox on the data volume,
with long file names (the kernel's guest VFS resolves /compat/linux paths on FAT32 and
loads files on demand). Zenox-specific configuration is added next to it:

* zenox.env                  environment read by the Linux launcher (sandbox off, ...)
* defaults/pref/zenox.js     default prefs: software WebRender, one content process, ...
* distribution/policies.json enterprise policies: no updates, telemetry or first-run pages
* FIREFOX.APP                desktop shortcut on the volume root

Sound: Mozilla's build plays only through PulseAudio (its libasound use is
WebMIDI). apulse (Ubuntu jammy, pinned SHA-256) provides libpulse.so.0 on top
of ALSA, staged at /usr/lib/x86_64-linux-gnu (always on the launcher's
LD_LIBRARY_PATH). ALSA's default PCM is the kernel's /dev/zenox-pcm
(/usr/share/alsa/alsa.conf is served by kernel/src/syscall.rs), which plays on
the selected output: HDA, USB audio or Bluetooth.

Usage:
  python3 scripts/stage_firefox.py                 # verify, extract, stage into build/esp
  python3 scripts/stage_firefox.py --usb /Volumes/ZENOX   # also sync changed files to the USB
  python3 scripts/stage_firefox.py --deploy-only --usb /Volumes/ZENOX
"""
import argparse
import configparser
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import urllib.request
from pathlib import Path

if __package__:
    from . import build_firefox_codecs as codecs
else:
    import build_firefox_codecs as codecs

ROOT = Path(__file__).resolve().parents[1]
VERSION = "153.8.0esr"
LOCALE = "es-MX"
WORK = ROOT / "build/firefox-esr"
TARBALL = WORK / "download" / f"firefox-{VERSION}.tar.xz"
SUMS = WORK / "download" / "SHA512SUMS"
EXTRACT = WORK / "extract"
ESP = ROOT / "build/esp"
GUEST_DIR = Path("COMPAT/LINUX/opt/firefox")
PROFILE_DIR = Path("COMPAT/LINUX/tmp/ffprof")
GUEST_EXE = "/compat/linux/opt/firefox/firefox-bin"
GUEST_PROFILE = "/tmp/ffprof"
APULSE = {
    "package": "apulse",
    "version": "0.1.13-2",
    "url": "https://archive.ubuntu.com/ubuntu/pool/universe/a/apulse/apulse_0.1.13-2_amd64.deb",
    "sha256": "447402d6d6629022981a98f3f0719ecf328fee370282257cdc31c303c3b47712",
    "size": 44614,
}
# Paths under COMPAT/LINUX; scripts/package_zenox_store.py ships the same ones.
APULSE_FILES = {
    "usr/lib/x86_64-linux-gnu/apulse/libpulse.so.0": "usr/lib/x86_64-linux-gnu/libpulse.so.0",
    "usr/share/doc/apulse/copyright": "usr/share/doc/apulse/copyright",
}

# Compatibility profile for existing kernels. Test the protected overlay
# separately before changing the Store payload (older kernels lack seccomp).
ZENOX_ENV = """\
# Entorno de Firefox en Zenox OS (lo lee el lanzador Linux, una variable por linea).
MOZ_DISABLE_CONTENT_SANDBOX=1
MOZ_DISABLE_GMP_SANDBOX=1
MOZ_DISABLE_RDD_SANDBOX=1
MOZ_DISABLE_SOCKET_PROCESS_SANDBOX=1
MOZ_DISABLE_UTILITY_SANDBOX=1
MOZ_DISABLE_GPU_SANDBOX=1
MOZ_CRASHREPORTER_DISABLE=1
MOZ_DISABLE_AUTO_SAFE_MODE=1
MOZ_ENABLE_WAYLAND=0
MOZ_X11_EGL=0
MOZ_ACCELERATED=0
GDK_BACKEND=x11
GTK_USE_PORTAL=0
NO_AT_BRIDGE=1
LD_LIBRARY_PATH=/opt/firefox:/lib64:/lib/x86_64-linux-gnu:/usr/lib64:/usr/lib/x86_64-linux-gnu:/lib:/usr/lib
"""

# Default prefs: few processes, eager content-process prelaunch at startup,
# software WebRender (SWGL ships inside libxul), and no first-navigation stalls.
ZENOX_PREFS = """\
// Zenox OS defaults for Firefox ESR on LinuxRT.
pref("security.sandbox.content.level", 0);
pref("security.sandbox.socket.process.level", 0);
pref("fission.autostart", false);
// Launch each helper with fork+exec so Zenox can resume the parent at exec.
pref("dom.ipc.forkserver.enable", false);
pref("dom.ipc.processCount", 1);
pref("dom.ipc.processCount.webIsolated", 1);
pref("dom.ipc.processCount.privilegedabout", 1);
pref("dom.ipc.processCount.privilegedmozilla", 1);
pref("dom.ipc.processCount.extension", 1);
// Pre-warm the single shared Web Content process immediately on browser launch
// instead of blocking the very first URL navigation for cold initialization.
pref("dom.ipc.processPrelaunch.enabled", true);
pref("dom.ipc.processPrelaunch.delayMs", 0);
pref("dom.ipc.keepProcessesAlive.web", 1);
pref("browser.tabs.remote.separatePrivilegedContentProcess", false);
pref("browser.tabs.remote.separatePrivilegedMozillaWebContentProcess", false);
pref("browser.tabs.remote.separateFileUriProcess", false);
pref("browser.tabs.remote.dataUriInDefaultWebProcess", true);
pref("extensions.webextensions.remote", false);
pref("network.process.enabled", false);
pref("network.http.network_access_on_socket_process.enabled", false);
pref("security.utility_pkcs11_module_process.enabled", false);
pref("dom.vr.process.enabled", false);
pref("media.rdd-process.enabled", false);
pref("media.utility-process.enabled", false);
pref("layers.gpu-process.enabled", false);
pref("gfx.webrender.software", true);
pref("gfx.webrender.compositor", false);
pref("layers.acceleration.disabled", true);
pref("gfx.x11-egl.force-disabled", true);
pref("gfx.canvas.accelerated", false);
pref("media.hardware-video-decoding.enabled", false);
// With the RDD and utility processes off, the content process loads its own
// decoders (including FFmpeg for AAC and H.264) only when this is true.
// Without it no codec is supported and YouTube says the browser can't play.
pref("media.allow-audio-non-utility", true);
pref("media.ffmpeg.vaapi.enabled", false);
pref("widget.dmabuf.force-enabled", false);
pref("browser.cache.disk.enable", false);
pref("browser.cache.memory.enable", true);
// Avoid first-navigation stalls on IPv6 DNS, DoH/TRR probes, OCSP, SafeBrowsing, and Captive Portal.
pref("network.dns.disableIPv6", true);
pref("network.dns.disablePrefetch", true);
pref("network.dns.disablePrefetchFromHTTPS", true);
pref("network.trr.mode", 5);
pref("network.captive-portal-service.enabled", false);
pref("network.connectivity-service.enabled", false);
pref("network.prefetch-next", false);
pref("network.http.speculative-parallel-limit", 0);
pref("security.OCSP.enabled", 0);
pref("browser.safebrowsing.malware.enabled", false);
pref("browser.safebrowsing.phishing.enabled", false);
pref("browser.safebrowsing.downloads.enabled", false);
pref("browser.safebrowsing.downloads.remote.enabled", false);
pref("browser.safebrowsing.blockedURIs.enabled", false);
pref("browser.sessionstore.resume_from_crash", false);
pref("toolkit.startup.max_resumed_crashes", -1);
pref("browser.shell.checkDefaultBrowser", false);
pref("browser.startup.homepage_override.mstone", "ignore");
pref("browser.startup.page", 0);
pref("browser.startup.homepage", "about:blank");
pref("browser.newtabpage.enabled", false);
pref("browser.aboutwelcome.enabled", false);
pref("browser.ml.enable", false);
pref("extensions.pocket.enabled", false);
pref("datareporting.policy.dataSubmissionEnabled", false);
pref("datareporting.healthreport.uploadEnabled", false);
pref("toolkit.telemetry.enabled", false);
pref("toolkit.telemetry.unified", false);
pref("app.normandy.enabled", false);
pref("intl.locale.requested", "es-MX");
// Sound: cubeb in the content process itself, through apulse's libpulse.so.0
// (ALSA, /dev/zenox-pcm). The audioipc server in the parent is not needed.
pref("media.cubeb.sandbox", false);
"""

POLICIES = {
    "policies": {
        "DisableAppUpdate": True,
        "DisableTelemetry": True,
        "DisableFirefoxStudies": True,
        "DisableSafeMode": True,
        "DontCheckDefaultBrowser": True,
        "DNSOverHTTPS": {"Enabled": False, "Locked": True},
        "NoDefaultBookmarks": True,
        "OverrideFirstRunPage": "",
        "OverridePostUpdatePage": "",
        # /Downloads is the Downloads folder of the Zenox volume. A pref in
        # defaults/pref loses to firefox.js (folderList 1, loaded later), and
        # Firefox saved to its localised fallback /compat/linux/descargas.
        # DefaultDownloadDirectory sets only browser.download.dir; folderList 2
        # (custom folder) is a default the user may still change.
        "DefaultDownloadDirectory": "/Downloads",
        "Preferences": {
            "browser.download.folderList": {"Value": 2, "Status": "default"},
        },
    }
}

SHORTCUT = f"""\
NAME=Firefox ESR
CMD=linux runloop startx {GUEST_EXE} -profile {GUEST_PROFILE} --new-instance
"""


def sha512(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha512").hexdigest()


def verify_tarball() -> None:
    if not TARBALL.is_file() or not SUMS.is_file():
        raise SystemExit(f"Falta {TARBALL} o {SUMS}: descarga Firefox {VERSION} primero.")
    wanted = f" linux-x86_64/{LOCALE}/firefox-{VERSION}.tar.xz"
    expected = next((line.split()[0] for line in SUMS.read_text().splitlines()
                     if line.endswith(wanted)), None)
    if expected is None or expected != sha512(TARBALL):
        raise SystemExit("El SHA-512 del tarball no coincide con SHA512SUMS de Mozilla.")


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch_apulse() -> Path:
    """The pinned apulse .deb, downloaded once into build/firefox-esr/download."""
    archive = WORK / "download" / APULSE["url"].rsplit("/", 1)[1]
    if not archive.is_file():
        archive.parent.mkdir(parents=True, exist_ok=True)
        socket.setdefaulttimeout(20)
        temporary = archive.with_suffix(".download")
        urllib.request.urlretrieve(APULSE["url"], temporary)
        if sha256(temporary) != APULSE["sha256"]:
            temporary.unlink()
            raise SystemExit("SHA-256 de apulse no coincide.")
        temporary.replace(archive)
    if sha256(archive) != APULSE["sha256"]:
        raise SystemExit(f"SHA-256 de {archive} no coincide.")
    return archive


def stage_apulse() -> None:
    tree = WORK / "apulse"
    stamp = tree / ".zenox-sha256"
    if not stamp.is_file() or stamp.read_text() != APULSE["sha256"]:
        archive = fetch_apulse()
        shutil.rmtree(tree, ignore_errors=True)
        tree.mkdir(parents=True)
        subprocess.run(["ar", "-x", str(archive)], cwd=tree, check=True)
        payload = next(tree.glob("data.tar.*"))
        subprocess.run(["tar", "-xf", payload.name], cwd=tree, check=True)
        stamp.write_text(APULSE["sha256"])
    for src, dst in APULSE_FILES.items():
        target = ESP / "COMPAT/LINUX" / dst
        if not target.is_file() or target.read_bytes() != (tree / src).read_bytes():
            copy_data(tree / src, target)


def extract() -> Path:
    tree = EXTRACT / "firefox"
    if not (tree / "libxul.so").is_file():
        shutil.rmtree(EXTRACT, ignore_errors=True)
        EXTRACT.mkdir(parents=True)
        subprocess.run(["tar", "-xJf", str(TARBALL), "-C", str(EXTRACT)], check=True)
    return tree


def copy_data(src: Path, dst: Path) -> None:
    """Copy bytes and mtime only: no xattrs, so no AppleDouble ._ files on FAT32."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    stat = src.stat()
    os.utime(dst, (stat.st_atime, stat.st_mtime))


def sync_tree(src: Path, dst: Path) -> tuple[int, int]:
    copied = skipped = 0
    for path in sorted(src.rglob("*")):
        if not path.is_file() or path.name.startswith("._"):
            continue
        target = dst / path.relative_to(src)
        # FAT32 stores modification times with 2-second granularity.
        if target.is_file() and target.stat().st_size == path.stat().st_size \
                and target.stat().st_mtime + 2 >= path.stat().st_mtime:
            skipped += 1
            continue
        copy_data(path, target)
        copied += 1
    return copied, skipped


def write_if_changed(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file() or path.read_text() != text:
        path.write_text(text)


def build_compatibility_ini(tree: Path) -> str:
    cfg = configparser.ConfigParser()
    cfg.read(tree / "platform.ini")
    milestone = cfg.get("Build", "Milestone", fallback=VERSION.removesuffix("esr"))
    build_id = cfg.get("Build", "BuildID", fallback="0")
    return (
        "[Compatibility]\n"
        f"LastVersion={milestone}_{build_id}/{build_id}\n"
        "LastOSABI=Linux_x86_64-gcc3\n"
        "LastPlatformDir=/compat/linux/opt/firefox\n"
        "LastAppDir=/compat/linux/opt/firefox/browser\n"
    )


# "Extraer aqui" in Zenox reads RPX1 entries into the current directory.
# It flattens paths, so keep each name unique and avoid Firefox's README.
OFFLINE_PATCH = Path("PACKAGES/FFLIVE.RPX")
PATCH_FILES = {
    "ffmpeg/COPYING.LGPLv2.1": "FFMPEG-LGPL.txt",
    "ffmpeg/README.txt": "FFMPEG.txt",
    "ffmpeg/" + codecs.ARCHIVE: codecs.ARCHIVE,
    "ffmpeg/build_firefox_codecs.py": "build_firefox_codecs.py",
    **{lib: lib for lib in reversed(codecs.LIBS)},
    "zenox.env": "zenox.env",  # enable the loader path after both libraries
}


def stage_offline_patch(staged: Path, target: Path) -> None:
    """Bring an existing Store installation up to date without changing its profile."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".tmp")
    try:
        with temp.open("wb") as output:
            output.write(struct.pack("<4sI", b"RPX1", len(PATCH_FILES)))
            for src, leaf in PATCH_FILES.items():
                name = leaf.encode("ascii")
                path = staged / src
                output.write(struct.pack("<HI", len(name), path.stat().st_size))
                output.write(name)
                with path.open("rb") as payload:
                    shutil.copyfileobj(payload, output)
        if not target.is_file() or sha256(temp) != sha256(target):
            temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def isolation_overlay(target: Path, profile: str, logging: bool = False) -> None:
    """Write only config files into a separate test tree, never the Store RPX."""
    if profile not in ("content", "fission"):
        raise ValueError(profile)
    env_lines = [
        line
        for line in ZENOX_ENV.splitlines()
        if not (line.startswith("MOZ_DISABLE_") and line.endswith("_SANDBOX=1"))
    ]
    if logging:
        env_lines.append("MOZ_SANDBOX_LOGGING=1")
    env = "\n".join(env_lines) + "\n"

    replacements = {
        'pref("security.sandbox.content.level", 0);': 'pref("security.sandbox.content.level", 6);',
        'pref("security.sandbox.socket.process.level", 0);': 'pref("security.sandbox.socket.process.level", 2);',
        'pref("extensions.webextensions.remote", false);': 'pref("extensions.webextensions.remote", true);',
        'pref("network.process.enabled", false);': 'pref("network.process.enabled", true);',
        'pref("network.http.network_access_on_socket_process.enabled", false);': 'pref("network.http.network_access_on_socket_process.enabled", true);',
        'pref("media.rdd-process.enabled", false);': 'pref("media.rdd-process.enabled", true);',
        'pref("media.utility-process.enabled", false);': 'pref("media.utility-process.enabled", true);',
        'pref("media.cubeb.sandbox", false);': 'pref("media.cubeb.sandbox", true);',
    }
    if profile == "fission":
        replacements.update({
            'pref("fission.autostart", false);': 'pref("fission.autostart", true);',
            'pref("dom.ipc.processCount", 1);': 'pref("dom.ipc.processCount", 8);',
            'pref("dom.ipc.processCount.webIsolated", 1);': 'pref("dom.ipc.processCount.webIsolated", 4);',
            'pref("browser.tabs.remote.separatePrivilegedContentProcess", false);': 'pref("browser.tabs.remote.separatePrivilegedContentProcess", true);',
            'pref("browser.tabs.remote.separatePrivilegedMozillaWebContentProcess", false);': 'pref("browser.tabs.remote.separatePrivilegedMozillaWebContentProcess", true);',
            'pref("browser.tabs.remote.separateFileUriProcess", false);': 'pref("browser.tabs.remote.separateFileUriProcess", true);',
            'pref("browser.tabs.remote.dataUriInDefaultWebProcess", true);': 'pref("browser.tabs.remote.dataUriInDefaultWebProcess", false);',
        })
    prefs = ZENOX_PREFS
    for old, new in replacements.items():
        assert old in prefs, f"Falta pref base esperada: {old}"
        prefs = prefs.replace(old, new, 1)
    prefs += 'pref("security.sandbox.content.force-namespace", true);\n'
    prefs += 'pref("security.sandbox.content.read_path_whitelist", "/compat/linux/opt/firefox/,/opt/firefox/");\n'
    if profile == "fission":
        prefs += 'pref("fission.webContentIsolationStrategy", 1);\n'

    target.mkdir(parents=True, exist_ok=False)
    (target / "defaults/pref").mkdir(parents=True)
    write_if_changed(target / "zenox.env", env)
    write_if_changed(target / "defaults/pref/zenox.js", prefs)


def stage(tree: Path) -> None:
    libraries = codecs.build(WORK)
    staged = ESP / GUEST_DIR
    copied, skipped = sync_tree(tree, staged)
    for rel in codecs.FILES:
        target = staged / rel
        if not target.is_file() or sha256(target) != sha256(libraries / rel):
            copy_data(libraries / rel, target)
    write_if_changed(staged / "zenox.env", ZENOX_ENV)
    write_if_changed(staged / "defaults/pref/zenox.js", ZENOX_PREFS)
    write_if_changed(staged / "distribution/policies.json", json.dumps(POLICIES, indent=2) + "\n")
    (ESP / PROFILE_DIR / "startupCache").mkdir(parents=True, exist_ok=True)
    write_if_changed(ESP / PROFILE_DIR / "README.TXT", "Perfil de Firefox ESR para Zenox OS.\n")
    write_if_changed(ESP / PROFILE_DIR / "compatibility.ini", build_compatibility_ini(tree))
    write_if_changed(ESP / "FIREFOX.APP", SHORTCUT)
    stage_apulse()
    stage_offline_patch(staged, ESP / OFFLINE_PATCH)
    print(f"Firefox {VERSION} staged en {staged} ({copied} copiados, {skipped} sin cambios).")


def deploy(usb: Path) -> None:
    if not (usb / "EFI/BOOT").is_dir():
        raise SystemExit(f"{usb}/EFI/BOOT no existe: ¿esta montada la USB?")
    staged = ESP / GUEST_DIR
    if not (staged / "libxul.so").is_file():
        raise SystemExit("Firefox no esta staged: ejecuta make stage-firefox.")
    copied, skipped = sync_tree(staged, usb / GUEST_DIR)
    patch = ESP / OFFLINE_PATCH
    dest = usb / OFFLINE_PATCH
    if patch.is_file() and (not dest.is_file() or sha256(dest) != sha256(patch)):
        copy_data(patch, dest)
        if sha256(dest) != sha256(patch):
            raise SystemExit(f"Error al verificar {dest}")
    (usb / PROFILE_DIR / "startupCache").mkdir(parents=True, exist_ok=True)
    sync_tree(ESP / PROFILE_DIR, usb / PROFILE_DIR)
    copy_data(ESP / "FIREFOX.APP", usb / "FIREFOX.APP")
    for rel in APULSE_FILES.values():
        copy_data(ESP / "COMPAT/LINUX" / rel, usb / "COMPAT/LINUX" / rel)
        (usb / "COMPAT/LINUX" / rel).with_name("._" + Path(rel).name).unlink(missing_ok=True)
    # macOS writes AppleDouble "._name" companions on FAT32. Firefox would read
    # defaults/pref/._zenox.js as a pref file, so remove every one we left behind.
    for folder in (usb / GUEST_DIR, usb / PROFILE_DIR):
        for junk in folder.rglob("._*"):
            junk.unlink(missing_ok=True)
    (usb / "._FIREFOX.APP").unlink(missing_ok=True)
    print(f"Deployed Firefox {VERSION} to {usb / GUEST_DIR} ({copied} copiados, {skipped} sin cambios).")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--usb", type=Path, help="volumen de datos de la USB (p. ej. /Volumes/ZENOX)")
    parser.add_argument("--deploy-only", action="store_true", help="no re-stage; solo sincroniza a --usb")
    parser.add_argument("--isolation", choices=("content","fission"))
    parser.add_argument("--overlay-dir", type=Path)
    parser.add_argument("--sandbox-log", action="store_true")
    args = parser.parse_args()
    if args.isolation or args.overlay_dir or args.sandbox_log:
        if not (args.isolation and args.overlay_dir) or args.usb or args.deploy_only:
            parser.error("Usa --isolation y --overlay-dir juntos, sin opciones de despliegue")
        isolation_overlay(args.overlay_dir, args.isolation, args.sandbox_log)
        return
    if not args.deploy_only:
        verify_tarball()
        stage(extract())
    if args.usb:
        deploy(args.usb)


if __name__ == "__main__":
    main()
