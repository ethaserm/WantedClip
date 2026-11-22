// WantedClip.exe: the icon you click. It starts "Start WantedClip.bat" in a window nobody sees (the app opens in your browser), and writes
// what the app says to launcher.log next to it. Click it again while the app runs and the browser just opens again.
// "WantedClip.exe startup" is what Windows runs when you sign in (no browser pop-up).
using System;
using System.Diagnostics;
using System.IO;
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
        try { Process.Start(psi); }
        catch (Exception e)
        {
            MessageBox.Show("Could not start WantedClip: " + e.Message, "WantedClip", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        return 0;
    }
}
