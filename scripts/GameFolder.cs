// Where a game keeps its files on Windows: one folder that the player chooses at the first start, finds again and can move.
// Nothing in here names a game, so that my other ports can take the file unchanged.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;

class GameFolder {
    const int Longest = 110;  // the build tools have paths of up to 145 characters inside this folder, and Windows stops at 260

    const string Unfinished = "unfinished move.txt", Left = "moved away.txt";  // no folder with one of these is an installation
    readonly string title, name, program;
    readonly long needed, kept;
    readonly string[] marks;
    long size;  // of the files to be moved, once it is known

    // What the window for moving says about the compiled game. A game that may need a new setup in the new place says so here.
    public string AfterMove = "The compiled game moves along; after an update it is set up again at the next start, as always.";

    // name: of the folder. needed: free space for a setup. kept: what stays afterwards. marks: files and folders that only this game has in it.
    public GameFolder(string title, string name, long needed, long kept, params string[] marks) {
        this.needed = needed;
        this.kept = kept;
        this.title = title;
        this.name = name;
        this.marks = marks;
        program = AppDomain.CurrentDomain.BaseDirectory;
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool GetDiskFreeSpaceEx(string folder, out ulong free, out ulong total, out ulong all);

    static string Local { get { return Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData); } }
    public string Usual { get { return Path.Combine(Local, name); } }
    string Beside { get { return Path.Combine(program, name); } }
    string Note { get { return Path.Combine(Local, name + ".txt"); } }  // holds the chosen folder, for a program that was updated or moved

    static bool Same(string a, string b) {
        return String.Equals(a.TrimEnd('\\'), b.TrimEnd('\\'), StringComparison.OrdinalIgnoreCase);
    }

    static bool Within(string path, string folder) {
        return (path.TrimEnd('\\') + "\\").StartsWith(folder.TrimEnd('\\') + "\\", StringComparison.OrdinalIgnoreCase);
    }

    static bool Empty(string folder) {
        return !Directory.Exists(folder) || Directory.GetFileSystemEntries(folder).Length == 0;
    }

    static bool Marked(string folder, string mark) {
        return File.Exists(Path.Combine(folder, mark));
    }

    bool Ours(string folder) {
        if (Marked(folder, Unfinished) || Marked(folder, Left)) return false;
        foreach (string mark in marks) {
            string path = Path.Combine(folder, mark);
            if (File.Exists(path) || Directory.Exists(path)) return true;
        }
        return false;
    }

    string Noted() {
        try {
            string folder = File.ReadAllText(Note).Trim();
            return folder.Length > 0 && Path.IsPathRooted(folder) ? folder : null;
        } catch (IOException) {
        } catch (UnauthorizedAccessException) {
        } catch (ArgumentException) {}
        return null;
    }

    // The folder in use, or null: beside the program, the chosen one, then the place of the versions that did not ask.
    // remember: note a folder beside the program too, so that a newer program finds it from anywhere.
    public string Find(bool remember) {
        if (Ours(Beside)) {
            if (remember) Remember(Beside);
            return Beside;
        }
        string noted = Noted();
        if (noted != null && Ours(noted)) return noted;
        return Ours(Usual) ? Usual : null;
    }

    public void Remember(string folder) {
        if (Same(folder, Usual)) {
            File.Delete(Note);
            return;
        }
        string noted = Noted();
        if (noted != null && Same(noted, folder)) return;
        try {
            File.WriteAllText(Note, folder + "\r\n", new UTF8Encoding(false));
        } catch (Exception e) {
            if (!(e is IOException || e is UnauthorizedAccessException) || !Same(folder, Beside)) throw;  // beside the program it is found anyway
        }
    }

    static string Existing(string folder) {
        while (folder != null && !Directory.Exists(folder)) folder = Path.GetDirectoryName(folder);
        return folder;
    }

    static long Free(string folder) {
        ulong free, total, all;
        string at = Existing(folder);
        return at != null && GetDiskFreeSpaceEx(at, out free, out total, out all) ? (long)Math.Min(free, (ulong)long.MaxValue) : -1;
    }

