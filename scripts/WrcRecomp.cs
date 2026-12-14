using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;
using System.Windows.Forms;

[assembly: AssemblyTitle("WRC: Rally Evolved Recomp")]
[assembly: AssemblyDescription("Portable launcher for WRC: Rally Evolved Recomp")]
[assembly: AssemblyCompany("PipeKnight")]
[assembly: AssemblyProduct("WRC: Rally Evolved Recomp")]
[assembly: AssemblyVersion(WrcRecomp.Version + ".0")]
[assembly: AssemblyFileVersion(WrcRecomp.Version + ".0")]
[assembly: AssemblyInformationalVersion(WrcRecomp.Version)]

internal static class WrcRecomp
{
    internal const string Version = "0.2.5";
    private const string Backend = "ps2-native-recomp-157e1781de61c1b338986a8f6350024838c048f1.zip";
    private const string Help =
        "WRC: Rally Evolved Recomp\n\n" +
        "WrcRecomp.exe [--disc PATH] [--data-dir PATH] [--setup-dir PATH]\n" +
        "              [--prepare | --inspect-disc | --direct]\n" +
        "              [--fullscreen | --windowed] [--widescreen]\n" +
        "              [--window-size WIDTHxHEIGHT] [--render-scale 1..4]\n" +
        "              [--controller-layout classic|racing-triggers|wheel]\n" +
        "              [--frame-limit N] [--headless] [--no-save]\n\n" +
        "Choose a retail PlayStation 2 ISO. The launcher builds the runner locally.\n" +
        "Use --version to print the launcher version.";

    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Length == 1 && args[0] == "--version")
        {
            Console.WriteLine("WRC: Rally Evolved Recomp " + Version);
            return 0;
        }
        if (args.Length == 1 && args[0] == "--help")
        {
            Console.WriteLine(Help);
            return 0;
        }
        try { return Run(args); }
        catch (ArgumentException error) { Console.Error.WriteLine(error.Message); return 2; }
        catch (IOException error) { Console.Error.WriteLine(error.Message); return 3; }
        catch (UnauthorizedAccessException error) { Console.Error.WriteLine(error.Message); return 3; }
        catch (Win32Exception error) { Console.Error.WriteLine(error.Message); return 3; }
    }

    private static int Run(string[] args)
    {
        string disc = null;
        string data = Environment.GetEnvironmentVariable("RECOMPLAUNCHER_DATA");
        string setup = null;
        string mode = "Play";
        bool direct = false;
        bool fullscreen = false;
        var options = new List<string>();
        for (int i = 0; i < args.Length; i++)
        {
            switch (args[i])
            {
                case "--disc": disc = Value(args, ref i); break;
                case "--data-dir": data = Value(args, ref i); break;
                case "--setup-dir": setup = Value(args, ref i); break;
                case "--prepare": mode = "Prepare"; break;
                case "--inspect-disc": mode = "Inspect"; break;
                case "--direct": direct = true; break;
                case "--fullscreen": fullscreen = true; break;
                case "--windowed": fullscreen = false; break;
                case "--widescreen": options.Add("-Widescreen"); break;
                case "--no-save": options.Add("-NoSave"); break;
                case "--headless": options.Add("-Headless"); break;
                case "--frame-limit": AddOption(options, "-FrameLimit", Value(args, ref i)); break;
                case "--render-scale": AddOption(options, "-RenderScale", Value(args, ref i)); break;
                case "--controller-layout":
                    string layout = Value(args, ref i);
                    if (layout != "classic" && layout != "racing-triggers" && layout != "wheel")
                        throw new ArgumentException("Controller layout must be classic, racing-triggers or wheel.");
                    AddOption(options, "-ControllerLayout", layout);
                    break;
                case "--window-size": AddOption(options, "-WindowSize", Value(args, ref i)); break;
                default:
                    if (args[i].StartsWith("-", StringComparison.Ordinal) || disc != null)
                        throw new ArgumentException("Unknown argument " + args[i]);
                    disc = args[i];
                    break;
            }
        }

        data = Path.GetFullPath(String.IsNullOrEmpty(data)
            ? Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "WrcRecompData") : data);
        setup = Path.GetFullPath(String.IsNullOrEmpty(setup) ? Path.Combine(data, "cache", "setup") : setup);
        string lastDisc = Path.Combine(data, "disc.txt");
        bool interactive = disc == null && !direct && mode == "Play";
        if (interactive)
        {
            using (var picker = new OpenFileDialog())
            {
                picker.Title = "Select your WRC: Rally Evolved PS2 disc";
                picker.Filter = "PS2 DVD images (*.iso)|*.iso";
                if (File.Exists(lastDisc)) picker.FileName = File.ReadAllText(lastDisc).Trim();
                if (picker.ShowDialog() != DialogResult.OK) return 0;
                disc = picker.FileName;
            }
        }
        if (disc == null || !File.Exists(disc) || !String.Equals(Path.GetExtension(disc), ".iso", StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("Choose a readable retail PS2 DVD ISO.");
        if (direct && mode != "Play") throw new ArgumentException("--direct is a play option.");

        string support = InstallSupport(data);
        if (direct)
        {
            string python = Path.Combine(setup, "portable", "python", "python.exe");
            if (!File.Exists(python)) throw new IOException("Run --prepare with this disc before using --direct.");
            var prepared = new List<string> {
                "-B", "-I", Path.Combine(support, "scripts", "Run-PreparedWindows.py"),
                "-Disc", Path.GetFullPath(disc), "-DataDirectory", data, "-SetupDirectory", setup
            };
            prepared.AddRange(options);
            if (fullscreen) prepared.Add("-Fullscreen");
            return RunProcess(python, prepared, data);
        }

        var command = new List<string> {
            "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", Path.Combine(support, "scripts", "Run-Windows.ps1"),
            "-Disc", Path.GetFullPath(disc), "-Mode", mode, "-DataDirectory", data, "-SetupDirectory", setup,
            "-BackendArchive", Path.Combine(support, "sources", Backend)
        };
        command.AddRange(options);
        if (fullscreen) command.Add("-Fullscreen");
        if (mode != "Inspect") File.WriteAllText(lastDisc, Path.GetFullPath(disc), Encoding.UTF8);
        string powershell = Path.Combine(Environment.SystemDirectory, "WindowsPowerShell", "v1.0", "powershell.exe");
        if (interactive)
            Console.WriteLine("First setup can take several minutes. Keep this window open until the game starts.");
        DateTime started = DateTime.UtcNow;
        if (RunProcess(powershell, command, data) == 0) return 0;
        if (interactive)
        {
            string log = Path.Combine(data, "logs", "last-launch-error.txt");
            string message = "WRC could not start. Check the setup window for details.";
            if (File.Exists(log) && File.GetLastWriteTimeUtc(log) >= started.AddSeconds(-1))
            {
                string[] details = File.ReadAllLines(log);
                if (details.Length > 2) message += "\n\n" + details[2];
                message += "\n\nError log: " + log;
            }
            MessageBox.Show(message, "WRC: Rally Evolved", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
        return 3;
    }

    private static int RunProcess(string program, List<string> command, string data)
    {
        var start = new ProcessStartInfo(program) {
            UseShellExecute = false,
            Arguments = String.Join(" ", command.ConvertAll(Quote)),
            WorkingDirectory = data
        };
        // Let Windows PowerShell construct its module path even when launched from PowerShell 7.
        start.EnvironmentVariables.Remove("PSModulePath");
        using (var process = Process.Start(start))
        {
            process.WaitForExit();
            return process.ExitCode;
        }
    }

    private static string Value(string[] args, ref int index)
    {
        if (++index == args.Length || String.IsNullOrWhiteSpace(args[index]) || args[index].StartsWith("--", StringComparison.Ordinal))
            throw new ArgumentException("Missing value for " + args[index - 1]);
        return args[index];
    }

    private static void AddOption(List<string> args, string name, string value)
    {
        args.Add(name);
        args.Add(value);
    }

    private static string InstallSupport(string data)
    {
        Assembly assembly = typeof(WrcRecomp).Assembly;
        string location = Path.Combine(data, "support", Version + "-" + assembly.ManifestModule.ModuleVersionId.ToString("N"));
        if (Directory.Exists(location)) return location;
        string staging = location + "." + Guid.NewGuid().ToString("N");
        Directory.CreateDirectory(staging);
        try
        {
            foreach (string name in assembly.GetManifestResourceNames())
            {
                if (!name.StartsWith("support/", StringComparison.Ordinal)) continue;
                string destination = Path.GetFullPath(Path.Combine(staging, name.Substring("support/".Length)));
                if (!destination.StartsWith(staging + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                    throw new IOException("Invalid launcher resource path.");
                Directory.CreateDirectory(Path.GetDirectoryName(destination));
                using (Stream source = assembly.GetManifestResourceStream(name))
                using (FileStream target = File.Create(destination)) source.CopyTo(target);
            }
            try { Directory.Move(staging, location); }
            catch (IOException) { if (!Directory.Exists(location)) throw; }
        }
        finally { if (Directory.Exists(staging)) Directory.Delete(staging, true); }
        return location;
    }

    private static string Quote(string value)
    {
        var result = new StringBuilder("\"");
        int slashes = 0;
        foreach (char character in value)
        {
            if (character == '\\') { slashes++; continue; }
            if (character == '"') result.Append('\\', slashes * 2 + 1);
            else result.Append('\\', slashes);
            result.Append(character);
            slashes = 0;
        }
        result.Append('\\', slashes * 2);
        return result.Append('"').ToString();
    }
}
