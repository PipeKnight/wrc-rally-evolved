"""The smaller set of tools after the setup: what goes, and that ToolIntegrity.cs and VerifiedTools.ps1 accept it for a start and never for a build.
With made-up tools of a few bytes and their checksums."""
import contextlib
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("tidy_build", SCRIPTS / "Tidy-Build.py")
tidy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tidy)

STAYS = {"llvm-mingw": ("bin/clang++.exe", "bin/x86_64-w64-mingw32-clang++.exe", "bin/libwinpthread-1.dll", "include/stdio.h", "x86_64-w64-mingw32/lib/libc++.a",
                        "lib/clang/23/lib/windows/libclang_rt.builtins-x86_64.a", "generic-w64-mingw32/include/windows.h"),
         "busybox": ("busybox.exe", "ln.exe"), "python": ("python.exe",)}
GOES = {"llvm-mingw": ("bin/aarch64-w64-mingw32-clang.exe", "bin/lldb.exe", "bin/liblldb.dll", "bin/clangd.exe", "bin/libpython3.dll", "aarch64-w64-mingw32/lib/a.a",
                       "i686-w64-mingw32/lib/a.a", "armv7-w64-mingw32/lib/a.a", "python/bin/python.exe", "lib/clang/23/lib/linux/a.a",
                       "lib/clang/23/lib/windows/libclang_rt.builtins-aarch64.a"),
        "cmake": ("bin/cmake.exe",), "ninja": ("ninja.exe",), "mingit": ("cmd/git.exe", "usr/bin/bash.exe")}
TOOLS = "llvm-mingw", "cmake", "ninja", "mingit", "busybox", "python"


def make(portable, parts):
    for tool, files in parts.items():
        for name in files:
            file = portable / tool / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(f"{tool}/{name}")


def pin(folder):
    files = sorted((f.relative_to(folder).as_posix(), f) for f in folder.rglob("*") if f.is_file() and f.name != ".installed")
    return hashlib.sha256(b"".join(name.encode() + b"\0" + hashlib.sha256(f.read_bytes()).digest() for name, f in files)).hexdigest()


def left(portable):
    return {f.relative_to(portable).as_posix() for f in portable.rglob("*") if f.is_file()}


NAMES = {f"{tool}/{name}" for tool, files in STAYS.items() for name in files}


