"""A Roblox login of its own for the hidden desktop (Windows).

Roblox keeps one login per Windows user, so playing on another account changes it for the macro, too. With this, Roblox in
the hidden desktop runs as a second Windows user, "PS99Macro", that has its own Roblox and its own login. The app itself
keeps running as you.

The user is made once, by a helper with administrator rights (Windows asks). It is a plain user without administrator
rights and isn't shown on the sign-in screen. Its password is random; only Windows' Credential Manager has it."""
import ctypes
import os
import secrets
import shutil
import string
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes as T

import paths as P

USER = "PS99Macro"
COMMENT = "PS99 Sniper: plays Roblox in the hidden desktop"        # (this is how our own user is recognized)
CREDENTIAL = "PS99 Sniper - " + USER
SHARED = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "PS99 Sniper")     # both users can read this
SCRIPT, STATE = "game.ps1", "state.txt"
SIGN_IN_LIST = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon\SpecialAccounts\UserList"
CANCELLED, IN_USE, NOT_OURS = 1223, 32, 2224

# Runs as the second user: installs Roblox the first time (only the real one, signed by Roblox), lets the app read the
# game's logs (they say which account is playing), and opens the game. Tells the app how far it is in state.txt.
GAME_PS1 = r"""param([string]$Url, [string]$Owner)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
function Say($s) { [IO.File]::WriteAllText("$PSScriptRoot\state.txt", "$s`r`n$env:LOCALAPPDATA") }
function Game {
  foreach ($n in 'roblox', 'roblox-player') {
    $k = Get-Item "HKCU:\Software\Classes\$n\shell\open\command" -ErrorAction SilentlyContinue
    if ($k -and "$($k.GetValue(''))" -match '^"?([^"]+?\.exe)' -and (Test-Path -LiteralPath $matches[1])) { return $matches[1] }
  }
  Get-ChildItem "$env:LOCALAPPDATA\Roblox\Versions\*\RobloxPlayerBeta.exe" -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1 -ExpandProperty FullName
}
try {
  $logs = "$env:LOCALAPPDATA\Roblox\logs"
  New-Item -ItemType Directory -Force $logs | Out-Null
  & "$env:SystemRoot\System32\icacls.exe" $logs /grant "*${Owner}:(OI)(CI)RX" /q | Out-Null
  $game = Game
  if (!$game) {
    Say 'installing'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $setup = "$env:TEMP\RobloxPlayerInstaller.exe"
    Invoke-WebRequest 'https://setup.rbxcdn.com/RobloxPlayerInstaller.exe' -OutFile $setup -UseBasicParsing
    $s = Get-AuthenticodeSignature $setup
    if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'O=Roblox Corporation') { throw 'the Roblox installer is not signed by Roblox' }
    $p = Start-Process $setup -PassThru
    if (!$p.WaitForExit(420000)) { throw 'the Roblox installer did not finish' }
    Remove-Item $setup -ErrorAction SilentlyContinue
    $game = Game
    if (!$game) { throw 'Roblox was not installed' }
  }
  Say 'opening'
  Start-Process $game -ArgumentList $Url
  Say 'open'
} catch { Say "failed: $($_.Exception.Message)" }
"""


# ---------------------------------------------------------------------------------- Windows
class _USER1(ctypes.Structure):
    _fields_ = [("name", T.LPWSTR), ("password", T.LPWSTR), ("age", T.DWORD), ("priv", T.DWORD), ("home", T.LPWSTR),
                ("comment", T.LPWSTR), ("flags", T.DWORD), ("script", T.LPWSTR)]


class _CRED(ctypes.Structure):
    _fields_ = [("Flags", T.DWORD), ("Type", T.DWORD), ("TargetName", T.LPWSTR), ("Comment", T.LPWSTR),
                ("LastWritten", T.FILETIME), ("Size", T.DWORD), ("Blob", T.LPVOID), ("Persist", T.DWORD),
                ("AttributeCount", T.DWORD), ("Attributes", T.LPVOID), ("Alias", T.LPWSTR), ("UserName", T.LPWSTR)]


