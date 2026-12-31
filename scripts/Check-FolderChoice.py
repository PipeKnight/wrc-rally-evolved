"""Windows only: where does the finished start program put the game's files, and does it move them safely? No game data.

The real WrcRecomp.cs and GameFolder.cs are compiled with a stand-in for PowerShell, which writes down what it was given and can play the game.
The windows are read and used by messages, as a player would with the mouse. The folders have other names than the game's own, so an installation
on this computer is left alone. The helpers are those of my The Fast and the Furious port."""
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

SCRIPTS = Path(__file__).resolve().parent
CSC = [os.environ.get("CSC") or str(Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe")]
PARTS = "first", "moving", "running"
PART = sys.argv[1] if sys.argv[1:] else ""
NAME, CARD, WINE = f"FolderTest{PART.title()}Data", "wrc-sces-53247.ps2", bool(os.environ.get("WINEPREFIX"))
REPORT = r"""using System; using System.Diagnostics; using System.IO;
class Report {
    static void Main(string[] args) {
        if (args.Length > 0 && args[0] == "play") {  // stands in for the game
            File.WriteAllText(args[1], Process.GetCurrentProcess().Id.ToString());
            System.Threading.Thread.Sleep(120000);
            return;
        }
        string game = Environment.GetEnvironmentVariable("TEST_GAME");
        if (!String.IsNullOrEmpty(game)) {
            File.WriteAllText(game + ".shell", Process.GetCurrentProcess().Id.ToString());
            using (var run = Process.Start(new ProcessStartInfo(game, "play \"" + game + ".pid\"") {UseShellExecute = false})) run.WaitForExit();
            return;
        }
        File.WriteAllLines(Environment.GetEnvironmentVariable("TEST_REPORT"), args);
    }
}"""
user = ctypes.WinDLL("user32", use_last_error=True)
EACH = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_void_p, wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user.GetParent.restype, user.GetParent.argtypes = wintypes.HWND, [wintypes.HWND]
user.GetDlgCtrlID.argtypes = [wintypes.HWND]
results, begin = [], time.monotonic()


def said_in(file):
    """The output of a program: in UTF-8 on GitHub's machines, in the old code page of the console elsewhere."""
    data = file.read_bytes()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("oem", errors="replace")


def check(name, good, seen=""):
    results.append(bool(good))
    print(f"{PART:8} {time.monotonic() - begin:4.0f} s  " + ("ok      " if good else "FAILED  ") + name + ("" if good else f": {seen}"), flush=True)


def text(window):
    value = ctypes.create_unicode_buffer(4000)
    user.SendMessageTimeoutW(window, 0x0D, 4000, value, 2, 5000, None)  # WM_GETTEXT
    return value.value


def kind(window):
    value = ctypes.create_unicode_buffer(200)
    user.GetClassNameW(wintypes.HWND(window), value, 200)
    return value.value


def windows(pid):
    found = []

    def each(window, _):
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(owner))
        if owner.value == pid and user.IsWindowVisible(wintypes.HWND(window)) and ("WindowsForms" in kind(window) or kind(window) == "#32770"):
            found.append(window)
        return True
    user.EnumWindows(EACH(each), 0)
    return found


def parts(window):
    found = []
    user.EnumChildWindows(wintypes.HWND(window), EACH(lambda part, _: found.append(part) or True), 0)
    return found


started = []


class Program:
    """The launcher, started as by a double-click, and what it does until it ends."""
    def __init__(self, program, report, *options, **more):
        self.report = report
        report.unlink(missing_ok=True)
        self.out = report.with_suffix(".out")
        with self.out.open("wb") as stream:
            self.process = subprocess.Popen([str(program), *map(str, options)], cwd=program.parent, stdin=subprocess.DEVNULL, stdout=stream,
                                            stderr=subprocess.STDOUT, env=dict(os.environ, TEST_REPORT=str(report), **more))
        started.append(self.process)

    def window(self, what, seconds=60):
        """The next window: 'disc' is the choice of a file, 'folder' our own one, 'message' a message box."""
        end = time.monotonic() + seconds
        while time.monotonic() < end and self.process.poll() is None:
            for window in windows(self.process.pid):
                inner = [kind(part) for part in parts(window)]
                if what == ("folder" if "WindowsForms" in kind(window) else "disc" if any("Edit" in name for name in inner) else "message") and len(inner) > 1:
                    time.sleep(0.5)
                    return window
            time.sleep(0.1)
        said = said_in(self.out)
        raise SystemExit(f"No window '{what}'; exit {self.process.poll()}, windows {[(kind(w), text(w), [(kind(p), text(p)) for p in parts(w)]) for w in windows(self.process.pid)]}\n{said}")

    def form(self, button):
        """Our window that has this button: its fields, its buttons and its texts."""
        end = time.monotonic() + 60
        while time.monotonic() < end:
            for window in windows(self.process.pid):
                every = parts(window)
                buttons = {text(p): p for p in every if "BUTTON" in kind(p).upper()}
                if button in buttons and enabled(window):
                    time.sleep(0.3)
                    return [p for p in every if "EDIT" in kind(p).upper()], buttons, lambda: "\n".join(text(p) for p in every if "STATIC" in kind(p).upper())
            if self.process.poll() is not None:
                break
            time.sleep(0.1)
        raise SystemExit(f"No window with {button!r}; exit {self.process.poll()}, windows {[(text(w), [text(p) for p in parts(w)]) for w in windows(self.process.pid)]}\n{said_in(self.out)}")

    def write(self, field, value):
        user.SendMessageTimeoutW(field, 0x0C, 0, ctypes.create_unicode_buffer(str(value)), 2, 5000, None)
        time.sleep(0.3)

    def press(self, button):
        user.PostMessageW(button, 0xF5, 0, 0)  # BM_CLICK
        time.sleep(0.3)

    def dismiss(self):
        window = self.window("message")
        said = "\n".join(text(p) for p in parts(window))
        user.PostMessageW(window, 0x10, 0, 0)  # WM_CLOSE
        return said

    def end(self):
        """Exit code, the data and the setup folder that PowerShell was given, and the output."""
        try:
            code = self.process.wait(90)
        except subprocess.TimeoutExpired:
            shown = [[text(w), *(text(p) for p in parts(w))] for w in windows(self.process.pid)]
            raise SystemExit(f"The program waits. Its windows: {shown}\n{said_in(self.out)}")
        given = self.report.read_text(encoding="utf-8").splitlines() if self.report.is_file() else []
        value = lambda name: given[given.index(name) + 1] if name in given else None
        return code, value("-DataDirectory"), value("-SetupDirectory"), said_in(self.out)


def enabled(window):
    return bool(user.IsWindowEnabled(wintypes.HWND(window)))


def tree(folder):
    return {f.relative_to(folder).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest() for f in folder.rglob("*") if f.is_file()}


def player(folder):
    """What an installation of 1.0.x has: files of a player and a made-up setup."""
    for name, size in ((CARD, 300000), ("keys.ini", 900), ("display.txt", 0), ("states/one [1].state", 200000), ("logs/a.log", 100), ("support/1.0.2-x/LICENSE", 1000),
                       ("cache/setup/ps2-native-recomp-x/build/native-wrc/ps2run.exe", 5000), ("cache/setup/portable/python/python.exe", 7000), ("cache/157e/wrc/ee/a.dll", 4000)):
        file = folder / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(os.urandom(size))
    for name in ("cache/setup/ps2-native-recomp-x/build/native-wrc/build.ninja", "cache/setup/ps2-native-recomp-x/build/native-wrc/CMakeCache.txt",
                 "cache/setup/portable/cmake/share/CMakeCache.txt"):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(str(folder))  # CMake notes the place
    (folder / "display.txt").write_text("--windowed\n--original-aspect\n")


PLACES = "cache/setup/ps2-native-recomp-x/build/native-wrc/build.ninja", "cache/setup/ps2-native-recomp-x/build/native-wrc/CMakeCache.txt"


def same(folder, before):
    """The files of an installation; a start adds its own support files and notes the disc. After a move the notes of CMake about the old place are gone."""
    now = tree(folder)
    before = {name: value for name, value in before.items() if name not in PLACES}
    return folder.is_dir() and all(now.get(name) == value for name, value in before.items() if name != "disc.txt")


def compiled(temp, output):
    shell = 'Path.Combine(Environment.SystemDirectory, "WindowsPowerShell", "v1.0", "powershell.exe")'
    source = (SCRIPTS / "WrcRecomp.cs").read_text(encoding="utf-8-sig")
    for old, new, count in ((shell, f'@"{temp / "shell.exe"}"', 1), ('"WrcRecompData"', f'"{NAME}"', 2), ('"WrcRecomp", "build"', f'"{NAME}Build"', 1)):
        if source.count(old) != count:
            raise SystemExit(f"{old} is there {source.count(old)} times")
        source = source.replace(old, new)
    (temp / "WrcRecomp.cs").write_text(source, encoding="utf-8-sig")
    subprocess.run([*CSC, "/nologo", "/platform:x64", "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", f"/out:{output}", str(temp / "WrcRecomp.cs"),
                    str(SCRIPTS / "GameFolder.cs"), str(SCRIPTS / "SetupError.cs"), str(SCRIPTS / "ToolIntegrity.cs")], check=True)


PLAY = "Classic controller / keyboard"


def play(run, disc):
    fields, buttons, _ = run.form("Change...")
    run.write(fields[0], disc)
    run.press(buttons[PLAY])
    return run.end()


def first(temp, other, report, disc, note, usual, built):
    """The first start, with and without another folder, and later ones."""
    home = other / "Spiele für mich"
    home.mkdir()
    shutil.copy(built, home / "Game.exe")
    beside = home / NAME
    run = Program(home / "Game.exe", report)
    fields, buttons, said = run.form("Change...")
    check("the start window says where the files go", f"Files go to: {beside}" in said() and "GB free there, the setup needs 2.5 GB" in said(), said())
    if os.environ.get("TEST_PICTURE"):
        time.sleep(float(os.environ["TEST_PICTURE"]))
    window = next(w for w in windows(run.process.pid) if "WindowsForms" in kind(w))
    user.PostMessageW(window, 0x10, 0, 0)  # WM_CLOSE
    code = run.process.wait(60)
    check("closed, it leaves nothing behind", code == 0 and not beside.exists() and not note.exists() and not usual.exists(), (code, os.listdir(home)))
    code, data, setup, out = play(Program(home / "Game.exe", report), disc)
    check("without a change everything goes beside the program, as before", (code, data, setup) == (0, str(beside), str(beside / "cache/setup")), (code, data, setup, out))
    check("the program says where the files are", f"The game's files are in {beside}" in out, out)
    newer = temp / "Downloads"
    newer.mkdir()
    shutil.copy(built, newer / "Game-new.exe")
    (beside / "cache").mkdir(exist_ok=True)
    run = Program(newer / "Game-new.exe", report)
    _, _, said = run.form("Change...")
    check("a newer program in another folder finds them", f"Files are in: {beside}" in said(), said())
    code, data, _, out = play(run, disc)
    check("and uses them", code == 0 and data == str(beside) and not (newer / NAME).exists(), (code, data, out))
    shutil.rmtree(beside)
    note.unlink()

    run = Program(home / "Game.exe", report)
    fields, buttons, said = run.form("Change...")
    run.write(fields[0], disc)
    run.press(buttons["Change..."])
    places, inner, told = run.form("Use this folder")
    chosen = other / "Rally files"
    run.write(places[0], chosen)
    run.press(inner["Use this folder"])
    time.sleep(1)
    _, buttons, said = run.form("Change...")
    check("another folder can be chosen before the setup", f"Files go to: {chosen}" in said(), said())
    run.press(buttons[PLAY])
    code, data, setup, out = run.end()
    check("the setup goes there", (code, data, setup) == (0, str(chosen), str(chosen / "cache/setup")) and not beside.exists() and (chosen / "display.txt").is_file(), (code, data, setup, out))
    check("the folder is noted", note.read_text(encoding="utf-8").strip() == str(chosen))
    code, data, _, out = Program(home / "Game.exe", report, "--prepare", "--disc", disc).end()
    check("a start with options uses it too", code == 0 and data == str(chosen), (code, data, out))

    away, before = temp / "launcher data", note.read_bytes()
    for name, options, more in (("--data-dir", ("--data-dir", away), {}), ("RecompLauncher", (), {"RECOMPLAUNCHER_DATA": str(away)})):
        code, data, _, out = Program(home / "Game.exe", report, "--prepare", "--disc", disc, *options, **more).end()
        check(f"{name} decides alone", code == 0 and data == str(away) and note.read_bytes() == before and "files are in" not in out, (code, data, out))
    code, _, _, out = Program(home / "Game.exe", report, "--move", other / "x", "--data-dir", away).end()
    check("--move does not touch a folder that somebody else names", code and "does not go with" in out and not (other / "x").exists(), (code, out))


def moving_parts(temp, other, report, disc, note, usual, built):
    """An installation of an older version, and moving it."""
    home = other / "Old [1]"
    home.mkdir()
    shutil.copy(built, home / "Game.exe")
    old, build = home / NAME, usual.with_name(NAME + "Build")
    player(old)
    before = tree(old)
    run = Program(home / "Game.exe", report)
    _, _, said = run.form("Change...")
    check("an installation of an older version is found", f"Files are in: {old}" in said(), said())
    code, data, setup, out = play(run, disc)
    check("it goes on unchanged", code == 0 and data == str(old) and same(old, before), (code, data, out))
    check("with brackets the build lies apart, as before", Path(setup).parent == build, setup)
    where = Program(home / "Game.exe", report, "--where").end()[-1]
    check("--where lists the places", all(str(p) in where for p in (old / CARD, old / "keys.ini", old / "states", old / "logs", setup)), where)
    (Path(setup) / "portable").mkdir(parents=True)
    (Path(setup) / "portable/a.bin").write_bytes(bytes(1000))
    now = tree(old)
    code, _, _, out = Program(home / "Game.exe", report, "--move", old / "inner").end()
    check("a folder inside the old one is refused", code and "inside the other" in out and tree(old) == now, (code, out))
    there = other / "Moved"
    code, _, _, out = Program(home / "Game.exe", report, "--move", there).end()
    check("the files move", code == 0 and same(there, now) and not old.exists(), (code, out))
    check("what has to be set up again is said before", "square brackets" in out and out.index("square brackets") < out.index("Copying memory card"), out)
    check("the notes about the old place are gone, those of the tools are not", not any((there / name).exists() for name in PLACES) and (there / "cache/setup/portable/cmake/share/CMakeCache.txt").is_file())
    check("the build that lay apart is gone", not list(build.glob("*")), list(build.glob("*")))
    code, data, setup, out = Program(home / "Game.exe", report, "--prepare", "--disc", disc).end()
    check("the next start uses the new folder", (code, data, setup) == (0, str(there), str(there / "cache/setup")), (code, data, setup, out))

    games = "cache/setup/ps2-native-recomp-x/games"
    for game in ("linked", "only"):
        (there / games / game).mkdir(parents=True)
    (there / games / "only/disc.iso").write_bytes(b"the only copy of a disc image")
    now = tree(there)
    image = there.with_name("my disc.iso")
    image.write_bytes(os.urandom(5000))
    os.link(image, there / games / "linked/disc.iso")  # as scripts/port.sh of the build makes it
    content = image.read_bytes()
    run = Program(home / "Game.exe", report)
    fields, buttons, said = run.form("Change...")
    run.press(buttons["Change..."])
    places, inner, told = run.form("Move the files")
    check("the window for moving names the old folder and says that a new setup may follow", str(there) in told() and "may have to be set up again" in told(), told())
    drive = temp / "Another drive"
    run.write(places[0], drive)
    run.press(inner["Move the files"])
    end = time.monotonic() + 60
    while time.monotonic() < end and there.exists():
        time.sleep(0.2)
    time.sleep(1)
    fields, buttons, said = run.form("Change...")
    check("the files move with the button, to another drive too", same(drive, now) and not there.exists() and f"Files are in: {drive}" in said(), said())
    check("the build's second name of the disc image does not become a copy", not (drive / games / "linked/disc.iso").exists() and image.read_bytes() == content)
    run.press(buttons[PLAY])
    code, data, _, out = run.end()
    check("and the game starts from there", code == 0 and data == str(drive) and same(drive, now), (code, data, out))
    check("with the player's choices", (drive / "display.txt").read_text().split() == ["--windowed", "--original-aspect"], (drive / "display.txt").read_text())


def running(temp, other, report, disc, note, usual, built):
    """Nothing moves while the setup or the game works."""
    home = other / "Home"
    home.mkdir()
    shutil.copy(built, home / "Game.exe")
    old = home / NAME
    player(old)
    game = old / "cache/setup/ps2-native-recomp-x/build/native-wrc/ps2run.exe"
    shutil.copy(temp / "shell.exe", game)
    lock, before = old / "cache/setup/.setup.lock", tree(old)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype, kernel.CreateFileW.argtypes = wintypes.HANDLE, [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    held = kernel.CreateFileW(str(lock), 0xC0000000, 0, None, 4, 0x80, None)  # as Run-Windows.ps1 opens it: nobody else
    code, _, _, out = Program(home / "Game.exe", report, "--move", other / "During the setup").end()
    kernel.CloseHandle(held)
    check("during a setup nothing is moved", code and "still running" in out and same(old, before) and not (other / "During the setup").exists(), (code, out))
    # Closing the start program takes the game along. But when PowerShell in the middle ends, it lets go of the game, which goes on
    run = Program(home / "Game.exe", report, TEST_GAME=str(game))
    fields, buttons, _ = run.form("Change...")
    run.write(fields[0], disc)
    run.press(buttons[PLAY])
    notes = [Path(f"{game}.shell"), Path(f"{game}.pid")]
    end = time.monotonic() + 60
    while time.monotonic() < end and not (notes[1].is_file() and notes[1].read_text().strip()):
        time.sleep(0.1)
    ids = [int(f.read_text()) for f in notes]
    os.kill(ids[0], 9)
    run.dismiss()
    run.process.wait(60)
    code, _, _, out = Program(home / "Game.exe", report, "--move", other / "During the game").end()
    check("while only the game itself still runs nothing is moved", code and "still running" in out and same(old, before) and not (other / "During the game").exists(), (code, out))
    os.kill(ids[1], 9)
    time.sleep(0.5)
    code, _, _, out = Program(home / "Game.exe", report, "--move", other / "Afterwards").end()
    check("afterwards it moves", code == 0 and same(other / "Afterwards", before) and not old.exists(), (code, out))


def part():
    local = Path(os.environ["LOCALAPPDATA"])
    if list(local.glob(NAME + "*")):
        raise SystemExit(f"{local} already has files of this test")
    with tempfile.TemporaryDirectory(prefix="wrc", ignore_cleanup_errors=True) as temp:
        temp = Path(temp).resolve()
        (temp / "Report.cs").write_text(REPORT)
        subprocess.run([*CSC, "/nologo", f"/out:{temp / 'shell.exe'}", str(temp / "Report.cs")], check=True)
        compiled(temp, temp / "built.exe")
        disc = temp / "my disc [Europe].iso"
        disc.write_bytes(bytes(2048))
        other = Path(tempfile.mkdtemp(prefix="wrc", dir=os.environ["TEST_OTHER"]))
        print(f"{PART:8} temporary files on {temp.drive}, the other drive is {other.drive}", flush=True)
        try:
            {"first": first, "moving": moving_parts, "running": running}[PART](temp, other, temp / "report.txt", disc, local / f"{NAME}.txt", local / NAME, temp / "built.exe")
        finally:
            for process in started:  # one that still waits for an answer
                if process.poll() is None:
                    process.kill()
                    process.wait()
            shutil.rmtree(other, ignore_errors=True)
            shutil.rmtree(local / NAME, ignore_errors=True)
            shutil.rmtree(local / f"{NAME}Build", ignore_errors=True)
            (local / f"{NAME}.txt").unlink(missing_ok=True)
    if not results or not all(results):
        sys.exit("The choice of the folder does not work as it should")


def main():
    if os.name != "nt":
        raise SystemExit("This test needs Windows")
    if PART:
        return part()
    drive, letter = None, None
    with tempfile.TemporaryDirectory(prefix="wrc", ignore_cleanup_errors=True) as temp:
        if not os.environ.get("TEST_OTHER"):
            # another drive: a real one if there is one, otherwise a letter for a folder; the program treats both the same
            letter = next((f"{c}:" for c in "DEZ" if Path(f"{c}:/").is_dir() and f"{c}:" != Path(temp).resolve().drive and os.access(f"{c}:/", os.W_OK)), None)
            if letter is None:
                letter = drive = next(f"{c}:" for c in "XYVW" if not Path(f"{c}:/").exists())
                subprocess.run(["subst", drive, temp], check=True)
            os.environ["TEST_OTHER"] = f"{letter}/"
        try:  # the parts have nothing in common, so they run at the same time
            runs = [(name, subprocess.Popen([sys.executable, "-B", __file__, name], stdin=subprocess.DEVNULL)) for name in PARTS]
            for name, run in runs:
                print(f"{name}: {'passed' if run.wait() == 0 else 'FAILED'}", flush=True)
        finally:
            if drive:
                subprocess.run(["subst", drive, "/d"], check=False)
    print(f"{time.monotonic() - begin:.0f} s")
    if any(run.returncode for _, run in runs):
        sys.exit("The choice of the folder does not work as it should")


if __name__ == "__main__":
    main()