    static string Size(long bytes) {
        return bytes >= 10L << 30 ? (bytes >> 30) + " GB" : (bytes / (double)(1 << 30)).ToString("0.0") + " GB";
    }

    // Whether files can be made there. What this makes to find out, it takes away again.
    static bool Writable(string folder) {
        string made = null;
        for (string at = folder; at != null && !Directory.Exists(at); at = Path.GetDirectoryName(at)) made = at;
        try {
            Directory.CreateDirectory(folder);
            string test = Path.Combine(folder, "test-" + Guid.NewGuid().ToString("N"));
            using (new FileStream(test, FileMode.CreateNew, FileAccess.Write, FileShare.None, 1, FileOptions.DeleteOnClose)) {}
            return true;
        } catch (IOException) {
            return false;
        } catch (UnauthorizedAccessException) {
            return false;
        } finally {
            for (string at = folder; made != null && at != null && Within(at, made); at = Path.GetDirectoryName(at)) {
                try { Directory.Delete(at); } catch (IOException) { break; } catch (UnauthorizedAccessException) { break; }
            }
        }
    }

    // Beside the program, unless that is no place to stay: a ZIP opened in the Explorer runs from the temporary files, and OneDrive would upload it all.
    public string Suggested() {
        bool stays = !Within(program, Path.GetTempPath());
        foreach (string variable in new[] {"OneDrive", "OneDriveConsumer", "OneDriveCommercial"}) {
            string cloud = Environment.GetEnvironmentVariable(variable);
            if (!String.IsNullOrEmpty(cloud) && Within(program, cloud)) stays = false;
        }
        return stays && Problem(Beside, needed) == null && Writable(Beside) ? Beside : Usual;
    }

    // The folder for what the player typed or picked: never loose files among others, so that deleting the folder removes the game and nothing else.
    string Fitting(string typed) {
        string folder = Path.GetFullPath(typed.Trim().Trim('"'));
        if (Path.GetPathRoot(folder).Length >= folder.Length || (!Empty(folder) && !Ours(folder) && !Marked(folder, Unfinished))) folder = Path.Combine(folder, name);
        return folder.TrimEnd('\\');
    }

    // Why this folder cannot be used, or null.
    static string Problem(string folder, long needed) {
        if (folder.StartsWith(@"\\")) return "Please choose a folder on a drive with a letter.";
        if (folder.IndexOfAny(new[] {';', '%'}) >= 0) return "The build tools cannot work in a folder with ; or % in its name.";
        if (folder.Length > Longest) return "This path is too long for the build tools. " + Longest + " characters are possible.";
        long free = Free(folder);
        if (free < 0) return "This drive cannot be read.";
        if (free < needed) return "Too little space: " + Size(needed) + " needed, " + Size(free) + " free on " + Path.GetPathRoot(folder);
        return null;
    }

    static string Said(Exception e) {
        return e is IOException || e is UnauthorizedAccessException || e is ArgumentException || e is NotSupportedException ? e.Message : null;
    }

