"""Exercise the real launcher cache with synthetic resources and no game data."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


@unittest.skipUnless(os.name == "nt", "Windows .NET Framework launcher")
class SupportCacheTest(unittest.TestCase):
    def test_support_cache(self):
        compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        source, = Path(__file__).parent.glob("*Recomp.cs")
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            harness = root / "Harness.cs"
            harness.write_text("""
using System;
using System.Reflection;
internal static class Harness {
    public static void Main(string[] args) {
        var install = typeof(CLASSNAME).GetMethod("InstallSupport",
            BindingFlags.Static | BindingFlags.NonPublic);
        Console.WriteLine(install.Invoke(null, new object[] {args[0]}));
    }
}
""".replace("CLASSNAME", source.stem), encoding="utf-8")
            payload = bytes(range(256)) * 300
            (root / "fixture.bin").write_bytes(payload)
            exe = root / "Check.exe"
            subprocess.run([compiler, "/nologo", "/main:Harness", "/platform:x64",
                            "/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll", "/out:" + str(exe),
                            "/resource:fixture.bin,support/scripts/test.bin,private",
                            "/resource:fixture.bin,support/sources/second.bin,private",
                            source.resolve(), source.resolve().with_name("ToolIntegrity.cs"), source.resolve().with_name("GameFolder.cs"), source.resolve().with_name("SetupError.cs"), harness], cwd=root, check=True)
            data = root / "test data [1]"
            data.mkdir()
            save = data / "save.dat"
            save.write_bytes(b"keep")
            # Dot segments reproduce a root whose input spelling differs from its full path.
            command = [exe, data / ".." / data.name]
            location = Path(subprocess.check_output(command, text=True).strip())
            target = location / "scripts/test.bin"
            second = location / "sources/second.bin"
            self.assertEqual(target.read_bytes(), payload)
            unknown = location / "extra.txt"
            unknown.write_bytes(b"untouched")
            os.utime(second, (1100000000, 1100000000))
            stamp = second.stat().st_mtime_ns
            for damage in (None, b"short", payload[:-1] + b"!"):
                if damage is None:
                    target.unlink()
                else:
                    target.write_bytes(damage)
                subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
                self.assertEqual(target.read_bytes(), payload)
                self.assertEqual(second.stat().st_mtime_ns, stamp)
            for _ in range(5):
                target.write_bytes(b"broken")
                second.unlink()
                children = [subprocess.Popen(command, stdout=subprocess.DEVNULL) for _ in range(4)]
                self.assertEqual([p.wait(timeout=30) for p in children], [0] * len(children))
            for file in (target, second):
                self.assertEqual(file.read_bytes(), payload)
            self.assertFalse(list(location.rglob("*.tmp")))
            self.assertEqual(unknown.read_bytes(), b"untouched")
            self.assertEqual(save.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
