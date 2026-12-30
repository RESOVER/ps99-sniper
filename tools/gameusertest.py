"""Windows test (CI): the macro's own Windows user (gameuser.py). It is made, a stand-in Roblox runs as that user, the app
finds, clicks, reads and closes it, first as an administrator and then as a plain user, and the user is deleted again."""
import ctypes
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
STANDIN = r"""
using System; using System.Drawing; using System.IO; using System.Windows.Forms;
class Game : Form { static string home = Environment.GetEnvironmentVariable("LOCALAPPDATA");
  static void Log(string s) { File.AppendAllText(home + @"\Roblox\logs\0.1_" + begun + "Z_Player_AAA_last.log", s + "\n"); }
  static string begun = DateTime.UtcNow.ToString("yyyyMMdd'T'HHmmss");
  [STAThread] static void Main(string[] a) {
    Log("x game_join_loadtime: placeid:1, userid:777, "); Log("x \"UserId\"%3a777%2c\"UserName\"%3a\"MacroAccount\"%2c");
    Log("user " + Environment.UserName + " args " + string.Join(" ", a));
    var f = new Form { Text = "Roblox", BackColor = Color.FromArgb(48, 64, 80), ClientSize = new Size(800, 500) };
    f.MouseDown += delegate { f.BackColor = Color.FromArgb(96, 32, 16); Log("clicked"); };
    f.KeyDown += delegate(object o, KeyEventArgs e) { Log("key " + e.KeyCode); };
    Application.Run(f); } }
"""