class _STARTUP(ctypes.Structure):
    _fields_ = [("cb", T.DWORD), ("r1", T.LPWSTR), ("desktop", T.LPWSTR), ("title", T.LPWSTR)] \
        + [(n, T.DWORD) for n in ("x", "y", "w", "h", "cw", "ch", "fill", "flags")] \
        + [("show", T.WORD), ("r2", T.WORD), ("r3", T.LPVOID), ("i", T.HANDLE), ("o", T.HANDLE), ("e", T.HANDLE)]


class _PROCESS(ctypes.Structure):
    _fields_ = [("process", T.HANDLE), ("thread", T.HANDLE), ("pid", T.DWORD), ("tid", T.DWORD)]


class _EXECUTE(ctypes.Structure):
    _fields_ = [("cb", T.DWORD), ("mask", T.ULONG), ("hwnd", T.HWND), ("verb", T.LPCWSTR), ("file", T.LPCWSTR),
                ("args", T.LPCWSTR), ("folder", T.LPCWSTR), ("show", ctypes.c_int), ("inst", T.HINSTANCE),
                ("ids", T.LPVOID), ("cls", T.LPCWSTR), ("key", T.HKEY), ("hot", T.DWORD), ("icon", T.HANDLE),
                ("process", T.HANDLE)]


def _dll(name):
    d = ctypes.WinDLL(name, use_last_error=True)
    if name == "advapi32":
        d.CreateProcessWithLogonW.argtypes = (T.LPCWSTR, T.LPCWSTR, T.LPCWSTR, T.DWORD, T.LPCWSTR, T.LPWSTR, T.DWORD,
                                              T.LPVOID, T.LPCWSTR, T.LPVOID, T.LPVOID)
        d.OpenProcessToken.argtypes = (T.HANDLE, T.DWORD, T.LPVOID)
        d.GetTokenInformation.argtypes = (T.HANDLE, ctypes.c_int, T.LPVOID, T.DWORD, T.LPVOID)
        d.ConvertSidToStringSidW.argtypes = (T.LPVOID, T.LPVOID)
        d.CredFree.argtypes = (T.LPVOID,)
    elif name == "kernel32":
        d.GetCurrentProcess.restype = T.HANDLE
        d.CloseHandle.argtypes = d.LocalFree.argtypes = (T.HANDLE,)
        d.WaitForSingleObject.argtypes = (T.HANDLE, T.DWORD)
        d.GetExitCodeProcess.argtypes = (T.HANDLE, T.LPVOID)
    elif name == "netapi32":
        d.NetApiBufferFree.argtypes = (T.LPVOID,)
    return d


def exists() -> bool:
    """Is our second user there? (Somebody else's user with this name doesn't count.)"""
    if not P.IS_WIN:
        return False
    net, info = _dll("netapi32"), ctypes.POINTER(_USER1)()
    if net.NetUserGetInfo(None, USER, 1, ctypes.byref(info)):
        return False
    try:
        return info.contents.comment == COMMENT
    finally:
        net.NetApiBufferFree(info)


def _save_password(password: str) -> None:
    blob = ctypes.create_unicode_buffer(password)
    c = _CRED(Type=1, TargetName=CREDENTIAL, Size=len(password) * 2, Blob=ctypes.cast(blob, T.LPVOID), Persist=2, UserName=USER)
    if not _dll("advapi32").CredWriteW(ctypes.byref(c), 0):
        raise ctypes.WinError(ctypes.get_last_error())


def _password() -> str:
    adv, c = _dll("advapi32"), ctypes.POINTER(_CRED)()
    if not adv.CredReadW(CREDENTIAL, 1, 0, ctypes.byref(c)):
        return ""
    try:
        return ctypes.wstring_at(c.contents.Blob, c.contents.Size // 2)
    finally:
        adv.CredFree(c)


def ready() -> bool:
    """Set up, and it can be used."""
    return exists() and bool(_password())


def _my_sid() -> str:
    adv, k = _dll("advapi32"), _dll("kernel32")
    token, size, text = T.HANDLE(), T.DWORD(), T.LPWSTR()
    if not adv.OpenProcessToken(k.GetCurrentProcess(), 8, ctypes.byref(token)):                  # TOKEN_QUERY
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        adv.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))                           # TokenUser
        buf = ctypes.create_string_buffer(size.value)
        if not adv.GetTokenInformation(token, 1, buf, size, ctypes.byref(size)) \
                or not adv.ConvertSidToStringSidW(ctypes.cast(buf, ctypes.POINTER(T.LPVOID))[0], ctypes.byref(text)):
            raise ctypes.WinError(ctypes.get_last_error())
        return text.value
    finally:
        k.CloseHandle(token)


