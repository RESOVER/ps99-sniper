"""Auto-update for the Windows app.

The app asks GitHub for the newest release of RESOVER/ps99-sniper. If it's newer than this copy,
it downloads PS99-Sniper-Setup.exe in the background, checks it (size + SHA-256), and - only while
the macro is NOT running - installs it silently and reopens itself. Settings and logs aren't touched
(they live in %APPDATA%\\PS99 Sniper).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

import paths as P

REPO = "RESOVER/ps99-sniper"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET = "PS99-Sniper-Setup.exe"
UA = {"User-Agent": "PS99-Sniper-updater", "Accept": "application/vnd.github+json"}

try:
    from _version import VERSION            # written by the build
except Exception:
    VERSION = "0.0.0"


def enabled() -> bool:
    """Only the installed Windows app updates itself (not when run from source)."""
    return P.IS_WIN and P.FROZEN and VERSION != "0.0.0"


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


def cleanup(keep: str | None = None) -> int:
    """Delete downloaded installers that are no longer needed (each is ~100 MB), so they don't pile up.
    Keeps `keep` and any installer for a version newer than this one. Files still in use are skipped.
    Returns how many files were removed."""
    removed = 0
    if not os.path.isdir(DL_DIR):
        return 0
    for f in os.listdir(DL_DIR):
        path = os.path.join(DL_DIR, f)
        if keep and os.path.abspath(path) == os.path.abspath(keep):
            continue
        m = re.match(r"PS99-Sniper-Setup-(.+?)\.exe$", f)
        if m and _ver(m.group(1)) > _ver(VERSION):
            continue                         # a newer update waiting to be installed
        try:
            os.remove(path)
            removed += 1
        except OSError:
            pass                             # e.g. the installer that is finishing right now
    return removed


def download(info: dict, progress=None) -> str:
    """Download the installer and check it. Returns its path (raises if anything is off)."""
    folder = DL_DIR
    os.makedirs(folder, exist_ok=True)
    for f in os.listdir(folder):             # older downloads / half-finished ones: not needed any more
        if not f.startswith(f"PS99-Sniper-Setup-{info['version']}."):
            try:
                os.remove(os.path.join(folder, f))
            except OSError:
                pass
    path = os.path.join(folder, f"PS99-Sniper-Setup-{info['version']}.exe")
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
    """Start the silent install (it closes this app, updates it and opens it again). Caller must exit."""
    flags = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([path, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
                      "/RELAUNCH=1"], creationflags=flags, close_fds=True)
