using System;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;

// Compiled into the launcher. The installer and direct entry point share the
// same trust root, independent of all writable files in the portable folder.
public static class ToolIntegrity {
    // SHA-256 over ordinal UTF-8 paths, NUL and raw SHA-256 per file.
    // MinGit includes the bash.exe alias. BusyBox includes all eleven applets.
    static readonly Dictionary<string, string> Pins = new Dictionary<string, string> {
        {"llvm-mingw", "308725e99ff80c326acb8785a0ebef33aaeccd54e1445fb9641beefbd5f79939"},
        {"cmake", "b9ec85ee82cb8fc85a20defeb54febcf4caec38c7ce879a5235bf6fc68c7af22"},
        {"ninja", "1a2401bba7ed68a72c39803d3d7c43cdfcb55ceb8df94a76910a99c653de1eaf"},
        {"mingit", "0d050a264110576b2b3f36e3fe644ac0ffc49a80a1c72bb1ed95474b1a5981a5"},
        {"busybox", "c4a7f1c8b9766882bab92cc709da4a739bdaf48ab3154de17f36c9e78a07ca6c"},
        {"python", "312b5c5fed435f852ddb62aa917562357a5c660b7d0064d4df9770952f029219"}
    };

    // What Tidy-Build.py leaves for playing: the compiler without its parts for other processors and systems and without its debugger, and no tools
    // that only a build needs. This set is good for the start of a finished game and never for a build.
    const string TidiedCompiler = "c45ac9c4554298a6118ebdac278171edcd16f21c86e76bda1356d77b6633c058";
    static readonly HashSet<string> BuildOnly = new HashSet<string> { "cmake", "ninja", "mingit" };

    static void CheckLink(FileSystemInfo item) {
        if ((item.Attributes & FileAttributes.ReparsePoint) != 0)
            throw new IOException("Refusing a link in the tool cache: " + item.FullName);
    }

    static void Collect(DirectoryInfo dir, int prefix, SortedDictionary<string, FileInfo> files) {
        CheckLink(dir);
        foreach (var item in dir.EnumerateFileSystemInfos()) {
            CheckLink(item);
            if (item is DirectoryInfo) {
                Collect((DirectoryInfo)item, prefix, files);
            } else {
                string path = item.FullName.Substring(prefix).Replace('\\', '/');
                if (path != ".installed") files.Add(path, (FileInfo)item);
            }
        }
    }

    public static bool Matches(string root, string name) { return Matches(root, name, false); }

    public static bool Matches(string root, string name, bool play) {
        string expected = Pins[name];
        var dir = new DirectoryInfo(root);
        if (!dir.Exists) return play && BuildOnly.Contains(name);
        var files = new SortedDictionary<string, FileInfo>(StringComparer.Ordinal);
        Collect(dir, dir.FullName.Length + 1, files);
        // Hash large trees concurrently, then combine in the same order as
        // the pinned ZIP. Limit concurrent reads on a cold desktop cache.
        var items = new List<KeyValuePair<string, FileInfo>>(files);
        var digests = new byte[items.Count][];
        try {
            Parallel.For(0, items.Count, new ParallelOptions { MaxDegreeOfParallelism = 4 },
                () => SHA256.Create(),
                (i, state, hash) => {
                    using (var input = items[i].Value.OpenRead())
                        digests[i] = hash.ComputeHash(input);
                    return hash;
                }, hash => hash.Dispose());
        } catch (AggregateException error) {
            throw new IOException("Unable to read the " + name + " tools.", error.GetBaseException());
        }
        using (var sha = SHA256.Create())
        using (var tree = new MemoryStream()) {
            for (int i = 0; i < items.Count; i++) {
                byte[] path = Encoding.UTF8.GetBytes(items[i].Key);
                tree.Write(path, 0, path.Length);
                tree.WriteByte(0);
                tree.Write(digests[i], 0, digests[i].Length);
            }
            tree.Position = 0;
            string actual = BitConverter.ToString(sha.ComputeHash(tree)).Replace("-", "");
            return String.Equals(expected, actual, StringComparison.OrdinalIgnoreCase)
                || (name == "cmake" && IsBracketFix(actual.ToLowerInvariant()))
                || (play && name == "llvm-mingw" && String.Equals(TidiedCompiler, actual, StringComparison.OrdinalIgnoreCase));
        }
    }

    // Only the exact compiler detection module edits used by TOCA are allowed.
    static bool IsBracketFix(string hash) {
        return hash == "37c211347a688c3cb0c498d6770b27382cd4ef144bf371e7cf4198855e344eef"
            || hash == "7aadab86b74d0d90b6ddcfadd21980db943059fc98fe5c576df203ea69f670d4"
            || hash == "872fbf0d89e7413d662d5baf1092611f841d8cc70c68c2e297add7578fb32e3a";
    }

    public static bool TextMatches(string path, string expected) {
        if (!File.Exists(path)) return false;
        CheckLink(new FileInfo(path));
        string text;
        try { text = File.ReadAllText(path, new UTF8Encoding(false, true)).Replace("\r\n", "\n"); }
        catch (DecoderFallbackException) { return false; }
        if (Path.GetFileName(path).Equals("env.ps1", StringComparison.OrdinalIgnoreCase))
            text = text.TrimEnd('\n');
        using (var hash = SHA256.Create()) {
            string actual = BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(text))).Replace("-", "");
            return String.Equals(expected, actual, StringComparison.OrdinalIgnoreCase);
        }
    }

    public static void CheckRoot(string portable) {
        var dir = new DirectoryInfo(portable);
        if (dir.Exists) CheckLink(dir);
    }

    public static IEnumerable<string> ToolNames { get { return Pins.Keys; } }

    // For the direct start, which never builds.
    public static void Verify(string portable) {
        CheckRoot(portable);
        foreach (string name in Pins.Keys)
            if (!Matches(Path.Combine(portable, name), name, true))
                throw new IOException("Missing or damaged " + name + " tools. Please run --prepare to repair the cache.");
    }
}