class Tools(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="tools [1] ", ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name).resolve()
        self.portable = self.top / "portable"
        make(self.portable, GOES)
        make(self.portable, STAYS)
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def test_only_what_a_build_needs_goes(self):
        (self.portable / "mingit/cmd/git.exe").chmod(0o444)
        self.assertTrue(tidy.tidy_tools(self.portable))
        self.assertEqual(left(self.portable), NAMES)
        self.assertFalse((self.portable / ".tidy").exists())
        self.assertFalse(tidy.tidy_tools(self.portable))

    def test_a_tool_in_use_keeps_the_whole_set(self):
        before, real = left(self.portable), Path.rename

        def rename(path, target):
            if path.name == "lldb.exe":
                raise PermissionError
            return real(path, target)
        with mock.patch.object(Path, "rename", rename):
            self.assertFalse(tidy.tidy_tools(self.portable))
        self.assertEqual(left(self.portable), before)

    def test_what_an_interrupted_run_set_aside_goes_with_the_next(self):
        (self.portable / ".tidy").mkdir()
        (self.portable / "cmake").rename(self.portable / ".tidy/0")
        self.assertTrue(tidy.tidy_tools(self.portable))
        self.assertEqual(left(self.portable), NAMES)

    def test_the_tools_stay_until_the_vector_programs_are_in(self):
        backend = self.top / "backend"
        stamp = backend / "games/g/.vector-programs"
        stamp.parent.mkdir(parents=True)
        self.assertFalse(tidy.finished(backend, "g"))
        stamp.write_text("of an older version")
        self.assertFalse(tidy.finished(backend, "g"))
        stamp.write_text(hashlib.sha256((SCRIPTS / "Vector-Programs.py").read_bytes()).hexdigest())
        self.assertTrue(tidy.finished(backend, "g"))

    def test_a_build_asks_for_the_full_set(self):
        text = (SCRIPTS / "Run-Windows.ps1").read_text(encoding="utf-8-sig")
        full = text.index("Initialize-VerifiedTools $toolchain (Join-Path $backend 'scripts/portable.ps1') $LauncherAssembly -Progress:($Mode -eq 'Prepare')\n".replace("\n", ""))
        self.assertNotIn("-Play", text[full:text.index("\n", full)])
        self.assertLess(full, text.index("scripts/port.sh $game"))
        self.assertLess(full, text.index("Add-VectorPrograms -Python"))
        self.assertIn("-Play:(!$backendStage)", text)  # new sources are patched and built, so they need everything at once

    @unittest.skipUnless(os.name == "nt", "needs .NET Framework and Windows PowerShell")
    def test_the_check_of_the_tools(self):
        source = (SCRIPTS / "ToolIntegrity.cs").read_text(encoding="utf-8-sig")
        for tool in TOOLS:
            source, count = re.subn(rf'(\{{"{tool}", ")[0-9a-f]{{64}}', rf"\g<1>{pin(self.portable / tool)}", source)
            self.assertEqual(count, 1, tool)
        full = self.top / "full"
        make(full, GOES)
        make(full, STAYS)
        tidy.tidy_tools(self.portable)
        source, count = re.subn(r'(TidiedCompiler = ")[0-9a-f]{64}', rf"\g<1>{pin(self.portable / 'llvm-mingw')}", source)
        self.assertEqual(count, 1)
        (self.top / "ToolIntegrity.cs").write_text(source, encoding="utf-8")
        windows = Path(os.environ["SystemRoot"])
        library = self.top / "tools.dll"
        subprocess.run([windows / "Microsoft.NET/Framework64/v4.0.30319/csc.exe", "/nologo", "/target:library", f"/out:{library}", self.top / "ToolIntegrity.cs"], check=True)
        # The installer of the tools, made up: it notes what it is asked for and copies it from the full set.
        (self.top / "installer.ps1").write_text("""param($Dir)
$archives = Join-Path $Dir 'downloads'
$tools = 'llvm-mingw', 'cmake', 'ninja', 'mingit', 'busybox', 'python' | ForEach-Object { @{ Name = $_ } }
function Install-Tool($tool) { Write-Host "fetched $($tool.Name)"; Copy-Item -LiteralPath (Join-Path $env:FULL_SET $tool.Name) -Destination $Dir -Recurse }
""", encoding="utf-8")
        script = (SCRIPTS / "VerifiedTools.ps1").read_text(encoding="utf-8-sig")
        text = (self.top / "installer.ps1").read_text(encoding="utf-8")
        (self.portable / "env.ps1").write_text("# made up", encoding="utf-8")
        for old, new in (("e7c27f50767b82e80936dd106b282300f69984a8338ca4ad6b69cd7ecafd8100", text), ("85227866814312eef494664396e8829f18ecaedc6ff7db11e53a87c74a967dfc", "# made up")):
            self.assertEqual(script.count(old), 1)
            script = script.replace(old, hashlib.sha256(new.encode()).hexdigest())
        (self.top / "VerifiedTools.ps1").write_text(script, encoding="utf-8-sig")
        (self.top / "ask.ps1").write_text("""param($Top, [switch]$Play, [switch]$ReadOnly, [switch]$Direct)
$ErrorActionPreference = 'Stop'
. ([scriptblock]::Create([IO.File]::ReadAllText("$Top/VerifiedTools.ps1")))
try {
    if ($Direct) { [void][Reflection.Assembly]::Load([IO.File]::ReadAllBytes("$Top/tools.dll")); [ToolIntegrity]::Verify("$Top/portable") }
    else { Initialize-VerifiedTools "$Top/portable" "$Top/installer.ps1" "$Top/tools.dll" -Play:$Play -ReadOnly:$ReadOnly }
    'accepted'
} catch { "refused: $($_.Exception.GetBaseException().Message)" }
""", encoding="utf-8-sig")
        env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}

        def ask(*how):
            done = subprocess.run([windows / "System32/WindowsPowerShell/v1.0/powershell.exe", "-NoProfile", "-ExecutionPolicy", "RemoteSigned", "-File", self.top / "ask.ps1", "-Top", self.top, *how],
                                  env=dict(env, FULL_SET=str(full)), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120).stdout
            return "accepted" if "accepted" in done.split() else "refused" if "refused:" in done else done, sorted(re.findall(r"^fetched (\S+)", done, re.M)), done

        def answers(case, wanted):
            for how in (("-Play", "-ReadOnly"), ("-Direct",)):
                self.assertEqual(ask(*how)[0], wanted, (case, how, ask(*how)[2]))
        answers("the tidied set", "accepted")
        self.assertEqual(ask("-ReadOnly")[0], "refused")  # not for a build
        self.assertEqual(ask("-Play")[1], [])

        def damaged(file, wanted="refused"):
            before = file.read_bytes()
            file.write_bytes(bytes([before[0] ^ 1]) + before[1:])
            answers(f"one changed byte in {file.name}", wanted)
            file.unlink()
            answers(f"without {file.name}", wanted)
            file.write_bytes(before)
        for name in ("llvm-mingw/include/stdio.h", "busybox/ln.exe", "python/python.exe"):
            damaged(self.portable / name)
        more = self.portable / "llvm-mingw/bin/lldb.exe"
        more.write_text("llvm-mingw/bin/lldb.exe")
        answers("one file too many", "refused")
        more.unlink()
        # An update: the four tools come back, and nothing of the tidied set stays beside them.
        said = ask()
        self.assertEqual((said[0], said[1]), ("accepted", ["cmake", "llvm-mingw", "mingit", "ninja"]), said[2])
        self.assertEqual(sorted(f.name for f in self.portable.iterdir() if f.is_dir() and f.name != "downloads"), sorted(TOOLS))
        self.assertEqual(ask("-ReadOnly")[0], "accepted")
        answers("the full set", "accepted")
        for name in ("llvm-mingw/bin/lldb.exe", "cmake/bin/cmake.exe"):
            damaged_file = self.portable / name
            before = damaged_file.read_bytes()
            damaged_file.write_bytes(b"X" + before[1:])
            answers(f"one changed byte in {name} of the full set", "refused")
            damaged_file.write_bytes(before)


if __name__ == "__main__":
    unittest.main()