# ---------------------------------------------------------------------------------- the helper with administrator rights
def helper(args) -> int:
    """PS99 Sniper.exe --game-user add <file with the password> | remove. -> 0, or Windows' error number"""
    if args[:1] == ["add"] and len(args) == 2:
        with open(args[1], encoding="utf-8") as f:
            return _add(f.read())
    return _remove() if args == ["remove"] else 87


def _add(password: str) -> int:
    import winreg
    net = _dll("netapi32")
    if exists():                                             # (its password was lost: a new one)
        new = T.LPWSTR(password)
        e = net.NetUserSetInfo(None, USER, 1003, ctypes.byref(new), None)
    else:
        u = _USER1(name=USER, password=password, priv=1, comment=COMMENT, flags=0x1 | 0x200 | 0x40 | 0x10000)
        e = net.NetUserAdd(None, 1, ctypes.byref(u), None)   # (a normal user; its password stays and never expires)
    if e:
        return e
    # into the group "Users", whatever it's called in this Windows' language
    adv, sid, n = _dll("advapi32"), ctypes.create_string_buffer(68), T.DWORD(68)
    if not adv.CreateWellKnownSid(27, None, sid, ctypes.byref(n)):                               # WinBuiltinUsersSid
        return ctypes.get_last_error()
    group, domain, kind = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256), T.DWORD()
    a, b = T.DWORD(256), T.DWORD(256)
    if not adv.LookupAccountSidW(None, sid, group, ctypes.byref(a), domain, ctypes.byref(b), ctypes.byref(kind)):
        return ctypes.get_last_error()
    member = T.LPWSTR(USER)
    e = net.NetLocalGroupAddMembers(None, group, 3, ctypes.byref(member), 1)
    if e not in (0, 1378):                                   # (1378: is in it already)
        return e
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, SIGN_IN_LIST, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
        winreg.SetValueEx(k, USER, 0, winreg.REG_DWORD, 0)
    return 0


def _remove() -> int:
    """The user, its folder (its Roblox and login) and its line in the registry."""
    import winreg
    if not exists():
        return 0
    adv, env = _dll("advapi32"), _dll("userenv")
    sid, domain, kind, text = ctypes.create_string_buffer(68), ctypes.create_unicode_buffer(256), T.DWORD(), T.LPWSTR()
    a, b = T.DWORD(68), T.DWORD(256)
    if not adv.LookupAccountNameW(None, USER, sid, ctypes.byref(a), domain, ctypes.byref(b), ctypes.byref(kind)) \
            or not adv.ConvertSidToStringSidW(sid, ctypes.byref(text)):
        return ctypes.get_last_error()
    for left in range(10, -1, -1):                           # (Windows lets go of the folder a moment after the last program)
        if env.DeleteProfileW(text, None, None):
            break
        e = ctypes.get_last_error()
        if e == 2:                                           # (it was never used)
            break
        if not left:
            return IN_USE if e in (5, 32, 87) else e
        time.sleep(1)
    e = _dll("netapi32").NetUserDel(None, USER)
    if e:
        return e
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SIGN_IN_LIST, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
            winreg.DeleteValue(k, USER)
    except OSError:
        pass
    return 0


def _ask(args, hwnd=None):
    """Start the helper; Windows asks for permission. -> its process"""
    program = [sys.executable] if P.FROZEN else [sys.executable, os.path.join(P.APP_DIR, "app.py")]
    line = subprocess.list2cmdline(program[1:] + ["--game-user"] + args)
    x = _EXECUTE(mask=0x40 | 0x400, hwnd=hwnd, verb="runas", file=program[0], args=line, show=0)     # (tell me the process)
    x.cb = ctypes.sizeof(x)
    if not _dll("shell32").ShellExecuteExW(ctypes.byref(x)):
        raise ctypes.WinError(ctypes.get_last_error())
    return x.process


def _wait(process) -> int:
    k, code = _dll("kernel32"), T.DWORD()
    k.WaitForSingleObject(process, 0xFFFFFFFF)
    k.GetExitCodeProcess(process, ctypes.byref(code))
    k.CloseHandle(process)
    return code.value


