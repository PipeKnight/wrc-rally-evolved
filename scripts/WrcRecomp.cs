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
    internal const string Version = "0.2.22";
    private const string Backend = "ps2-native-recomp-157e1781de61c1b338986a8f6350024838c048f1.zip";
    private const string Help =
        "WRC: Rally Evolved Recomp\n\n" +
        "WrcRecomp.exe [--disc PATH] [--data-dir PATH] [--setup-dir PATH]\n" +
        "              [--prepare | --inspect-disc | --direct]\n" +
        "              [--fullscreen | --windowed] [--widescreen] [--wide-camera]\n" +
        "              [--presentation standard|sdl] [--vsync auto|on|off]\n" +
        "              [--window-size WIDTHxHEIGHT] [--render-scale 1..4|6|8|auto|low-spec|low-spec-single]\n" +
        "              [--road-filter off|2|4|quality] [--mip-filter guest|base|blend]\n" +
        "              [--controller-layout classic|racing-triggers|wheel|wheel-trace|wheel-ffb]\n" +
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
        catch (ArgumentException error) { return Fail(args, error, 2); }
        catch (IOException error) { return Fail(args, error, 3); }
        catch (UnauthorizedAccessException error) { return Fail(args, error, 3); }
        catch (Win32Exception error) { return Fail(args, error, 3); }
    }

    private static int Fail(string[] args, Exception error, int code)
    {
        Console.Error.WriteLine(error.Message);
        if (args.Length == 0)
            MessageBox.Show(error.Message + "\n\nCheck the ISO path and run the EXE from a writable folder.",
                            "WRC: Rally Evolved", MessageBoxButtons.OK, MessageBoxIcon.Error);
        return code;
    }

    // Only the interactive portable launcher asks. Automation and Easy Setup
    // keep their explicit layout and never open a controls dialog.
    private static string PickDisc(string previous, bool chooseLayout, out string selectedLayout, out string selectedScale, bool allowPreset, List<string> options)
    {
        selectedLayout = null;
        selectedScale = null;
        Application.EnableVisualStyles();
        using (var form = new Form())
        {
            form.Text = "WRC: Rally Evolved";
            form.FormBorderStyle = FormBorderStyle.FixedDialog;
            form.StartPosition = FormStartPosition.CenterScreen;
            form.AutoScaleMode = AutoScaleMode.Font;
            form.MaximizeBox = form.MinimizeBox = false;
            form.AutoSize = true;
            form.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            var panel = new FlowLayoutPanel {
                FlowDirection = FlowDirection.TopDown, WrapContents = false,
                Padding = new Padding(16), AutoSize = true, Dock = DockStyle.Fill
            };
            form.Controls.Add(panel);
            panel.Controls.Add(new Label { Text = "PS2 disc image (.iso)", AutoSize = true });
            var path = new TextBox { Width = 340, Text = previous };
            panel.Controls.Add(path);
            var browse = new Button { Text = "Browse...", Width = 100, Height = 30 };
            browse.Click += delegate {
                using (var picker = DiscDialog(path.Text))
                {
                    if (picker.ShowDialog(form) == DialogResult.OK) path.Text = picker.FileName;
                }
            };
            panel.Controls.Add(browse);
            panel.Controls.Add(new Label { Text = chooseLayout
                ? "Paste a path or browse, then choose controls to play."
                : "Paste a path or browse, then press Play.", AutoSize = true });
            var low = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 340 };
            low.Items.AddRange(new[] { "Default graphics", "Low Spec (1x, fewer workers)",
                                       "Low Spec (1x, single core)", "Auto (2x to 1x)",
                                       "Native PS2 (1x)", "2x", "3x", "4x", "6x Ultra", "8x Extreme" });
            low.DropDownWidth = 340;
            low.MaxDropDownItems = low.Items.Count;
            low.SelectedIndex = 0;
            if (allowPreset) panel.Controls.Add(low);
            var road = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 340 };
            road.Items.AddRange(new[] { "Road filter: off", "Road filter: 2 samples",
                                        "Road filter: 4 samples", "Road filter: Quality (higher GPU load)" });
            road.SelectedIndex = 1;
            if (!options.Contains("-RoadFilter")) panel.Controls.Add(road);
            var mip = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 340 };
            mip.Items.AddRange(new[] { "Mipmaps: game settings", "Mipmaps: base texture only", "Mipmaps: blend existing levels" });
            mip.SelectedIndex = 0;
            if (!options.Contains("-MipFilter")) panel.Controls.Add(mip);
            string[] labels = { "Classic controller / keyboard", "Racing triggers",
                                "Wheel and pedals (input only)", "Wheel and pedals + USB trace (no force)",
                                "Wheel + force feedback (1%, F7 to arm)" };
            if (!chooseLayout) labels = new[] { "Play" };
            for (int i = 0; i < labels.Length; ++i)
            {
                var choice = new Button { Text = labels[i], Width = 340, Height = 36,
                                          DialogResult = DialogResult.OK, Tag = i };
                choice.Click += delegate(object sender, EventArgs e) {
                    string value = path.Text.Trim().Trim('"');
                    if (!File.Exists(value) || !value.EndsWith(".iso", StringComparison.OrdinalIgnoreCase))
                    {
                        form.DialogResult = DialogResult.None;
                        MessageBox.Show(form, "Select a readable PS2 ISO or paste its full path.", form.Text);
                        path.Focus();
                        return;
                    }
                    form.Tag = ((Button)sender).Tag;
                };
                panel.Controls.Add(choice);
                if (i == 0) form.AcceptButton = choice;
            }
            panel.Controls.Add(new Label { Text = "F6 calibrates. For force, choose the F7 option and arm in a stage.", AutoSize = true });
            if (form.ShowDialog() != DialogResult.OK || form.Tag == null) return null;
            if (!options.Contains("-RoadFilter"))
                AddOption(options, "-RoadFilter", new[] { "off", "2", "4", "quality" }[road.SelectedIndex]);
            if (mip.SelectedIndex > 0) AddOption(options, "-MipFilter", mip.SelectedIndex == 1 ? "base" : "blend");
            selectedScale = new string[] { null, "low-spec", "low-spec-single", "auto",
                                     "1", "2", "3", "4", "6", "8" }[low.SelectedIndex];
            if (chooseLayout) selectedLayout = InteractiveLayout((int)form.Tag);
            return path.Text.Trim().Trim('"');
        }
    }

    private static OpenFileDialog DiscDialog(string previous)
    {
        return new OpenFileDialog {
            Title = "Select your WRC: Rally Evolved PS2 disc",
            Filter = "PS2 DVD images (*.iso)|*.iso",
            FileName = previous,
            RestoreDirectory = true,
            AutoUpgradeEnabled = false
        };
    }

    private static string InteractiveLayout(int selection)
    {
        // Never inherit a previous motor setting when starting via the picker.
        Environment.SetEnvironmentVariable("PS2_WHEEL_FFB", selection == 3 ? "trace" : selection == 4 ? "1" : null);
        switch (selection)
        {
            case 0: return "classic";
            case 1: return "racing-triggers";
            case 2:
            case 3:
            case 4: return "wheel";
            default: throw new ArgumentOutOfRangeException("selection");
        }
    }

    // Some tools treat brackets in build paths as glob expressions.
    // Move only disposable build files. A direct launch can still use a
    // working installation prepared by an earlier release.
    internal static string BuildDirectory(string original, string local, bool direct)
    {
        if (original.IndexOfAny(new[] { '[', ']' }) < 0 || String.IsNullOrEmpty(local)
            || local.IndexOfAny(new[] { '[', ']' }) >= 0) return original;
        string key;
        using (var hash = System.Security.Cryptography.SHA256.Create())
            key = BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(original.ToUpperInvariant())))
                .Replace("-", "").Substring(0, 24);
        string safe = Path.Combine(local, "WrcRecomp", "build", key);
        if (direct && !File.Exists(Path.Combine(safe, "portable", "python", "python.exe"))
            && File.Exists(Path.Combine(original, "portable", "python", "python.exe"))) return original;
        return safe;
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
                case "--wide-camera": options.Add("-WideCamera"); break;
                case "--widescreen": options.Add("-Widescreen"); break;
                case "--no-save": options.Add("-NoSave"); break;
                case "--headless": options.Add("-Headless"); break;
                case "--frame-limit": AddOption(options, "-FrameLimit", Value(args, ref i)); break;
                case "--presentation":
                    string presentation = Value(args, ref i).ToLowerInvariant();
                    if (presentation != "standard" && presentation != "sdl")
                        throw new ArgumentException("Presentation must be standard or sdl.");
                    AddOption(options, "-Presentation", presentation);
                    break;
                case "--vsync":
                    string sync = Value(args, ref i).ToLowerInvariant();
                    if (sync != "auto" && sync != "on" && sync != "off")
                        throw new ArgumentException("VSync must be auto, on or off.");
                    AddOption(options, "-VSync", sync);
                    break;
                case "--render-scale": AddOption(options, "-RenderScale", Value(args, ref i)); break;
                case "--road-filter":
                    string road = Value(args, ref i);
                    if (road != "off" && road != "2" && road != "4" && road != "quality")
                        throw new ArgumentException("Choose --road-filter off, 2, 4 or quality.");
                    AddOption(options, "-RoadFilter", road);
                    break;
                case "--mip-filter":
                    string mip = Value(args, ref i);
                    if (mip != "guest" && mip != "base" && mip != "blend")
                        throw new ArgumentException("Choose --mip-filter guest, base or blend.");
                    AddOption(options, "-MipFilter", mip);
                    break;
                case "--controller-layout":
                    string layout = Value(args, ref i);
                    if (layout == "wheel-trace" || layout == "wheel-ffb")
                    {
                        layout = InteractiveLayout(layout == "wheel-trace" ? 3 : 4);
                    }
                    if (layout != "classic" && layout != "racing-triggers" && layout != "wheel")
                        throw new ArgumentException("Unknown controller layout. Run --help for the available options.");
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
        string build = BuildDirectory(setup, Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), direct);
        if (build != setup) Console.WriteLine("Using a local build cache because the setup path contains brackets.");
        setup = build;
        string lastDisc = Path.Combine(data, "disc.txt");
        bool interactive = disc == null && !direct && mode == "Play";
        if (interactive)
        {
            string previous = File.Exists(lastDisc) ? File.ReadAllText(lastDisc).Trim() : "";
            bool chooseLayout = args.Length == 0 && String.IsNullOrEmpty(Environment.GetEnvironmentVariable("PS2_PAD_PROFILE"));
            string selected;
            string selectedScale;
            disc = PickDisc(previous, chooseLayout, out selected, out selectedScale, !options.Contains("-RenderScale"), options);
            if (selectedScale != null) AddOption(options, "-RenderScale", selectedScale);
            if (disc == null) return 0;
            if (selected != null) AddOption(options, "-ControllerLayout", selected);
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
            "-NoProfile", "-ExecutionPolicy", "RemoteSigned", "-File", Path.Combine(support, "scripts", "Run-Windows.ps1"),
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
        // Resolve short Windows names before comparing the root with full resource paths.
        string location = Path.GetFullPath(Path.Combine(data, "support",
            Version + "-" + assembly.ManifestModule.ModuleVersionId.ToString("N")));
        // A second launch can arrive while Windows is replacing a damaged file.
        using (var gate = new System.Threading.Mutex(false,
            @"Local\RecompSupport-" + assembly.ManifestModule.ModuleVersionId.ToString("N")))
        {
            try
            {
                if (!gate.WaitOne(TimeSpan.FromSeconds(30)))
                    throw new IOException("Timed out waiting for another launcher to finish setup.");
            }
            catch (System.Threading.AbandonedMutexException)
            {
                // The previous launcher exited. We own the mutex and must check every file.
            }
            try { RestoreSupport(assembly, location); }
            finally { gate.ReleaseMutex(); }
        }
        return location;
    }

    private static void RestoreSupport(Assembly assembly, string location)
    {
        foreach (string name in assembly.GetManifestResourceNames())
        {
            if (!name.StartsWith("support/", StringComparison.Ordinal)) continue;
            string file = Path.GetFullPath(Path.Combine(location, name.Substring("support/".Length)));
            if (!file.StartsWith(location + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                throw new IOException("Invalid launcher resource path.");
            using (Stream source = assembly.GetManifestResourceStream(name))
            using (var contents = new MemoryStream())
            {
                if (source == null) throw new IOException("Missing launcher resource: " + name);
                source.CopyTo(contents);
                WriteSupportFile(file, contents.ToArray());
            }
        }
    }

    private static void WriteSupportFile(string file, byte[] contents)
    {
        if (MatchesSupportFile(file, contents)) return;

        Directory.CreateDirectory(Path.GetDirectoryName(file));
        string temporary = file + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            File.WriteAllBytes(temporary, contents);
            if (File.Exists(file))
                File.Replace(temporary, file, null, true);
            else
                File.Move(temporary, file);
        }
        catch (IOException)
        {
            // Another launch may have published the same complete file while this copy was being written.
            if (!MatchesSupportFile(file, contents)) throw;
        }
        finally
        {
            File.Delete(temporary);
        }
    }

    private static bool MatchesSupportFile(string file, byte[] contents)
    {
        try
        {
            using (var saved = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.Read | FileShare.Delete))
            {
                if (saved.Length != contents.Length) return false;
                byte[] buffer = new byte[Math.Min(contents.Length, 65536)];
                int offset = 0;
                while (offset < contents.Length)
                {
                    int count = saved.Read(buffer, 0, Math.Min(buffer.Length, contents.Length - offset));
                    if (count == 0) return false;
                    for (int i = 0; i < count; ++i)
                        if (buffer[i] != contents[offset + i]) return false;
                    offset += count;
                }
                return true;
            }
        }
        catch (FileNotFoundException) { return false; }
        catch (DirectoryNotFoundException) { return false; }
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
