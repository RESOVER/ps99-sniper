"""Loaded at startup of the macro's own Python (via ps99_macfix.pth), installed by setup.command.

On some macOS builds platform.mac_ver() returns an empty version, which crashes pip
(and anything else that reads the macOS version). Ask sw_vers instead when that happens.
"""
import platform as _platform

_orig_mac_ver = _platform.mac_ver


def _mac_ver(release="", versioninfo=("", "", ""), machine=""):
    r = _orig_mac_ver(release, versioninfo, machine)
    if r[0]:
        return r
    v = ""
    try:
        import subprocess
        v = subprocess.run(["/usr/bin/sw_vers", "-productVersion"], capture_output=True,
                           text=True, timeout=5).stdout.strip()
    except Exception:
        pass
    if not v or not all(p.isdigit() for p in v.split(".")):
        v = "15.0"
    return (v, r[1], r[2] or _platform.machine())


_platform.mac_ver = _mac_ver
