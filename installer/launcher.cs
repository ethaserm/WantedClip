// WantedClip.exe: the icon you click.
//  - If the app is already running, it opens its page in your browser at once (this program was started by your click, so Windows lets the
//    browser come to the front; a page opened by the app itself, from a hidden window, often opens behind everything else).
//  - If not, it starts "Start WantedClip.bat" in a window nobody sees, shows a small "Starting WantedClip..." window, and opens the page when
//    the app answers. If the app does not answer (or stops at once) it says so, with the last lines of launcher.log, instead of doing nothing.
//  - "WantedClip.exe startup" is what Windows runs when you sign in: no window, no browser.
// What the app says is written to launcher.log next to this file.
// When the environment variable WANTEDCLIP_NO_BROWSER is set (the build's own checks, and an update that restarts the app), it opens nothing.
using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Windows.Forms;

static class WantedClipLauncher
{
    [STAThread]
    static int Main(string[] args)
    {
        string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        string bat = Path.Combine(dir, "Start WantedClip.bat");
        bool startup = args.Length > 0 && string.Equals(args[0], "startup", StringComparison.OrdinalIgnoreCase);
        bool quiet = startup || !string.IsNullOrEmpty(Environment.GetEnvironmentVariable("WANTEDCLIP_NO_BROWSER"));
        string log = Path.Combine(dir, "launcher.log");

        if (!quiet)
        {
            string running = RunningUrl();
            if (running != null) { Open(running); return 0; }
        }
        if (!File.Exists(bat))
        {
            MessageBox.Show("WantedClip's files are missing (" + bat + ").\nRun the WantedClip installer again.", "WantedClip", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        try { if (File.Exists(log) && new FileInfo(log).Length > 1000000) File.Delete(log); } catch (IOException) { }
        var psi = new ProcessStartInfo(Environment.GetEnvironmentVariable("ComSpec") ?? "cmd.exe")
        {
            Arguments = "/c \"\"" + bat + "\"" + (startup ? " startup" : "") + " >> \"" + log + "\" 2>&1 <nul\"",
            WorkingDirectory = dir,
            UseShellExecute = false,
            CreateNoWindow = true,
        };
        if (!quiet) psi.EnvironmentVariables["WANTEDCLIP_NO_BROWSER"] = "1";     // this program opens the page, not the app
        Process proc;
        try { proc = Process.Start(psi); }
        catch (Exception e)
        {
            MessageBox.Show("Could not start WantedClip: " + e.Message, "WantedClip", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        return quiet ? 0 : Starting(proc, log);
    }

    // A small window while the app starts; the page opens when the app answers.
    static int Starting(Process proc, string log)
    {
        Form form = new Form();
        form.Text = "WantedClip";
        form.FormBorderStyle = FormBorderStyle.FixedDialog;
        form.StartPosition = FormStartPosition.CenterScreen;
        form.MaximizeBox = false;
        form.MinimizeBox = false;
        form.TopMost = true;
        form.Width = 400;
        form.Height = 130;
        Label label = new Label();
        label.Text = "Starting WantedClip...\r\nYour browser opens by itself in a few seconds.";
        label.Dock = DockStyle.Fill;
        label.Padding = new Padding(18, 18, 18, 0);
        form.Controls.Add(label);

        DateTime until = DateTime.UtcNow.AddSeconds(90);
        int result = 0;
        System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
        timer.Interval = 500;
        timer.Tick += delegate
        {
            string url = RunningUrl();
            if (url != null) { timer.Stop(); Open(url); form.Close(); return; }
            if ((proc != null && proc.HasExited) || DateTime.UtcNow > until)
            {
                timer.Stop();
                form.Hide();
                Failed(log);
                result = 1;
                form.Close();
            }
        };
        timer.Start();
        Application.Run(form);
        return result;
    }

    static void Failed(string log)
    {
        string tail = "";
        try
        {
            string[] lines = File.ReadAllLines(log);
            int from = Math.Max(0, lines.Length - 12);
            tail = string.Join("\n", lines, from, lines.Length - from);
        }
        catch (Exception) { }
        MessageBox.Show("WantedClip did not open.\n\n" + (tail.Length > 0 ? "What it said last:\n" + tail + "\n\n" : "")
            + "If it is still starting, give it another minute. The whole text is in:\n" + log, "WantedClip", MessageBoxButtons.OK, MessageBoxIcon.Warning);
    }

    static void Open(string url)
    {
        try
        {
            ProcessStartInfo p = new ProcessStartInfo(url);
            p.UseShellExecute = true;
            Process.Start(p);
        }
        catch (Exception)
        {
            MessageBox.Show("WantedClip is running. Open this address in your browser:\n" + url, "WantedClip", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
    }

    // The address of the running app (it answers "wantedclip" on /ping), or null.
    static string RunningUrl()
    {
        for (int port = 8795; port < 8805; port++)
            if (Answers(port)) return "http://127.0.0.1:" + port + "/";
        return null;
    }

    static bool Answers(int port)
    {
        try
        {
            HttpWebRequest req = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + port + "/ping");
            req.Timeout = 700;
            req.Proxy = null;
            using (WebResponse r = req.GetResponse())
            using (StreamReader sr = new StreamReader(r.GetResponseStream()))
                return sr.ReadToEnd().Trim() == "wantedclip";
        }
        catch (Exception) { return false; }
    }
}
