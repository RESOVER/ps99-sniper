// PS99 Hidden Desktop: a second Windows desktop of the same user in a window (a Windows "child session"). It has its
// own screen, mouse and keyboard, and keeps drawing while this window is minimized, so Roblox and the macro run in it
// without taking the mouse. Started by the app:  "PS99 Hidden Desktop.exe" <PS99 Sniper.exe> <session file> [--go]
// --go is passed on to the app in there: it opens the game, starts the macro and then asks for this window to be minimized.
// Built by the CI with the C# compiler that comes with Windows. TEST: only for the build's own check.
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Pipes;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[ComImport, Guid("302D8188-0052-4807-806A-362B628F9AC5"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IExtendedSettings {
    void put_Property([MarshalAs(UnmanagedType.BStr)] string name, [In] ref object value);
    [return: MarshalAs(UnmanagedType.Struct)] object get_Property([MarshalAs(UnmanagedType.BStr)] string name);
}

class DesktopView : AxHost {
    public DesktopView(string clsid) : base(clsid) { }
    public object Control_ { get { return GetOcx(); } }
}

class HiddenDesktop : Form {
    const string Title = "PS99 Sniper - hidden desktop", RunOnce = @"Software\Microsoft\Windows\CurrentVersion\RunOnce";
    [DllImport("wtsapi32", SetLastError = true)] static extern bool WTSEnableChildSessions(bool on);
    [DllImport("wtsapi32", SetLastError = true)] static extern bool WTSIsChildSessionsEnabled(out bool on);
    [DllImport("wtsapi32", SetLastError = true)] static extern bool WTSGetChildSessionId(out uint id);
    [DllImport("wtsapi32", SetLastError = true)] static extern bool WTSLogoffSession(IntPtr server, uint id, bool wait);
    [DllImport("user32")] static extern bool SetProcessDPIAware();
    [DllImport("kernel32")] static extern uint SetThreadExecutionState(uint flags);

    readonly string app, sessionFile, minimizeFile, more;
    readonly Label hint = new Label();
    readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer { Interval = 500 };
    DesktopView view;
    object rdp;
    bool wasOpen, closing;
    int retries, waitTicks;

    static object Get(object o, string name) { return o.GetType().InvokeMember(name, BindingFlags.GetProperty, null, o, null); }
    static void Set(object o, string name, object value) {
        try { o.GetType().InvokeMember(name, BindingFlags.SetProperty, null, o, new[] { value }); }
        catch (Exception e) { Say("(" + name + ": " + (e.InnerException ?? e).Message + ")"); }
    }
    static void Say(string s) {
#if TEST
        Console.WriteLine(DateTime.Now.ToString("HH:mm:ss.f ") + s); Console.Out.Flush();
#endif
    }
    static uint Child() { uint id; return WTSGetChildSessionId(out id) ? id : uint.MaxValue; }

    HiddenDesktop(string app, string sessionFile, string more) {
        this.app = app;
        this.sessionFile = sessionFile;
        this.more = more;
        minimizeFile = Path.Combine(Path.GetDirectoryName(Path.GetFullPath(sessionFile)), "minimize");
        try { File.Delete(minimizeFile); } catch (Exception) { }
        Text = Title;
        BackColor = Color.FromArgb(21, 20, 29);
        try { Icon = Icon.ExtractAssociatedIcon(app); } catch (Exception) { }
        Rectangle area = Screen.PrimaryScreen.WorkingArea;
        ClientSize = new Size(area.Width * 8 / 10, area.Width * 8 / 10 * 9 / 16);
        StartPosition = FormStartPosition.CenterScreen;
        hint.Dock = DockStyle.Top;
        hint.Height = 64;
        hint.ForeColor = Color.White;
        hint.Font = new Font("Segoe UI", 11);
        hint.TextAlign = ContentAlignment.MiddleCenter;
        hint.Text = "Opening the hidden desktop… If Windows asks you to sign in, use your Windows password (not your PIN).\n" +
                    "User name: " + Environment.UserDomainName + "\\" + Environment.UserName;
        Type t = null;
        foreach (string v in new[] { "10", "9", "11", "8" }) if ((t = Type.GetTypeFromProgID("MsTscAx.MsTscAx." + v)) != null) break;
        if (t == null) throw new Exception("this Windows has no Remote Desktop control");
        view = new DesktopView(t.GUID.ToString()) { Dock = DockStyle.Fill };
        ((ISupportInitialize)view).BeginInit();
        Controls.Add(view);
        Controls.Add(hint);
        ((ISupportInitialize)view).EndInit();
        timer.Tick += delegate { Tick(); };
        Load += delegate { Open(); };
        FormClosing += OnClosing_;
    }

    void Open() {
        rdp = view.Control_;
        Rectangle s = Screen.PrimaryScreen.Bounds;
        Set(rdp, "Server", "localhost");
        Set(rdp, "DesktopWidth", Math.Min(s.Width, 1920) / 4 * 4);
        Set(rdp, "DesktopHeight", Math.Min(s.Height, 1080) / 2 * 2);
        Set(rdp, "ColorDepth", 32);
        object a = Get(rdp, "AdvancedSettings9");
        Set(a, "EnableCredSspSupport", true);
        Set(a, "AuthenticationLevel", (uint)0);          // (this computer itself: nothing to verify)
        Set(a, "SmartSizing", true);
        Set(a, "RedirectClipboard", false);              // the macro pastes pet names: your own clipboard stays yours
        Set(a, "RedirectDrives", false);
        Set(a, "RedirectPrinters", false);
        Set(a, "RedirectSmartCards", false);
        Set(a, "AudioRedirectionMode", (uint)2);         // no sound from the hidden game
#if TEST
        Set(rdp, "UserName", Environment.UserName);
        Set(rdp, "Domain", Environment.MachineName);
        Set(a, "ClearTextPassword", Environment.GetEnvironmentVariable("HIDDEN_TEST_PW"));
#endif
        object yes = true;
        ((IExtendedSettings)rdp).put_Property("ConnectToChildSession", ref yes);
        using (RegistryKey k = Registry.CurrentUser.CreateSubKey(RunOnce))      // the app opens by itself in there
            k.SetValue("PS99SniperHidden", "\"" + app + "\" --room" + more);
        Connect();
        timer.Start();
        new Thread(AnswerPaste) { IsBackground = true }.Start();
    }

    // Ctrl+V in the app in there should paste what you copied out here. The two clipboards stay separate (the macro uses
    // the inner one all the time), so the app asks for the text when you paste. Nothing is written to disk.
    void AnswerPaste() {
        while (!closing) {
            try {
                using (NamedPipeServerStream pipe = new NamedPipeServerStream("PS99SniperClipboard", PipeDirection.Out, 1)) {
                    pipe.WaitForConnection();
                    string text = "";
                    Invoke((MethodInvoker)delegate { try { text = Clipboard.GetText(); } catch (Exception) { } });
                    byte[] b = Encoding.UTF8.GetBytes(text);
                    pipe.Write(b, 0, b.Length);
                    pipe.WaitForPipeDrain();
                }
            } catch (Exception) { Thread.Sleep(500); }
        }
    }

    void Connect() { rdp.GetType().InvokeMember("Connect", BindingFlags.InvokeMethod, null, rdp, null); Say("connecting"); }

    static void ForgetRunOnce() {
        using (RegistryKey k = Registry.CurrentUser.CreateSubKey(RunOnce)) k.DeleteValue("PS99SniperHidden", false);
    }

    void Tick() {
        int state = Convert.ToInt32(Get(rdp, "Connected"));              // 0 closed, 1 open, 2 opening / signing in
        if (state == 1) {
            if (!wasOpen) {
                uint id = Child();
                if (id == uint.MaxValue) return;
                File.WriteAllText(sessionFile, id.ToString());
                Say("open, session " + id);
                hint.Visible = false;
                wasOpen = true;
            }
            waitTicks = 0;
            if (File.Exists(minimizeFile)) {                             // (the app in there: the macro is running)
                try { File.Delete(minimizeFile); } catch (Exception) { }
                WindowState = FormWindowState.Minimized;
            }
#if TEST
            TestTick();
#endif
            return;
        }
        if (state != 0 || closing || ++waitTicks < 4) return;             // (4 ticks: 2 s)
        waitTicks = 0;
        Say("closed, reason " + Get(rdp, "ExtendedDisconnectReason"));
        if (wasOpen && Child() != uint.MaxValue && retries < 3) {         // the picture broke off, the desktop is still there
            retries++;
            Connect();
            return;
        }
        closing = true;
        if (!wasOpen)
            MessageBox.Show(this, "The hidden desktop didn't open. If Windows asked you to sign in, it needs your Windows " +
                            "password (not your PIN); an account without a password can't use this.", Title);
        Close();
    }

    void OnClosing_(object sender, FormClosingEventArgs e) {
        if (!closing && wasOpen && e.CloseReason == CloseReason.UserClosing &&
            MessageBox.Show(this, "Close the hidden desktop? Roblox and the macro in it stop.\n\nTo keep them running, " +
                            "minimize this window instead.", Title, MessageBoxButtons.OKCancel) != DialogResult.OK) {
            e.Cancel = true;
            return;
        }
        closing = true;
        timer.Stop();
        ForgetRunOnce();
        try { File.Delete(sessionFile); } catch (Exception) { }
        uint id = Child();
        if (id != uint.MaxValue) Say("sign out: " + WTSLogoffSession(IntPtr.Zero, id, false));
        if (e.CloseReason == CloseReason.UserClosing) Reopen(app);
    }

    static void Reopen(string app) {
#if !TEST
        try { Process.Start(app); } catch (Exception) { }
#endif
    }

#if TEST
    int openTicks, slowTicks;
    void TestTick() {
        // (the clock starts with the test's first click in there: a slow build machine needs up to a minute for that)
        if (openTicks == 0 && !File.Exists(Path.Combine(Path.GetDirectoryName(minimizeFile), "hidden_probe.txt")) && ++slowTicks < 240) return;
        openTicks++;
        if (openTicks == 50) { Say("MINIMIZE"); File.WriteAllText(minimizeFile, ""); Cursor.Position = new Point(7, 7); }
        if (openTicks == 110) { Say("cursor outside after 30 s: " + Cursor.Position + ", minimized: " + (WindowState == FormWindowState.Minimized)); WindowState = FormWindowState.Normal; }
        if (openTicks == 130) { closing = true; Close(); }
    }
#endif

    [STAThread]
    static int Main(string[] args) {
        if (args.Length == 1 && args[0] == "--enable") return WTSEnableChildSessions(true) ? 0 : 1;
        if (args.Length < 2) return 2;
        SetProcessDPIAware();
        Application.EnableVisualStyles();
        bool first;
        using (Mutex one = new Mutex(true, @"Local\PS99SniperHiddenDesktop", out first)) {
            if (!first) return 3;
            try {
                bool on;
                if (!WTSIsChildSessionsEnabled(out on) || !on) {          // once per PC: Windows asks for permission
                    Process p = Process.Start(new ProcessStartInfo(Application.ExecutablePath, "--enable") { Verb = "runas" });
                    p.WaitForExit();
                    if (p.ExitCode != 0) throw new Exception("Windows couldn't switch on second desktops");
                }
                // keep drawing while this window is minimized
                using (RegistryKey k = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Terminal Server Client"))
                    k.SetValue("RemoteDesktop_SuppressWhenMinimized", 2);
                SetThreadExecutionState(0x80000001);                      // the PC doesn't go to sleep meanwhile
                Application.Run(new HiddenDesktop(args[0], args[1], args.Length > 2 && args[2] == "--go" ? " --go" : ""));
                return 0;
            } catch (Exception e) {
                Say("ERROR " + e);
                ForgetRunOnce();
                MessageBox.Show("The hidden desktop can't open: " + e.Message, Title);
                Reopen(args[0]);
                return 1;
            }
        }
    }
}