def wait(what, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        if what():
            return True
        time.sleep(0.2)
    return False


def play(G):
    """Everything the app does with the game."""
    import winplat as W
    import ps99lib as L
    W.dpi_aware()
    t = time.time()
    G.open_game("roblox://placeId=1")
    assert wait(lambda: G.state()[0] == "open" or G.state()[0].startswith("failed"), 60), G.state()
    assert G.state()[0] == "open", G.state()
    assert wait(W.roblox_open), "the window wasn't found"
    print(f"opened in {time.time() - t:.1f} s; can this process be opened: {ctypes.windll.shell32.IsUserAnAdmin()}")
    time.sleep(1.5)
    hwnd = W.find_roblox()
    assert W._exe(hwnd) == "robloxplayerbeta.exe", W._exe(hwnd)
    assert 0 < time.time() - W.roblox_started() < 90, W.roblox_started()
    pid = ctypes.c_ulong()
    W.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    name, began, size = W._program(pid.value)                       # (the way for other users' programs)
    assert name == "robloxplayerbeta.exe" and abs(began - W._started(hwnd)) < 0.01, (name, began)
    assert 1e6 < size < 5e8 and W.roblox_memory()[0] == size / 2 ** 30, size
    assert W.roblox_account() == ("777", "MacroAccount"), (W.roblox_account(), G.logs())
    assert L.focus_roblox()[0], "couldn't bring it to the front"
    W.maximize_roblox()
    time.sleep(1)
    x, y, w, h = W.roblox_rect()
    assert W._ROBLOX["zoomed"]
    L.click(x + w // 2, y + h // 2)
    log = os.path.join(G.logs(), [f for f in os.listdir(G.logs()) if "Player" in f][-1])
    said = lambda: "\n".join(open(os.path.join(G.logs(), f)).read() for f in os.listdir(G.logs()) if "Player" in f)
    assert wait(lambda: "clicked" in said(), 5), "the click didn't arrive"
    L.press("e")
    assert wait(lambda: "key E" in said(), 5), "the key didn't arrive"
    assert "user PS99Macro args roblox://placeId=1" in said(), said()
    img = L.capture_screen()
    b, g, r = img[int(y - L.ORIGIN[1]) + 40, int(x - L.ORIGIN[0]) + 40][:3]
    assert abs(int(r) - 96) < 12 and abs(int(b) - 16) < 12, (r, g, b)
    W.close_roblox()
    assert wait(lambda: not W.roblox_open(), 10), "it didn't close"
    print("found, clicked, typed, seen, read and closed: OK", os.path.basename(log))


def outcome(finish):
    e = finish()
    import gameuser as G
    assert not e, G.explain(e)


def main():
    import gameuser as G
    if "--plain" in sys.argv:                                 # as a user without administrator rights
        G.SHARED = os.path.join(os.path.dirname(sys.argv[-2]), "shared")
        G._password = lambda: open(sys.argv[-2]).read()
        try:
            play(G)
            text = "PLAIN OK"
        except BaseException:
            import traceback
            text = traceback.format_exc()
        with open(sys.argv[-1], "w") as f:
            f.write(text)
        return
    assert not G.exists() and not G.ready()
    t = time.time()
    outcome(G.set_up())
    assert G.ready(), "not set up"
    print(f"user made in {time.time() - t:.1f} s")
    groups = subprocess.run(["net", "user", G.USER], capture_output=True, text=True).stdout
    print(groups)
    assert "*Users" in groups and "Administrators" not in groups
    old = G._password()
    outcome(G.set_up())                                       # (the password was lost: again)
    assert G._password() != old

    # the real installer, as that user (Roblox itself doesn't run on this machine)
    G.open_game("roblox://placeId=1")
    seen = []
    assert wait(lambda: (seen.append(G.state()[0]) if G.state()[0] not in seen else None)
                or G.state()[0] == "open" or G.state()[0].startswith("failed"), 300), seen
    print("the first time:", seen)
    assert seen[-1] == "open" and "installing" in seen, seen
    exe = os.path.join(G.state()[1], "Roblox")
    print("Roblox is in", exe)

    # a stand-in for the game takes its place
    lab = r"C:\gameusertest"
    os.makedirs(lab, exist_ok=True)
    subprocess.run(["icacls", lab, "/grant", "*S-1-1-0:(OI)(CI)F", "/q"], check=True, stdout=subprocess.DEVNULL)
    with open(lab + r"\game.cs", "w") as f:
        f.write(STANDIN)
    subprocess.run([os.environ["SystemRoot"] + r"\Microsoft.NET\Framework64\v4.0.30319\csc.exe", "/nologo", "/target:winexe",
                    "/out:" + lab + r"\RobloxPlayerBeta.exe", lab + r"\game.cs"], check=True)
    subprocess.run(["taskkill", "/f", "/im", "RobloxPlayerBeta.exe", "/im", "RobloxPlayerInstaller.exe",
                    "/im", "RobloxCrashHandler.exe"], capture_output=True)
    with open(lab + r"\swap.cmd", "w") as f:
        f.write('for /d %%d in ("%LOCALAPPDATA%\\Roblox\\Versions\\*") do if exist "%%d\\RobloxPlayerBeta.exe" '
                f'copy /y {lab}\\RobloxPlayerBeta.exe "%%d\\RobloxPlayerBeta.exe"\r\necho done > {lab}\\swapped.txt\r\n')
    G.run(f"cmd.exe /c {lab}\\swap.cmd")
    assert wait(lambda: os.path.exists(lab + r"\swapped.txt")), "the stand-in wasn't copied"
    play(G)

    # the same without administrator rights, as on a real PC
    import secrets
    import shutil
    pw = "T!a1" + secrets.token_hex(5)            # (14: "net user" asks about longer ones)
    print(f"::add-mask::{pw}")
    subprocess.run(["net", "user", "PS99Plain", pw, "/add"], check=True, stdout=subprocess.DEVNULL)
    shutil.copytree(ROOT, lab + r"\app", ignore=shutil.ignore_patterns(".git", "vendor", "dist", "build"))
    with open(lab + r"\pw.txt", "w") as f:
        f.write(G._password())
    start, made = G._STARTUP(flags=1, show=0), G._PROCESS()
    start.cb = ctypes.sizeof(start)
    line = f'"{sys.executable}" {lab}\\app\\tools\\gameusertest.py --plain {lab}\\pw.txt {lab}\\plain.txt'
    ok = G._dll("advapi32").CreateProcessWithLogonW("PS99Plain", ".", pw, 1, None, ctypes.create_unicode_buffer(line), 0x400,
                                                    None, lab, ctypes.byref(start), ctypes.byref(made))
    assert ok, ctypes.WinError(ctypes.get_last_error())
    assert wait(lambda: os.path.exists(lab + r"\plain.txt") and os.path.getsize(lab + r"\plain.txt"), 120), "no answer"
    text = open(lab + r"\plain.txt").read()
    print(text)
    assert "PLAIN OK" in text
    subprocess.run(["net", "user", "PS99Plain", "/delete"], stdout=subprocess.DEVNULL)

    home = os.path.dirname(os.path.dirname(G.state()[1] or r"C:\Users\PS99Macro\AppData\Local"))
    subprocess.run(["taskkill", "/f", "/im", "RobloxPlayerBeta.exe"], capture_output=True)
    outcome(G.remove())
    assert not G.exists() and not G._password() and not os.path.exists(G.SHARED), "something is left"
    assert not os.path.exists(home), f"{home} is left"
    shutil.rmtree(lab, ignore_errors=True)
    print("deleted with everything it had: OK")


if __name__ == "__main__":
    main()
