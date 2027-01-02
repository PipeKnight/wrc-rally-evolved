"""Delete what only the build needed, once the game is ready.

usage: Tidy-Build.py --backend DIR --game SLOT --runner FILE --compiler FILE --cache DIR --disc ISO --video PAL|NTSC [--tools DIR]

Nothing goes but the names below. The game is ready before this begins: the files are first moved aside, then the game starts once without a window,
a sound device or a graphics card, and only when it runs are they deleted. Otherwise they come back. Whatever a crash or a full disk interrupts goes
on at the next start. The sources, the downloads and what the setup takes from the disc stay, so a new build needs nothing from the internet.
That start uses what the setup's drive has compiled (Warm-Stage.py). Without it the runner would compile the whole game first, minutes on a slow
computer, so then nothing is deleted yet. After tools/tidy.py of my WRC 3 port, which has it from The Fast and the Furious.

--tools, on Windows: of the downloaded tools only those for playing stay. The compiler is one, because the game compiles parts that turn up while it
runs. ToolIntegrity.cs knows the checksum of what is left and accepts it for a start; a build gets all tools again, about 286 MB.

It also takes the build's second name of the disc image away. scripts/port.sh makes a hard link to it, so 4 GB would stay in use after the
player has deleted the image."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

KEEP_GOING = {"ignore_cleanup_errors": True} if sys.version_info >= (3, 10) else {}  # a Mac's own Python is 3.9 and does not know this option
BUILD = ("build/tools", "build/cxx_flags", r"build/runtime-native-\d+", "generated/{game}", "third_party/wgpu-native/lib", "third_party/sdl2")
RUNNER = ("CMakeFiles", r"CMakeCache\.txt", r"cmake_install\.cmake", r"build\.ninja", r"\.ninja_deps", r"\.ninja_log", r"ninja\.log", r"lowopt\.txt", r"\.port-config",
          r"libps2(game|runtime)\.a", r"librecomp_rc\.a", r"(ee|vu)recomp(\.exe)?", r"rcheevos\.zip", "rcheevos-[0-9a-f]{40}",
          "(blit|cache|gs|hw|hw_sync)_wgsl\\.cpp", r"live_hdr_(cpu|ee_live_abi|fpu|generated|memory|mmi|vu|vu_ops)\.cpp")
FRAMES = 60
BUILD_TOOLS = "cmake", "ninja", "mingit"
# Of llvm-mingw: whole folders, and single files in bin and in the compiler's own libraries. ToolIntegrity.cs holds the checksum of the rest.
OTHER_SYSTEMS = "aarch64-w64-mingw32", "armv7-w64-mingw32", "i686-w64-mingw32", "python", "lib/clang/*/lib/linux"
OTHER_FILES = (("bin", r"(aarch64|armv7|i686|arm64ec)-.*|.*lldb.*|clangd.*|clang-tidy.*|libpython.*"),
               ("lib/clang/*/lib/windows", r".*-(aarch64|arm|arm64ec|i386)\..*"))


def spent_files(backend, game):
    """The build's own files that are there, relative to the backend."""
    found = []
    for name in (*(line.replace("{game}", re.escape(game)) for line in BUILD), *(f"build/native-{re.escape(game)}/{line}" for line in RUNNER)):
        parent, last = name.replace("\\-", "-").rsplit("/", 1)
        folder = backend / parent
        if folder.is_dir():
            found += [f"{parent}/{path.name}" for path in sorted(folder.iterdir()) if re.fullmatch(last, path.name) and not path.is_symlink()]
    return found


def forget_disc(backend, game):
    """The link to the disc image. An image without another name is somebody's only copy and stays."""
    image = backend / "games" / game / "disc.iso"
    try:
        if image.is_symlink() or (image.is_file() and image.stat().st_nlink > 1):
            image.unlink()
        elif image.is_file():
            print("The setup's folder holds the only copy of a disc image, so it stays there.", flush=True)
    except OSError:
        pass  # in use or write-protected; the next start tries again


def compiled(store):
    return any(file.stat().st_size for file in store.glob("*.dll" if os.name == "nt" else "*.so"))


