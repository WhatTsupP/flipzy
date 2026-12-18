// Flipzy setup: a single .exe with the app files inside. Installs for the current user (no admin).
// Build with build-installer.ps1 (uses the C# compiler that ships with Windows / .NET Framework 4).
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Management;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace FlipzySetup
{
    static class Theme
    {
        public static readonly Color Bg = Color.FromArgb(17, 17, 19);
        public static readonly Color Card = Color.FromArgb(26, 26, 29);
        public static readonly Color Line = Color.FromArgb(46, 46, 52);
        public static readonly Color Text = Color.FromArgb(242, 242, 243);
        public static readonly Color Muted = Color.FromArgb(142, 142, 147);
        public static readonly Color Ok = Color.FromArgb(91, 214, 143);
        public static readonly Color Err = Color.FromArgb(255, 107, 107);
        public static string Family = "Segoe UI";

        public static void PickFont()
        {
            using (var fc = new InstalledFontCollection())
            {
                foreach (var name in new[] { "Prompt", "Noto Sans Thai", "Leelawadee UI" })
                    if (fc.Families.Any(f => f.Name == name)) { Family = name; return; }
            }
        }

        public static Font F(float size, bool bold = false)
        {
            if (bold)
            {
                string semi = Family + " SemiBold";
                using (var fc = new InstalledFontCollection())
                    if (fc.Families.Any(f => f.Name == semi)) return new Font(semi, size);
                return new Font(Family, size, FontStyle.Bold);
            }
            return new Font(Family, size);
        }

        // Vision Cursor Black, embedded in the exe
        public static Cursor Arrow = Cursors.Default, Hand = Cursors.Hand, Work = Cursors.AppStarting;

        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr LoadCursorFromFile(string path);

        static Cursor LoadCur(string res, Cursor fallback)
        {
            try
            {
                string dir = Path.Combine(Path.GetTempPath(), "FlipzySetupCursors");
                Directory.CreateDirectory(dir);
                string file = Path.Combine(dir, res);
                using (var src = Assembly.GetExecutingAssembly().GetManifestResourceStream(res))
                using (var dst = File.Create(file))
                    src.CopyTo(dst);
                IntPtr h = LoadCursorFromFile(file);   // handles animated .ani too
                return h != IntPtr.Zero ? new Cursor(h) : fallback;
            }
            catch { return fallback; }
        }

        public static void LoadCursors()
        {
            Arrow = LoadCur("pointer.cur", Cursors.Default);
            Hand = LoadCur("link.cur", Cursors.Hand);
            Work = LoadCur("work.ani", Cursors.AppStarting);
        }

        public static GraphicsPath Pill(RectangleF r, float radius)
        {
            var p = new GraphicsPath();
            float d = Math.Min(radius * 2, Math.Min(r.Width, r.Height));
            p.AddArc(r.X, r.Y, d, d, 180, 90);
            p.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            p.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            p.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            p.CloseFigure();
            return p;
        }
    }

    class PillButton : Control
    {
        public bool Accent, Danger;
        bool hover, down;

        public PillButton(string text, bool accent)
        {
            Text = text; Accent = accent;
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint |
                     ControlStyles.SupportsTransparentBackColor | ControlStyles.ResizeRedraw, true);
            Cursor = Theme.Hand;
            BackColor = Theme.Bg;
        }

        protected override void OnMouseEnter(EventArgs e) { hover = true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { hover = false; down = false; Invalidate(); base.OnMouseLeave(e); }
        protected override void OnMouseDown(MouseEventArgs e) { down = true; Invalidate(); base.OnMouseDown(e); }
        protected override void OnMouseUp(MouseEventArgs e) { down = false; Invalidate(); base.OnMouseUp(e); }
        protected override void OnEnabledChanged(EventArgs e) { Invalidate(); base.OnEnabledChanged(e); }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.Clear(Parent != null ? Parent.BackColor : Theme.Bg);
            Color fill, border, fg;
            if (!Enabled) { fill = Color.FromArgb(30, 30, 34); border = Theme.Line; fg = Color.FromArgb(90, 90, 96); }
            else if (Danger)
            {
                fill = down ? Color.FromArgb(96, 36, 41) : hover ? Color.FromArgb(78, 30, 34) : Color.FromArgb(58, 24, 27);
                border = Color.FromArgb(120, 50, 58); fg = Theme.Err;
            }
            else if (Accent)
            {
                fill = down ? Color.FromArgb(214, 214, 218) : hover ? Color.White : Theme.Text;
                border = fill; fg = Theme.Bg;
            }
            else
            {
                fill = down ? Color.FromArgb(56, 56, 63) : hover ? Color.FromArgb(44, 44, 50) : Color.FromArgb(30, 30, 34);
                border = Color.FromArgb(62, 62, 70); fg = Theme.Text;
            }
            var r = new RectangleF(0.5f, 0.5f, Width - 1.5f, Height - 1.5f);
            using (var p = Theme.Pill(r, Height / 2f))
            using (var b = new SolidBrush(fill))
            using (var pen = new Pen(border))
            {
                g.FillPath(b, p);
                g.DrawPath(pen, p);
            }
            TextRenderer.DrawText(g, Text, Font, ClientRectangle, fg,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding);
        }
    }

    class ProgressPill : Control
    {
        float value;
        public float Value { get { return value; } set { this.value = Math.Max(0, Math.Min(1, value)); Invalidate(); } }

        public ProgressPill()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint |
                     ControlStyles.ResizeRedraw, true);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.Clear(Parent.BackColor);
            var r = new RectangleF(0, 0, Width - 1, Height - 1);
            using (var p = Theme.Pill(r, Height / 2f))
            using (var b = new SolidBrush(Color.FromArgb(40, 40, 45)))
                g.FillPath(b, p);
            if (value > 0)
            {
                float w = Math.Max(Height, (Width - 1) * value);
                var fr = new RectangleF(0, 0, w, Height - 1);
                using (var p = Theme.Pill(fr, Height / 2f))
                using (var b = new LinearGradientBrush(fr, Color.FromArgb(200, 200, 206), Color.White, LinearGradientMode.Horizontal))
                    g.FillPath(b, p);
            }
        }
    }

    class Check : Control
    {
        public bool Checked = true;

        public Check(string text)
        {
            Text = text;
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint, true);
            Cursor = Theme.Hand;
        }

        protected override void OnClick(EventArgs e) { Checked = !Checked; Invalidate(); base.OnClick(e); }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.Clear(Parent.BackColor);
            float s = Height * 0.62f, y = (Height - s) / 2f;
            var box = new RectangleF(1, y, s, s);
            if (Checked)
            {
                using (var b = new SolidBrush(Theme.Text)) g.FillEllipse(b, box);
                float d = s * 0.38f;
                using (var b = new SolidBrush(Theme.Bg)) g.FillEllipse(b, box.X + (s - d) / 2, box.Y + (s - d) / 2, d, d);
            }
            else using (var pen = new Pen(Color.FromArgb(80, 80, 88), 1.6f)) g.DrawEllipse(pen, box);
            var tr = new Rectangle((int)(s + 12), 0, Width - (int)(s + 12), Height);
            TextRenderer.DrawText(g, Text, Font, tr, Theme.Text, TextFormatFlags.VerticalCenter | TextFormatFlags.Left);
        }
    }

    class SetupForm : Form
    {
        const string AppName = "Flipzy";
        static readonly string[] Payload = { "app.py", "core.py", "wheel.py", "ui.py", "Flipzy.pyw", "icon.ico",
                                             "flipzy_logo.png", "flipzy_icon.png", "requirements.txt", "uninstall.ps1" };
        readonly string dest = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                            "Programs", AppName);
        Image logo;
        Label title, subtitle, pct, status, note;
        PillButton primary, secondary;
        ProgressPill bar;
        Check optDesktop, optStartup;
        Panel closeBtn;
        string pyw, warning;
        bool installing, finished;
        readonly bool uninstallMode;
        float S = 1f;

        int P(float v) { return (int)Math.Round(v * S); }

        public SetupForm(bool uninstall)
        {
            uninstallMode = uninstall;
            Theme.PickFont();
            Theme.LoadCursors();
            Cursor = Theme.Arrow;
            using (var g = CreateGraphics()) S = g.DpiX / 96f;
            Text = uninstall ? "ถอนการติดตั้ง Flipzy" : "ติดตั้ง Flipzy";
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Theme.Bg;
            ClientSize = new Size(P(560), P(400));
            DoubleBuffered = true;
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
            using (var s = Res("flipzy_logo.png")) logo = Image.FromStream(s);

            title = Lbl("ติดตั้ง Flipzy", Theme.F(20, true), Theme.Text, P(40), P(118));
            subtitle = Lbl("ลากไฟล์ แตะปุ่ม เปลี่ยนนามสกุล — แปลงไฟล์ในเครื่องคุณเอง", Theme.F(10), Theme.Muted, P(40), P(160));
            note = Lbl("ติดตั้งที่: " + dest, Theme.F(9), Theme.Muted, P(40), P(196));
            note.MaximumSize = new Size(P(480), 0);

            optDesktop = new Check("สร้างทางลัดบน Desktop") { Font = Theme.F(10), ForeColor = Theme.Text };
            optDesktop.SetBounds(P(40), P(236), P(400), P(28));
            optStartup = new Check("เปิด Flipzy เองทุกครั้งที่เปิดเครื่อง") { Font = Theme.F(10), ForeColor = Theme.Text };
            optStartup.SetBounds(P(40), P(268), P(400), P(28));
            Controls.Add(optDesktop); Controls.Add(optStartup);

            pct = Lbl("0%", Theme.F(30, true), Theme.Text, P(40), P(214));
            status = Lbl("", Theme.F(10), Theme.Muted, P(40), P(270));
            status.MaximumSize = new Size(P(480), 0);
            bar = new ProgressPill();
            bar.SetBounds(P(40), P(304), P(480), P(10));
            Controls.Add(bar);
            pct.Visible = status.Visible = bar.Visible = false;

            primary = new PillButton("ติดตั้ง", true) { Font = Theme.F(11, true) };
            primary.SetBounds(P(400), P(334), P(120), P(40));
            primary.Click += delegate { OnPrimary(); };
            secondary = new PillButton("ยกเลิก", false) { Font = Theme.F(10) };
            secondary.SetBounds(P(286), P(334), P(104), P(40));
            secondary.Click += delegate { if (!installing) Close(); };
            Controls.Add(primary); Controls.Add(secondary);
            if (uninstall)
            {
                title.Text = "ถอนการติดตั้ง Flipzy";
                subtitle.Text = "ลบโปรแกรม ทางลัด และการตั้งค่าออกจากเครื่อง";
                note.Text = "ไฟล์ที่คุณแปลงไว้แล้วจะไม่ถูกลบ\nโปรแกรมอยู่ที่: " + dest;
                optDesktop.Visible = false;
                optStartup.Text = "เก็บการตั้งค่าไว้ (ถ้าติดตั้งใหม่จะได้ใช้ค่าเดิม)";
                optStartup.Checked = false;
                optStartup.Top = P(250);
                primary.Text = "ถอนการติดตั้ง";
                primary.Danger = true;
                primary.SetBounds(P(374), P(334), P(146), P(40));
                secondary.SetBounds(P(260), P(334), P(104), P(40));
            }

            closeBtn = new Panel { Cursor = Theme.Hand, BackColor = Theme.Bg };
            closeBtn.SetBounds(P(516), P(12), P(32), P(32));
            closeBtn.Paint += (s, e) => TextRenderer.DrawText(e.Graphics, "✕", Theme.F(11), closeBtn.ClientRectangle,
                Theme.Muted, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
            closeBtn.Click += delegate { if (!installing) Close(); };
            Controls.Add(closeBtn);

            MouseDown += DragWindow;
            foreach (Control c in new Control[] { title, subtitle, note, pct, status })
                c.MouseDown += DragWindow;
        }

        Label Lbl(string text, Font f, Color c, int x, int y)
        {
            var l = new Label { Text = text, Font = f, ForeColor = c, BackColor = Color.Transparent, AutoSize = true, Location = new Point(x, y),
                                UseCompatibleTextRendering = false };
            Controls.Add(l);
            return l;
        }

        static Stream Res(string name)
        {
            return Assembly.GetExecutingAssembly().GetManifestResourceStream(name);
        }

        protected override void OnLoad(EventArgs e)
        {
            base.OnLoad(e);
            var wa = Screen.FromPoint(Cursor.Position).WorkingArea;
            Location = new Point(wa.Left + (wa.Width - Width) / 2, wa.Top + (wa.Height - Height) / 2);
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            try
            {
                int v = 2; DwmSetWindowAttribute(Handle, 33, ref v, 4);   // rounded corners (Windows 11)
                v = 1; DwmSetWindowAttribute(Handle, 20, ref v, 4);
            }
            catch { }
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.InterpolationMode = InterpolationMode.HighQualityBicubic;
            // soft glow behind the logo
            using (var path = new GraphicsPath())
            {
                path.AddEllipse(P(-60), P(-120), P(360), P(300));
                using (var b = new PathGradientBrush(path))
                {
                    b.CenterColor = Color.FromArgb(34, 255, 255, 255);
                    b.SurroundColors = new[] { Color.FromArgb(0, 255, 255, 255) };
                    g.FillPath(b, path);
                }
            }
            float lh = P(58), lw = lh * logo.Width / logo.Height;
            g.DrawImage(logo, P(40), P(40), lw, lh);
            using (var pen = new Pen(Theme.Line)) g.DrawRectangle(pen, 0, 0, ClientSize.Width - 1, ClientSize.Height - 1);
        }

        void DragWindow(object sender, MouseEventArgs e)
        {
            if (e.Button != MouseButtons.Left) return;
            ReleaseCapture();
            SendMessage(Handle, 0xA1, (IntPtr)2, IntPtr.Zero);
        }

        void OnPrimary()
        {
            if (finished)
            {
                if (pyw != null && !uninstallMode) StartApp();
                Close();
                return;
            }
            if (installing) return;
            installing = true;
            SetBusy(true);
            bool keepSettings = optStartup.Checked;
            optDesktop.Visible = optStartup.Visible = note.Visible = false;
            pct.Visible = status.Visible = bar.Visible = true;
            title.Text = uninstallMode ? "กำลังถอนการติดตั้ง…" : "กำลังติดตั้ง…";
            if (uninstallMode)
            {
                primary.Enabled = false; secondary.Enabled = false; closeBtn.Visible = false;
                new Thread(() => Uninstall(keepSettings)) { IsBackground = true }.Start();
                return;
            }
            primary.Enabled = false; secondary.Enabled = false;
            closeBtn.Visible = false;
            bool desk = optDesktop.Checked, boot = optStartup.Checked;
            var t = new Thread(() => Install(desk, boot)) { IsBackground = true };
            t.Start();
        }

        void SetBusy(bool busy)
        {
            Cursor = busy ? Theme.Work : Theme.Arrow;
            foreach (Control c in Controls)
                c.Cursor = busy ? Theme.Work : (c is PillButton || c is Check || c == closeBtn) ? Theme.Hand : Theme.Arrow;
        }

        void Report(float p, string text)
        {
            if (IsDisposed) return;
            BeginInvoke((Action)(() =>
            {
                bar.Value = p;
                pct.Text = ((int)Math.Round(p * 100)) + "%";
                if (text != null) status.Text = text;
            }));
        }

        void Install(bool desktop, bool startup)
        {
            try
            {
                Report(0.02f, "กำลังตรวจหา Python…");
                string py = FindPython();
                if (py == null)
                {
                    Fail("ไม่พบ Python 3 ในเครื่อง — Flipzy ต้องใช้ Python\nติดตั้ง Python จาก python.org (ติ๊ก \"Add python.exe to PATH\") แล้วเปิดตัวติดตั้งนี้อีกครั้ง",
                         "https://www.python.org/downloads/windows/");
                    return;
                }
                pyw = Path.Combine(Path.GetDirectoryName(py), "pythonw.exe");
                if (!File.Exists(pyw)) pyw = py;
                if (!OnPath("ffmpeg.exe"))
                    warning = "หมายเหตุ: ไม่พบ ffmpeg — การแปลงรูป/เสียง/วิดีโอบางแบบจะใช้ไม่ได้ (ติดตั้งด้วย winget install Gyan.FFmpeg)";

                Report(0.06f, "กำลังปิด Flipzy ที่เปิดอยู่…");
                StopRunning();
                Thread.Sleep(400);

                // files
                Directory.CreateDirectory(dest);
                using (var zip = new ZipArchive(Res("payload.zip"), ZipArchiveMode.Read))
                {
                    int n = zip.Entries.Count, i = 0;
                    foreach (var entry in zip.Entries)
                    {
                        i++;
                        string target = Path.Combine(dest, entry.FullName);
                        Directory.CreateDirectory(Path.GetDirectoryName(target));
                        entry.ExtractToFile(target, true);
                        Report(0.10f + 0.30f * i / n, "กำลังคัดลอกไฟล์… " + entry.FullName);
                        Thread.Sleep(60);
                    }
                }
                try { Directory.Delete(Path.Combine(dest, "__pycache__"), true); } catch { }
                string uninstaller = Path.Combine(dest, "Uninstall Flipzy.exe");
                if (!string.Equals(Application.ExecutablePath, uninstaller, StringComparison.OrdinalIgnoreCase))
                    File.Copy(Application.ExecutablePath, uninstaller, true);

                // python libraries
                Report(0.42f, "กำลังติดตั้งไลบรารีที่ต้องใช้… (ครั้งแรกอาจใช้เวลาสักครู่)");
                string req = Path.Combine(dest, "requirements.txt");
                int reqCount = File.ReadAllLines(req).Count(l => l.Trim().Length > 0 && !l.Trim().StartsWith("#"));
                int exit = RunPip(py, req, reqCount);
                if (exit != 0)
                {
                    Fail("ติดตั้งไลบรารีไม่สำเร็จ (pip exit " + exit + ")\nเช็กอินเทอร์เน็ต แล้วลองใหม่อีกครั้ง", null);
                    return;
                }

                // shortcuts + Installed apps entry
                Report(0.88f, "กำลังสร้างทางลัด…");
                string icon = Path.Combine(dest, "icon.ico"), app = Path.Combine(dest, "Flipzy.pyw");
                string programs = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
                string desk = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
                string boot = Environment.GetFolderPath(Environment.SpecialFolder.Startup);
                string ps = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), @"WindowsPowerShell\v1.0\powershell.exe");
                string unExe = Path.Combine(dest, "Uninstall Flipzy.exe");
                Link(Path.Combine(programs, AppName + ".lnk"), pyw, "\"" + app + "\"", icon);
                Link(Path.Combine(programs, "ถอนการติดตั้ง " + AppName + ".lnk"), unExe, "/uninstall", icon);
                string deskLnk = Path.Combine(desk, AppName + ".lnk"), bootLnk = Path.Combine(boot, AppName + ".lnk");
                if (desktop) Link(deskLnk, pyw, "\"" + app + "\"", icon); else TryDelete(deskLnk);
                if (startup) Link(bootLnk, pyw, "\"" + app + "\" --tray", icon); else TryDelete(bootLnk);

                Report(0.95f, "กำลังลงทะเบียนในรายการแอปของ Windows…");
                using (var k = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\Flipzy"))
                {
                    k.SetValue("DisplayName", AppName);
                    k.SetValue("DisplayIcon", icon);
                    k.SetValue("DisplayVersion", "1.0");
                    k.SetValue("Publisher", "Personal");
                    k.SetValue("InstallLocation", dest);
                    k.SetValue("UninstallString", "\"" + unExe + "\" /uninstall");
                    k.SetValue("NoModify", 1, RegistryValueKind.DWord);
                    k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                    k.SetValue("EstimatedSize", (int)(DirSize(dest) / 1024), RegistryValueKind.DWord);
                }
                Thread.Sleep(250);
                Report(1f, "ติดตั้งเสร็จแล้ว");
                BeginInvoke((Action)Done);
            }
            catch (Exception ex)
            {
                Fail("ติดตั้งไม่สำเร็จ: " + ex.Message, null);
            }
        }

        void Uninstall(bool keepSettings)
        {
            try
            {
                Report(0.05f, "กำลังปิด Flipzy…");
                StopRunning();
                Thread.Sleep(600);
                Report(0.15f, "กำลังลบทางลัด…");
                string programs = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
                string[] links = {
                    Path.Combine(programs, AppName + ".lnk"),
                    Path.Combine(programs, "ถอนการติดตั้ง " + AppName + ".lnk"),
                    Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), AppName + ".lnk"),
                    Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Startup), AppName + ".lnk") };
                for (int i = 0; i < links.Length; i++)
                {
                    TryDelete(links[i]);
                    Report(0.15f + 0.2f * (i + 1) / links.Length, null);
                    Thread.Sleep(80);
                }
                Report(0.38f, "กำลังลบออกจากรายการแอปของ Windows…");
                try { Registry.CurrentUser.DeleteSubKeyTree(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\Flipzy", false); } catch { }
                Thread.Sleep(150);
                if (!keepSettings)
                {
                    Report(0.45f, "กำลังลบการตั้งค่า…");
                    try { Directory.Delete(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), AppName), true); } catch { }
                }
                Report(0.5f, "กำลังลบไฟล์โปรแกรม…");
                if (Directory.Exists(dest))
                {
                    var files = Directory.GetFiles(dest, "*", SearchOption.AllDirectories);
                    for (int i = 0; i < files.Length; i++)
                    {
                        if (string.Equals(files[i], Application.ExecutablePath, StringComparison.OrdinalIgnoreCase)) continue;
                        for (int t = 0; t < 10; t++)
                        {
                            try { File.SetAttributes(files[i], FileAttributes.Normal); File.Delete(files[i]); break; }
                            catch { Thread.Sleep(200); }
                        }
                        Report(0.5f + 0.48f * (i + 1) / files.Length, "กำลังลบ… " + Path.GetFileName(files[i]));
                        Thread.Sleep(50);
                    }
                    try { Directory.Delete(dest, true); } catch { }
                }
                Thread.Sleep(200);
                Report(1f, "ถอนการติดตั้งเรียบร้อย");
                BeginInvoke((Action)(() =>
                {
                    installing = false; finished = true;
                    SetBusy(false);
                    title.Text = "ถอนการติดตั้งเสร็จแล้ว";
                    pct.ForeColor = Theme.Ok;
                    status.Text = "ลบ Flipzy ออกจากเครื่องแล้ว ไฟล์ที่คุณแปลงไว้ยังอยู่ครบ";
                    primary.Visible = false;
                    secondary.Text = "ปิด"; secondary.Enabled = true; closeBtn.Visible = true;
                    secondary.SetBounds(P(416), P(334), P(104), P(40));
                }));
            }
            catch (Exception ex)
            {
                Fail("ถอนการติดตั้งไม่สำเร็จ: " + ex.Message, null);
            }
        }

        void Done()
        {
            installing = false; finished = true;
            SetBusy(false);
            title.Text = "ติดตั้งเสร็จแล้ว";
            pct.ForeColor = Theme.Ok;
            status.Text = "ลากไฟล์ใน Explorer แล้วแตะ Shift เพื่อเปิดวงล้อ" + (warning != null ? "\n" + warning : "");
            primary.Text = "เปิด Flipzy";
            primary.Enabled = true;
            secondary.Text = "ปิด";
            secondary.Enabled = true;
            closeBtn.Visible = true;
        }

        void Fail(string message, string url)
        {
            BeginInvoke((Action)(() =>
            {
                installing = false;
                SetBusy(false);
                title.Text = uninstallMode ? "ถอนการติดตั้งไม่สำเร็จ" : "ติดตั้งไม่สำเร็จ";
                pct.Visible = false; bar.Visible = false;
                status.ForeColor = Theme.Err;
                status.Location = new Point(P(40), P(214));
                status.Text = message;
                secondary.Text = "ปิด"; secondary.Enabled = true; closeBtn.Visible = true;
                if (url != null)
                {
                    primary.Text = "ไปหน้า Python";
                    primary.Enabled = true;
                    finished = false;
                    primary.Click += delegate { Process.Start(url); };
                }
            }));
        }

        int RunPip(string py, string req, int reqCount)
        {
            var psi = new ProcessStartInfo(py, "-m pip install --disable-pip-version-check --no-input -r \"" + req + "\"")
            {
                UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardOutput = true, RedirectStandardError = true
            };
            psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            float p = 0.42f, top = 0.86f;
            float step = (top - p) / Math.Max(4, reqCount * 2);
            using (var proc = Process.Start(psi))
            {
                proc.ErrorDataReceived += (s, e) => { };
                proc.BeginErrorReadLine();
                string line;
                while ((line = proc.StandardOutput.ReadLine()) != null)
                {
                    line = line.Trim();
                    if (line.Length == 0) continue;
                    p = Math.Min(top, p + step);
                    string msg = line.StartsWith("Requirement already satisfied") ? "ตรวจไลบรารี: " + Pkg(line) :
                                 line.StartsWith("Collecting") ? "กำลังดาวน์โหลด: " + Pkg(line) :
                                 line.StartsWith("Installing collected") ? "กำลังติดตั้งไลบรารี…" : null;
                    Report(p, msg);
                }
                proc.WaitForExit();
                return proc.ExitCode;
            }
        }

        static string Pkg(string line)
        {
            var parts = line.Split(' ');
            string w = parts.Length > 3 && parts[0] == "Requirement" ? parts[3] : (parts.Length > 1 ? parts[1] : line);
            int cut = w.IndexOfAny(new[] { '<', '>', '=', '!', '~', '[' });
            return cut > 0 ? w.Substring(0, cut) : w;
        }

        static string FindPython()
        {
            var candidates = new List<string>();
            foreach (var dir in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';'))
            {
                try
                {
                    string p = Path.Combine(dir.Trim(), "python.exe");
                    if (dir.Trim().Length > 0 && File.Exists(p) && p.IndexOf("WindowsApps", StringComparison.OrdinalIgnoreCase) < 0)
                        candidates.Add(p);
                }
                catch { }
            }
            foreach (var hive in new[] { Registry.CurrentUser, Registry.LocalMachine })
            {
                using (var k = hive.OpenSubKey(@"Software\Python\PythonCore"))
                {
                    if (k == null) continue;
                    foreach (var ver in k.GetSubKeyNames().OrderByDescending(v => v))
                        using (var ip = k.OpenSubKey(ver + @"\InstallPath"))
                        {
                            if (ip == null) continue;
                            string exe = ip.GetValue("ExecutablePath") as string;
                            if (exe == null && ip.GetValue("") is string) exe = Path.Combine((string)ip.GetValue(""), "python.exe");
                            if (exe != null && File.Exists(exe)) candidates.Add(exe);
                        }
                }
            }
            return candidates.FirstOrDefault();
        }

        static bool OnPath(string exe)
        {
            foreach (var dir in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';'))
                try { if (dir.Trim().Length > 0 && File.Exists(Path.Combine(dir.Trim(), exe))) return true; } catch { }
            return false;
        }

        static void StopRunning()
        {
            try
            {
                using (var q = new ManagementObjectSearcher(
                    "SELECT ProcessId, CommandLine FROM Win32_Process WHERE Name='pythonw.exe' OR Name='python.exe'"))
                    foreach (ManagementObject o in q.Get())
                    {
                        string cmd = (o["CommandLine"] as string) ?? "";
                        if (cmd.IndexOf("Flipzy.pyw", StringComparison.OrdinalIgnoreCase) >= 0)
                            try { Process.GetProcessById(Convert.ToInt32(o["ProcessId"])).Kill(); } catch { }
                    }
            }
            catch { }
        }

        static void Link(string path, string target, string args, string icon)
        {
            Type t = Type.GetTypeFromProgID("WScript.Shell");
            object shell = Activator.CreateInstance(t);
            object lnk = t.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { path });
            Type lt = lnk.GetType();
            lt.InvokeMember("TargetPath", BindingFlags.SetProperty, null, lnk, new object[] { target });
            lt.InvokeMember("Arguments", BindingFlags.SetProperty, null, lnk, new object[] { args });
            lt.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, lnk, new object[] { Path.GetDirectoryName(icon) });
            lt.InvokeMember("IconLocation", BindingFlags.SetProperty, null, lnk, new object[] { icon });
            lt.InvokeMember("Save", BindingFlags.InvokeMethod, null, lnk, null);
            Marshal.FinalReleaseComObject(lnk);
            Marshal.FinalReleaseComObject(shell);
        }

        static void TryDelete(string path) { try { if (File.Exists(path)) File.Delete(path); } catch { } }

        static long DirSize(string d)
        {
            try { return new DirectoryInfo(d).GetFiles("*", SearchOption.AllDirectories).Sum(f => f.Length); } catch { return 0; }
        }

        void StartApp()
        {
            try
            {
                Process.Start(new ProcessStartInfo(pyw, "\"" + Path.Combine(dest, "Flipzy.pyw") + "\"") { WorkingDirectory = dest });
            }
            catch { }
        }

        [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int value, int size);
        [DllImport("user32.dll")] static extern bool ReleaseCapture();
        [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, int msg, IntPtr w, IntPtr l);
    }

    static class Program
    {
        [STAThread]
        static void Main(string[] args)
        {
            bool uninstall = args.Any(a => a.Equals("/uninstall", StringComparison.OrdinalIgnoreCase));
            if (uninstall && !args.Any(a => a.Equals("/fromtemp", StringComparison.OrdinalIgnoreCase)))
            {
                // the uninstaller lives inside the folder it deletes: run a temp copy instead
                string tmp = Path.Combine(Path.GetTempPath(), "Flipzy-Uninstall-" + Guid.NewGuid().ToString("N").Substring(0, 8) + ".exe");
                File.Copy(Application.ExecutablePath, tmp, true);
                Process.Start(new ProcessStartInfo(tmp, "/uninstall /fromtemp") { UseShellExecute = false });
                return;
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm(uninstall));
            if (uninstall)   // remove the temp copy once we have exited
                try
                {
                    Process.Start(new ProcessStartInfo("cmd.exe", "/c ping 127.0.0.1 -n 3 > nul & del /f /q \"" + Application.ExecutablePath + "\"")
                    { CreateNoWindow = true, UseShellExecute = false, WindowStyle = ProcessWindowStyle.Hidden });
                }
                catch { }
        }
    }
}