    // Asks where the files go. from: the folder in use, if its files are to be moved. Returns null if the player cancels.
    public string Ask(string from) {
        string noted = Noted(), result = null;
        using (var form = new Form()) {
            form.Text = title;
            try { form.Font = new Font(SystemFonts.MessageBoxFont.FontFamily, 9f); } catch (ArgumentException) {}  // Wine without fonts of its own
            form.AutoScaleDimensions = new SizeF(96, 96);
            form.AutoScaleMode = AutoScaleMode.Dpi;
            form.ClientSize = new Size(560, 240);
            form.FormBorderStyle = FormBorderStyle.FixedDialog;
            form.MaximizeBox = form.MinimizeBox = false;
            form.StartPosition = FormStartPosition.CenterScreen;
            form.ShowInTaskbar = true;
            try { form.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch (Exception e) { if (Said(e) == null) throw; }
            var text = new Label {Left = 14, Top = 12, Width = 532, Height = 104, UseMnemonic = false, Text = from == null
                ? "Where should the game's files go?\r\n\r\nThe build tools and the compiled game take about " + Size(kept) + ", and the setup needs " + Size(needed) +
                  " free. Memory card, keys, quick saves and logs go into the same folder. Deleting it removes the game." +
                  (noted != null ? "\r\nThe folder used so far is not there: " + noted : "")
                : "The game's files are in " + from + "\r\nWhere should they go?\r\n\r\nMemory card, keys, quick saves and logs are copied and compared first. " +
                  "Only then the old folder is deleted. " + AfterMove};
            var place = new TextBox {Left = 14, Top = 124, Width = 440, Name = "place"};
            var browse = new Button {Left = 462, Top = 122, Width = 84, Height = 25, Text = "Browse..."};
            var state = new Label {Left = 14, Top = 154, Width = 532, Height = 46, UseMnemonic = false};
            var use = new Button {Left = 326, Top = 204, Width = 128, Height = 27, Text = from == null ? "Use this folder" : "Move the files"};
            var cancel = new Button {Left = 462, Top = 204, Width = 84, Height = 27, Text = "Cancel", DialogResult = DialogResult.Cancel};
            Func<string> look = () => {  // shows what would happen with the text; returns the folder if it can be used
                string problem, folder = null;
                try {
                    folder = Fitting(place.Text);
                    problem = Problem(folder, from == null && !Ours(folder) ? needed : 0) ??
                        (from != null ? Unmovable(from, folder) : Empty(folder) || Ours(folder) ? null : "There are already other files in " + folder);
                } catch (Exception e) {
                    problem = Said(e);
                    if (problem == null) throw;
                }
                state.ForeColor = problem == null ? SystemColors.ControlText : Color.Firebrick;
                state.Text = problem ?? "Free on " + Path.GetPathRoot(folder) + ": " + Size(Free(folder)) + "\r\nFolder: " + folder;
                use.Enabled = problem == null;
                return problem == null ? folder : null;
            };
            place.TextChanged += (s, e) => look();
            browse.Click += (s, e) => {
                using (var dialog = new FolderBrowserDialog {Description = "Folder for the game's files", ShowNewFolderButton = true}) {
                    string at = null;
                    try { at = Existing(Path.GetFullPath(place.Text.Trim())); } catch (Exception x) { if (Said(x) == null) throw; }
                    if (at != null) dialog.SelectedPath = at;
                    if (dialog.ShowDialog(form) == DialogResult.OK) place.Text = dialog.SelectedPath;
                }
            };
            use.Click += (s, e) => {
                string folder = look();
                if (folder == null) return;
                if (!Writable(folder)) {
                    state.ForeColor = Color.Firebrick;
                    state.Text = "No files can be made in this folder. Please choose another one.";
                    return;
                }
                result = folder;
                form.DialogResult = DialogResult.OK;
            };
            form.Controls.AddRange(new Control[] {text, place, browse, state, use, cancel});
            form.AcceptButton = use;
            form.CancelButton = cancel;
            string suggested = from == null ? Suggested() : Same(from, Beside) ? Usual : Beside;
            place.Text = suggested;
            look();
            return form.ShowDialog() == DialogResult.OK ? result : null;
        }
    }

    string Unmovable(string from, string to) {
        if (Same(from, to)) return "The files are already there.";
        if (Within(to, from) || Within(from, to)) return "One of the two folders would lie inside the other.";
        if (!Empty(to) && !Marked(to, Unfinished)) return "There are already files in " + to;
        if (!SameDrive(from, to)) {
            if (size == 0) {
                foreach (string file in Directory.EnumerateFiles(from, "*", SearchOption.AllDirectories)) size += new FileInfo(file).Length;
                size += 100L << 20;
            }
            long free = Free(to);
            if (free < size) return "Too little space: " + Size(size) + " needed, " + Size(free) + " free on " + Path.GetPathRoot(to);
        }
        return null;
    }

    static bool SameDrive(string a, string b) {
        return Same(Path.GetPathRoot(a), Path.GetPathRoot(b));
    }

    static byte[] Sum(string file) {
        using (var hash = SHA256.Create())
        using (var stream = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.Read)) return hash.ComputeHash(stream);
    }