def set_up(hwnd=None):
    """Make the second user. Asks Windows for permission right away; call what this returns (in a thread) to wait for it:
    -> 0, or Windows' error number."""
    kinds = (string.ascii_uppercase, string.ascii_lowercase, string.digits, "-_.!")
    password = "".join(secrets.choice(k) for k in kinds) + "".join(secrets.choice("".join(kinds)) for _ in range(28))
    fd, path = tempfile.mkstemp(dir=P.DATA_DIR)              # (your own folder; gone again a moment later)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(password)
        process = _ask(["add", path], hwnd)
    except BaseException:
        os.remove(path)
        raise

    def finish() -> int:
        try:
            e = _wait(process)
        finally:
            os.remove(path)
        if not e:
            _save_password(password)
        return e
    return finish


def remove(hwnd=None):
    """Delete the second user with everything it has. Works like set_up."""
    process = _ask(["remove"], hwnd)

    def finish() -> int:
        e = _wait(process)
        if not e:
            _dll("advapi32").CredDeleteW(CREDENTIAL, 1, 0)
            shutil.rmtree(SHARED, ignore_errors=True)
        return e
    return finish


def explain(e: int) -> str:
    return {CANCELLED: "Windows didn't get your permission.",
            IN_USE: "It is still in use. Close the hidden desktop, wait a minute and try again.",
            NOT_OURS: f"This PC already has a Windows user called {USER} that isn't from this app.",
            2245: "This PC's password rules didn't accept the user."}.get(e, f"{ctypes.FormatError(e).strip()} ({e})")


# ---------------------------------------------------------------------------------- playing
def run(command: str) -> None:
    """Start a program as the second user, on this desktop, without a console window. (At most 1,024 characters)"""
    password = _password()
    if not password:
        raise OSError("the login for the macro's Windows user is missing: set up the separate Roblox account again in Settings")
    adv, k = _dll("advapi32"), _dll("kernel32")
    start, made = _STARTUP(flags=1, show=0), _PROCESS()
    start.cb = ctypes.sizeof(start)
    if not adv.CreateProcessWithLogonW(USER, ".", password, 1, None, ctypes.create_unicode_buffer(command), 0x400, None,
                                       os.environ.get("SystemRoot", r"C:\Windows"), ctypes.byref(start), ctypes.byref(made)):
        e = ctypes.get_last_error()
        if e == 1058:
            raise OSError("the Windows service \"Secondary Logon\" is switched off")
        if e == 1326:
            raise OSError("Windows didn't accept the macro's user: set up the separate Roblox account again in Settings")
        raise ctypes.WinError(e)
    k.CloseHandle(made.process)
    k.CloseHandle(made.thread)


def open_game(url: str) -> None:
    """Open Roblox as the second user; the first time it is installed there before. state() says how far it is."""
    before = state()[1]
    os.makedirs(SHARED, exist_ok=True)
    script, note = os.path.join(SHARED, SCRIPT), os.path.join(SHARED, STATE)
    if os.path.exists(note):                                 # (it belongs to the other user: that one makes a new one)
        os.remove(note)
    with open(script, "w", encoding="ascii") as f:
        f.write(GAME_PS1)
    shell = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), r"System32\WindowsPowerShell\v1.0\powershell.exe")
    try:
        run(f'"{shell}" -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "{script}" '
            f'-Url "{url}" -Owner {_my_sid()}')
    except OSError:
        if before:                                           # (keep knowing where its logs are)
            with open(note, "w", encoding="utf-8") as f:
                f.write("\n" + before)
        raise


def state() -> tuple:
    """-> ("" | "installing" | "opening" | "open" | "failed: why", the second user's LOCALAPPDATA or "")"""
    try:
        with open(os.path.join(SHARED, STATE), encoding="utf-8") as f:
            lines = f.read().split("\n")
        return lines[0].strip(), lines[1].strip() if len(lines) > 1 else ""
    except (OSError, UnicodeError):
        return "", ""


def logs() -> str:
    """The folder with the second user's Roblox logs, or ""."""
    home = state()[1]
    return os.path.join(home, "Roblox", "logs") if home else ""
