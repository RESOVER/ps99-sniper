"""Auto-update for the Windows and Mac apps.

The app asks GitHub for the newest release of RESOVER/ps99-sniper. If it's newer than this copy, it downloads the
update in the background, checks it (size + SHA-256), and - only while the macro is NOT running - installs it and
reopens itself. Settings and logs aren't touched (Windows: %APPDATA%\\PS99 Sniper, Mac: ~/Library/Application
Support/PS99 Sniper).

Windows: the update is the installer (PS99-Sniper-Setup.exe), run silently.
Mac: "PS99 Sniper.app" is a small launcher that never changes (so macOS keeps the Accessibility / Screen Recording
permissions); the update is a new engine ("PS99 Sniper Core.app"), unpacked into Application Support/PS99 Sniper/
runtime/<version>/ and named in runtime/current.txt. It is test-started before it's switched to. Then the app exits
with code 75 and the launcher starts the new engine.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

import paths as P

REPO = "RESOVER/ps99-sniper"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
UA = {"User-Agent": "PS99-Sniper-updater", "Accept": "application/vnd.github+json"}

try:
    from _version import VERSION            # written by the build
except Exception:
    VERSION = "0.0.0"


def mac_arch() -> str:
    """'arm64' on Apple Silicon (even if this copy runs under Rosetta), else 'x86_64'."""
    try:
        out = subprocess.run(["/usr/sbin/sysctl", "-n", "hw.optional.arm64"], capture_output=True, text=True,
                             timeout=3).stdout.strip()
        if out == "1":
            return "arm64"
    except Exception:
        pass
    return "x86_64"


if P.IS_MAC:
    ASSET = f"PS99-Sniper-mac-{mac_arch()}-update.zip"
    EXIT_AFTER_APPLY = 75                    # tells the launcher: start the (new) engine again
else:
    ASSET = "PS99-Sniper-Setup.exe"
    EXIT_AFTER_APPLY = 0

RUNTIME_DIR = os.path.join(P.DATA_DIR, "runtime")       # Mac: updated engines live here
CORE_APP = "PS99 Sniper Core.app"
CORE_EXE = os.path.join(CORE_APP, "Contents", "MacOS", "PS99 Sniper Core")


def enabled() -> bool:
    """Only the installed app updates itself (not when run from source). On a Mac: only when started through the
    PS99 Sniper app (its launcher is what switches to the new engine)."""
    if not (P.FROZEN and VERSION != "0.0.0"):
        return False
    if P.IS_WIN:
        return True
    return P.IS_MAC and bool(os.environ.get("PS99_LAUNCHER"))


def _ver(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4]) or (0,)


def _get(url: str, timeout: float = 20):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout)


def check() -> dict | None:
    """The newer release, or None if this copy is up to date."""
    with _get(API) as r:
        rel = json.loads(r.read().decode())
    tag = rel.get("tag_name", "")
    if _ver(tag) <= _ver(VERSION):
        return None
    assets = {a["name"]: a for a in rel.get("assets", [])}
    exe = assets.get(ASSET)
    if not exe:
        return None
    sha = assets.get(ASSET + ".sha256")
    return {"version": tag.lstrip("v"), "url": exe["browser_download_url"], "size": exe["size"],
            "sha_url": sha["browser_download_url"] if sha else None}


DL_DIR = os.path.join(tempfile.gettempdir(), "PS99SniperUpdate")
_EXT = ".zip" if P.IS_MAC else ".exe"
_NAME_RE = re.compile(r"PS99-Sniper-(?:Setup|mac)-(.+?)\.(?:exe|zip)$")


def _dl_name(version: str) -> str:
    return f"PS99-Sniper-{'mac' if P.IS_MAC else 'Setup'}-{version}{_EXT}"


def _running_runtime() -> str | None:
    """Mac: the runtime/<version> folder this copy runs from (None if it's the engine built into the app)."""
    exe = os.path.realpath(sys.executable)
    root = os.path.realpath(RUNTIME_DIR) + os.sep
    if exe.startswith(root):
        return exe[len(root):].split(os.sep)[0]
    return None


def _current_runtime() -> str:
    try:
        with open(os.path.join(RUNTIME_DIR, "current.txt"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def cleanup(keep: str | None = None) -> int:
    """Delete what's no longer needed, so nothing piles up: downloaded updates (each ~100 MB) and, on a Mac, older
    engines. Keeps `keep`, a downloaded update newer than this version, the engine running right now and the one
    named in current.txt. Files still in use are skipped. Returns how many things were removed."""
    removed = 0
    if os.path.isdir(DL_DIR):
        for f in os.listdir(DL_DIR):
            path = os.path.join(DL_DIR, f)
            if keep and os.path.abspath(path) == os.path.abspath(keep):
                continue
            m = _NAME_RE.match(f)
            if m and _ver(m.group(1)) > _ver(VERSION):
                continue                     # a newer update waiting to be installed
            try:
                if os.path.isdir(path):
                    shutil.rmtree(path)
                else:
                    os.remove(path)
                removed += 1
            except OSError:
                pass                         # e.g. the installer that is finishing right now
    if P.IS_MAC and os.path.isdir(RUNTIME_DIR):
        running, current = _running_runtime(), _current_runtime()
        for d in os.listdir(RUNTIME_DIR):
            path = os.path.join(RUNTIME_DIR, d)
            if not os.path.isdir(path) or d in (running, current):
                continue
            try:
                shutil.rmtree(path)
                removed += 1
            except OSError:
                pass
        # an engine older than the one built into the (newer, re-downloaded) app is never used again
        builtin = os.environ.get("PS99_BUILTIN_VERSION", "")
        if current and current != running and builtin and _ver(current) < _ver(builtin):
            try:
                shutil.rmtree(os.path.join(RUNTIME_DIR, current))
                os.remove(os.path.join(RUNTIME_DIR, "current.txt"))
                removed += 1
            except OSError:
                pass
    return removed


def download(info: dict, progress=None) -> str:
    """Download the update and check it. Returns its path (raises if anything is off)."""
    folder = DL_DIR
    os.makedirs(folder, exist_ok=True)
    name = _dl_name(info["version"])
    for f in os.listdir(folder):             # older downloads / half-finished ones: not needed any more
        if not f.startswith(name.rsplit(".", 1)[0] + "."):
            try:
                p = os.path.join(folder, f)
                shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
            except OSError:
                pass
    path = os.path.join(folder, name)
    h = hashlib.sha256()
    done = 0
    with _get(info["url"], timeout=60) as r, open(path + ".part", "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress and info["size"]:
                progress(done / info["size"])
    if info["size"] and done != info["size"]:
        raise RuntimeError(f"download incomplete ({done} of {info['size']} bytes)")
    if info.get("sha_url"):
        with _get(info["sha_url"]) as r:
            want = r.read().decode().split()[0].strip().lower()
        if want != h.hexdigest():
            raise RuntimeError("download is damaged (checksum mismatch)")
    if os.path.exists(path):
        os.remove(path)
    os.replace(path + ".part", path)
    return path


def apply(path: str) -> None:
    """Install the downloaded update. Windows: starts the silent install (it closes this app, updates it and opens
    it again). Mac: unpacks and test-starts the new engine, then switches to it. Afterwards the caller must exit
    with EXIT_AFTER_APPLY."""
    if P.IS_MAC:
        _apply_mac(path)
        return
    flags = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([path, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
                      "/RELAUNCH=1"], creationflags=flags, close_fds=True)


def _apply_mac(path: str) -> None:
    m = _NAME_RE.match(os.path.basename(path))
    version = m.group(1) if m else None
    os.makedirs(RUNTIME_DIR, exist_ok=True)
    tmp = os.path.join(RUNTIME_DIR, ".unpacking")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    try:
        subprocess.run(["/usr/bin/ditto", "-x", "-k", path, tmp], check=True, capture_output=True, timeout=300)
        exe = os.path.join(tmp, CORE_EXE)
        if not os.access(exe, os.X_OK):
            raise RuntimeError("the update doesn't contain the app")
        subprocess.run(["/usr/bin/xattr", "-dr", "com.apple.quarantine", tmp], capture_output=True, timeout=60)
        # test-start it before switching: it must open, load everything and say its version
        out = subprocess.run([exe, "--check"], capture_output=True, text=True, timeout=120,
                             env={k: v for k, v in os.environ.items() if k != "PS99_LAUNCHER"})
        got = (out.stdout or "").strip().splitlines()
        if out.returncode != 0 or not got or not got[-1].startswith("OK "):
            raise RuntimeError(f"the new version didn't start on this Mac ({(out.stderr or out.stdout)[-200:]})")
        version = version or got[-1].split()[1]
        dest = os.path.join(RUNTIME_DIR, version)
        if version == _running_runtime():
            raise RuntimeError("that version is already running")
        shutil.rmtree(dest, ignore_errors=True)
        os.rename(tmp, dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    cur = os.path.join(RUNTIME_DIR, "current.txt")
    with open(cur + ".tmp", "w", encoding="utf-8") as f:
        f.write(version + "\n")
    os.replace(cur + ".tmp", cur)