    static bool Equal(string a, string b) {
        return new FileInfo(a).Length == new FileInfo(b).Length && Convert.ToBase64String(Sum(a)) == Convert.ToBase64String(Sum(b));
    }

    // Nothing may move while the game could still save. tools/desktop.py holds the first byte of setup.lock during a setup and while the game runs.
    // The game can outlive it, for example when only the start program is closed; but Windows opens no running program for writing.
    public static void CheckNotRunning(string from) {
        const string running = "The game or its setup is still running. Please close it first.";
        string cache = Path.Combine(from, "cache"), file = Path.Combine(cache, @"setup\setup.lock");
        if (!Directory.Exists(cache)) return;
        foreach (string program in Directory.EnumerateFiles(cache, "*.exe", SearchOption.AllDirectories)) {
            try {
                using (new FileStream(program, FileMode.Open, FileAccess.Write, FileShare.ReadWrite | FileShare.Delete)) {}
            } catch (IOException) {
                throw new IOException(running);
            } catch (UnauthorizedAccessException) {}  // marked as read-only
        }
        if (!File.Exists(file)) return;
        using (var stream = new FileStream(file, FileMode.Open, FileAccess.ReadWrite, FileShare.ReadWrite)) {
            try {
                stream.Lock(0, 1);
                stream.Unlock(0, 1);
            } catch (IOException) {
                throw new IOException(running);
            }
        }
    }

    // Moves the files. Until the new folder is complete and remembered, the old one stays as it is and an error takes the new one away again.
    // Returns the target, which has the game's own folder name added if the given one holds other files.
    public string Move(string from, string typed, Action<string> say) {
        string to = Fitting(typed), problem = Problem(to, 0) ?? Unmovable(from, to);
        if (problem == null && !Writable(to)) problem = "No files can be made in " + to;
        if (problem != null) throw new IOException(problem);
        string cache = Path.Combine(from, "cache"), moved = Path.Combine(to, "cache");
        CheckNotRunning(from);
        if (Marked(to, Unfinished)) {  // a move that was cut off: the original is still complete, the target was empty before
            if (SameDrive(from, to) && !Directory.Exists(cache) && Directory.Exists(moved)) Directory.Move(moved, cache);
            Clear(to);
        }
        var files = new List<string>();  // the player's own files, relative
        foreach (string file in Directory.EnumerateFiles(from, "*", SearchOption.AllDirectories))
            if (!Within(file, cache)) files.Add(file.Substring(from.TrimEnd('\\').Length + 1));
        bool renamed = false, there = Directory.Exists(to);
        try {
            say("Copying memory card, keys, quick saves and logs, " + files.Count + " files");
            Directory.CreateDirectory(to);
            File.WriteAllText(Path.Combine(to, Unfinished), "These are copies. The game's files are still in " + from + "\r\n");
            foreach (string file in files) {
                string copy = Path.Combine(to, file);
                Directory.CreateDirectory(Path.GetDirectoryName(copy));
                File.Copy(Path.Combine(from, file), copy);
                if (!Equal(Path.Combine(from, file), copy)) throw new IOException("The copy of " + file + " differs from the original.");
            }
            if (Directory.Exists(cache)) {
                say("Moving the build tools and the compiled game");
                if (SameDrive(from, to)) {
                    try {
                        Directory.Move(cache, moved);
                        renamed = true;
                    } catch (IOException) {
                    } catch (UnauthorizedAccessException) {}
                }
                if (!renamed) CopyAll(cache, moved, say);
            }
            string disc = Path.Combine(to, "disc.txt");  // the disc image may lie in the folder itself
            if (File.Exists(disc) && Within(File.ReadAllText(disc).Trim(), from))
                File.WriteAllText(disc, Path.Combine(to, File.ReadAllText(disc).Trim().Substring(from.TrimEnd('\\').Length + 1)));
            // Copying to another drive takes a while. Was the game started meanwhile?
            CheckNotRunning(renamed ? to : from);
            foreach (string own in files)
                if (own != "disc.txt" && !Equal(Path.Combine(from, own), Path.Combine(to, own))) throw new IOException("The game changed " + own + " while its files were copied. Nothing was moved.");
            Remember(to);
            File.Delete(Path.Combine(to, Unfinished));  // from here on the new folder counts
        } catch {
            if (renamed) Directory.Move(moved, cache);
            Clear(to);
            if (!there && Directory.Exists(to)) Directory.Delete(to);
            Remember(from);
            throw;
        }
        say("Deleting the old folder");
        string left = Path.Combine(from, Left);
        try {
            File.WriteAllText(left, "The game's files are now in " + to + "\r\n");
            if (Directory.Exists(cache)) Directory.Delete(cache, true);
            foreach (string file in files) {
                string old = Path.Combine(from, file);
                if (file == "disc.txt" || Equal(old, Path.Combine(to, file))) File.Delete(old);
            }
            if (Directory.GetFiles(from, "*", SearchOption.AllDirectories).Length == 1) File.Delete(left);
            DeleteEmpty(from);
        } catch (IOException) {
        } catch (UnauthorizedAccessException) {}
        if (Directory.Exists(from)) say("Some files could not be deleted and are still in " + from);
        return to;
    }