def starts(command, folder, compiler, store):
    """Whether the finished game still runs, with the software renderer."""
    env = {name: value for name, value in os.environ.items() if not name.upper().startswith(("PS2_", "SDL_"))}
    try:
        with tempfile.TemporaryDirectory(dir=folder, **KEEP_GOING) as temp:
            env.update(PS2_GS="software", PS2_THREADS="0", PS2_LANGUAGE="1", PS2_EE_LIVE=str(store), PS2_EE_CXX=str(compiler), PS2_VU_CXX=str(compiler), PS2_EE_LIVE_BG="0",
                       PS2_EE_LIVE_REPEATED_INTERPRET="1", PS2_INTERP_RANGE="00257220,00257600")
            done = subprocess.run([*command, "--game-dir", temp, "--no-record", "--frames", str(FRAMES)], cwd=temp, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300,
                                  creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except (OSError, subprocess.SubprocessError):
        return False
    return not done.returncode and f"stopped after {FRAMES} frames".encode() in done.stdout


def restore(backend, spare):
    for path in sorted(spare.rglob("*"), key=lambda path: len(path.parts)) if spare.is_dir() else ():
        target = backend / path.relative_to(spare)
        try:
            if path.exists() and not target.exists():
                path.rename(target)
        except OSError:
            pass  # the game does not need it; a new build makes it again


def tidy(backend, game, runner, check):
    """True: the files are gone. False: the game needs them. None: nothing to do, or not possible now."""
    note, spare, spent = runner.with_name(".build-files-needed"), backend / ".spare", backend / ".spent"
    shutil.rmtree(spent, ignore_errors=True)
    names = spent_files(backend, game)
    stamp = f"{runner.stat().st_size} {runner.stat().st_mtime_ns}"
    if not (names or spare.exists()) or (note.is_file() and note.read_text(encoding="ascii", errors="replace") == stamp):
        return None
    print("Deleting what only the setup needed", flush=True)
    try:
        for name in names:
            if not (spare / name).exists():
                (spare / name).parent.mkdir(parents=True, exist_ok=True)
                (backend / name).rename(spare / name)
    except OSError:  # a virus scanner that holds a file, or a full disk
        restore(backend, spare)
        shutil.rmtree(spare, ignore_errors=True)
        return None
    if check():
        try:
            spare.rename(spent)  # from here on nothing comes back
        except OSError:
            return None
        shutil.rmtree(spent, ignore_errors=True)
        return True
    restore(backend, spare)
    shutil.rmtree(spare, ignore_errors=True)
    print("The files of the build stay, because the game did not start without them", flush=True)
    note.write_text(stamp, encoding="ascii")  # not again at every start
    return False


def delete(folder):
    def again(function, path, _):  # MinGit has write-protected files
        try:
            os.chmod(path, stat.S_IWRITE)
            function(path)
        except OSError:
            pass
    shutil.rmtree(folder, onerror=again)


def tidy_tools(portable):
    """All or nothing: the tools that are left have to match one checksum. What an interrupted run has set aside goes with the next one."""
    trash, compiler, moved = portable / ".tidy", portable / "llvm-mingw", []
    if trash.exists():
        delete(trash)
    going = [portable / name for name in BUILD_TOOLS if (portable / name).is_dir()]
    going += [path for name in OTHER_SYSTEMS for path in sorted(compiler.glob(name)) if path.is_dir()]
    going += [path for name, wanted in OTHER_FILES for folder in compiler.glob(name) for path in sorted(folder.iterdir()) if path.is_file() and re.fullmatch(wanted, path.name)]
    if not going:
        return False
    print("Deleting the build tools that playing does not need", flush=True)
    try:
        trash.mkdir()
        for number, path in enumerate(going):
            path.rename(trash / str(number))
            moved.append((trash / str(number), path))
    except OSError:  # one is in use: put them back, the next start tries again
        for aside, path in reversed(moved):
            aside.rename(path)
        return False
    delete(trash)
    return True


def finished(backend, game):
    """Nothing is left to build: the vector programs are in as well."""
    stamp = backend / "games" / game / ".vector-programs"
    return stamp.is_file() and stamp.read_text(encoding="ascii", errors="replace") == hashlib.sha256(Path(__file__).with_name("Vector-Programs.py").read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("backend", "runner", "compiler", "cache", "disc"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--game", required=True)
    parser.add_argument("--video", required=True, choices=("PAL", "NTSC"))
    parser.add_argument("--tools", type=Path)
    args = parser.parse_args()
    backend, runner = args.backend.resolve(), args.runner.resolve()
    forget_disc(backend, args.game)
    store = args.cache / "ee"
    if compiled(store):
        tidy(backend, args.game, runner, lambda: starts([str(runner), "--disc", str(args.disc.resolve()), "--" + args.video.lower()], backend, args.compiler, store))
        if args.tools and finished(backend, args.game) and not spent_files(backend, args.game):
            tidy_tools(args.tools.resolve())


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # the game is ready; nothing here may stop the setup. Other texts would show the player's folders.
        print(f"Some files of the build stay ({type(error).__name__}).", file=sys.stderr, flush=True)
