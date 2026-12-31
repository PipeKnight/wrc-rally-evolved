using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

// What a failed setup says at its very end. Launchers show only the last lines, and PowerShell prints its own details after the reason.
// The same lines go into a .log, so that a report does not carry the log of an older game.
public static class SetupError
{
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct StartupInfo
    {
        public int Size; public string Reserved, Desktop, Title;
        public int X, Y, Width, Height, Columns, Rows, Fill, Flags;
        public short Show, Reserved2; public IntPtr Reserved3, Input, Output, Error;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct Started { public IntPtr Process, Thread; public int ProcessId, ThreadId; }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool CreateProcess(string file, StringBuilder command, IntPtr process, IntPtr thread, bool inherit, uint flags,
                                             IntPtr environment, string folder, ref StartupInfo startup, out Started started);
    [DllImport("kernel32.dll")]
    private static extern bool TerminateProcess(IntPtr process, uint code);
    [DllImport("kernel32.dll")]
    private static extern bool CloseHandle(IntPtr handle);

    // Asks Windows for a program without letting it run a single instruction. 0: Windows would start it.
    public static int StartCode(string file)
    {
        var startup = new StartupInfo();
        startup.Size = Marshal.SizeOf(typeof(StartupInfo));
        Started started;
        if (!CreateProcess(file, new StringBuilder("\"" + file + "\""), IntPtr.Zero, IntPtr.Zero, false, 0x08000004,  // no window, suspended
                           IntPtr.Zero, null, ref startup, out started)) return Marshal.GetLastWin32Error();
        TerminateProcess(started.Process, 1);
        CloseHandle(started.Thread);
        CloseHandle(started.Process);
        return 0;
    }

    // The words for a program that was stopped, or null when the code says something else.
    public static string Stopped(int code, string name)
    {
        switch (code)
        {
            case 5:  // access denied: usually a security program, but not always
                return "Windows refused to start " + name + " (error 5, access denied). A security program, such as a virus scanner, may have stopped it.";
            case 225: case 226:  // a virus or unwanted software, blocked or deleted
                return "A virus scanner on this computer stopped " + name + " (Windows error " + code + ").";
            case 577: case 1260: case 4551:  // code integrity, group policy, application control
                return "A security feature of Windows, such as Smart App Control, stopped " + name + " (Windows error " + code + ").";
            default: return null;
        }
    }

    private static string[] Fresh(string file, DateTime since)
    {
        try { return File.Exists(file) && File.GetLastWriteTimeUtc(file) >= since.AddSeconds(-1) ? File.ReadAllLines(file) : new string[0]; }
        catch (IOException) { return new string[0]; }
        catch (UnauthorizedAccessException) { return new string[0]; }
    }

    private static string Below(string folder, string file)
    {
        return file.StartsWith(folder, StringComparison.OrdinalIgnoreCase) ? file.Substring(folder.Length).TrimStart('\\') : Path.GetFileName(file);
    }

    // The lines to end with, the reason first. The setup began at SINCE and ended with EXIT.
    public static List<string> Lines(string setup, string logs, DateTime since, int exit)
    {
        var lines = new List<string>();
        string[] launch = Fresh(Path.Combine(logs, "last-launch-error.txt"), since), build = Fresh(Path.Combine(logs, "last-build-error.txt"), since);
        lines.Add("The setup stopped: " + (launch.Length > 2 && launch[2].Trim() != "" ? launch[2].Trim()
            : "it ended with code " + exit + " before it could write down a reason."));
        if (build.Length > 1 && build[1].Trim() != "") lines.Add("The first error of the build: " + build[1].Trim());
        try
        {
            var programs = new List<string>();
            foreach (string tool in new[] { @"llvm-mingw\bin\clang++.exe", @"cmake\bin\cmake.exe", @"ninja\ninja.exe", @"python\python.exe",
                                            @"mingit\cmd\git.exe", @"mingit\usr\bin\bash.exe", @"busybox\busybox.exe" })
                programs.Add(Path.Combine(setup, "portable", tool));
            bool runner = false;
            foreach (string backend in Directory.Exists(setup) ? Directory.GetDirectories(setup, "backend-*") : new string[0])
                if (Directory.Exists(Path.Combine(backend, "build")))
                    foreach (string slot in Directory.GetDirectories(Path.Combine(backend, "build"), "native-*"))
                    {
                        string file = Path.Combine(slot, "ps2run.exe");
                        runner |= File.Exists(file);
                        programs.Add(file);
                    }
            foreach (string file in programs)
            {
                string said = File.Exists(file) ? Stopped(StartCode(file), Below(setup, file)) : null;
                if (said != null) lines.Add(said);
            }
            if (!runner && build.Length > 0 && build[0].Trim() == "Build exit code 0")
                lines.Add("The build finished, but its ps2run.exe is gone. A virus scanner may have removed it.");
            long free = new DriveInfo(Path.GetPathRoot(setup)).AvailableFreeSpace >> 20;
            if (free < 1536) lines.Add("Only " + free + " MB are free on drive " + Path.GetPathRoot(setup) + " The setup needs about 3 GB.");
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
        catch (ArgumentException) { }  // a network folder has no drive letter
        return lines;
    }

    // One file, always the newest failure. More details of the build follow the lines.
    public static bool Write(string logs, string title, List<string> lines)
    {
        try
        {
            Directory.CreateDirectory(logs);
            var text = new List<string> { title, DateTime.UtcNow.ToString("o") };
            text.AddRange(lines);
            string build = Path.Combine(logs, "last-build-error.txt");
            if (lines.Exists(line => line.StartsWith("The first error of the build")))
            {
                text.Add("");
                text.AddRange(File.ReadAllLines(build));
            }
            File.WriteAllLines(Path.Combine(logs, "setup-error.log"), text.ToArray());
            return true;
        }
        catch (IOException) { return false; }
        catch (UnauthorizedAccessException) { return false; }
    }
}