    static void CopyAll(string from, string to, Action<string> say) {
        string[] files = Directory.GetFiles(from, "*", SearchOption.AllDirectories);
        for (int i = 0; i < files.Length; ++i) {
            string copy = Path.Combine(to, files[i].Substring(from.Length + 1));
            Directory.CreateDirectory(Path.GetDirectoryName(copy));
            File.Copy(files[i], copy);
            if (new FileInfo(copy).Length != new FileInfo(files[i]).Length) throw new IOException("The copy of " + files[i] + " is not complete.");
            if (i % 2000 == 1999) say("  " + (i + 1) + " of " + files.Length + " files");
        }
    }

    static void Clear(string folder) {
        foreach (string entry in Directory.Exists(folder) ? Directory.GetFileSystemEntries(folder) : new string[0]) {
            if (Directory.Exists(entry)) Directory.Delete(entry, true); else if (Path.GetFileName(entry) != Unfinished) File.Delete(entry);
        }
        File.Delete(Path.Combine(folder, Unfinished));  // last, so that a half-cleared folder is still known as one
    }

    static void DeleteEmpty(string folder) {
        foreach (string inner in Directory.GetDirectories(folder)) DeleteEmpty(inner);
        if (Empty(folder)) Directory.Delete(folder);
    }

    // A folder for the temporary files of one start. Those of a start that was ended by force go away with the next one.
    public static string Temporary(string data, out IDisposable held) {
        string all = Path.Combine(data, @"cache\temp");
        Directory.CreateDirectory(all);
        foreach (string old in Directory.GetDirectories(all)) {
            try {
                string mark = Path.Combine(old, "running");
                if (File.Exists(mark)) using (new FileStream(mark, FileMode.Open, FileAccess.ReadWrite, FileShare.None)) {}
                else if (Directory.GetCreationTimeUtc(old) > DateTime.UtcNow.AddHours(-1)) continue;  // another start is just making it
                Directory.Delete(old, true);
            } catch (IOException) {
            } catch (UnauthorizedAccessException) {}
        }
        string folder = Path.Combine(all, Guid.NewGuid().ToString("N").Substring(0, 8));
        Directory.CreateDirectory(folder);
        held = new FileStream(Path.Combine(folder, "running"), FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None, 1, FileOptions.DeleteOnClose);
        return folder;
    }
}
