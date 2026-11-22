// WantedClip.exe: the icon you click. It starts "Start WantedClip.bat" in a window nobody sees (the app opens in your browser), and writes
// what the app says to launcher.log next to it. Click it again while the app runs and the browser just opens again.
// "WantedClip.exe startup" is what Windows runs when you sign in (no browser pop-up).
// When you click it, it waits for the app to answer, and if the app does not (or stops at once) it says so, with the last lines of launcher.log,
// instead of doing nothing.
using System;
using System.Diagnostics;
using System.IO;
using System.Net.Sockets;
using System.Windows.Forms;

static class WantedClipLauncher
{
    [STAThread]
    static int Main(string[] args)
    {
        string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        string bat = Path.Combine(dir, "Start WantedClip.bat");
        if (!File.Exists(bat))
        {
            MessageBox.Show("WantedClip's files are missing (" + bat + ").\nRun the WantedClip installer again.", "WantedClip", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        string log = Path.Combine(dir, "launcher.log");
        try { if (File.Exists(log) && new FileInfo(log).Length > 1000000) File.Delete(log); } catch (IOException) { }
        string startup = (args.Length > 0 && string.Equals(args[0], "startup", StringComparison.OrdinalIgnoreCase)) ? " startup" : "";
        var psi = new ProcessStartInfo(Environment.GetEnvironmentVariable("ComSpec") ?? "cmd.exe")
        {
            Arguments = "/c \"\"" + bat + "\"" + startup + " >> \"" + log + "\" 2>&1 <nul\"",
            WorkingDirectory = dir,
            UseShellExecute = false,
            CreateNoWindow = true,
        };
        Process proc;
        try { proc = Process.Start(psi); }
        catch (Exception e)
        {
            MessageBox.Show("Could not start WantedClip: " + e.Message, "WantedClip", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        return startup.Length > 0 ? 0 : WaitForApp(proc, log);
    }

    // The app opens its own page in your browser once it answers. If it has not after a minute and a half (or the start script ended), say so.
    static int WaitForApp(Process proc, string log)
    {
        DateTime until = DateTime.UtcNow.AddSeconds(90);
        while (DateTime.UtcNow < until)
        {
            for (int port = 8795; port < 8805; port++)
                if (Listening(port)) return 0;
            if (proc != null && proc.HasExited) break;
            System.Threading.Thread.Sleep(1000);
        }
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
        return 1;
    }

    static bool Listening(int port)
    {
        try
        {
            using (TcpClient c = new TcpClient())
            {
                IAsyncResult r = c.BeginConnect("127.0.0.1", port, null, null);
                return r.AsyncWaitHandle.WaitOne(300) && c.Connected;
            }
        }
        catch (Exception) { return false; }
    }
}
