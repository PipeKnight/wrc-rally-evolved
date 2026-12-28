"""Build a private diagnostic which interprets missing EE entries without compiling."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def instrument(source):
    # missing_code() no longer has the dispatch depth. Fall back in dispatch
    # itself, after its attempts to find a translation and before the halt.
    anchor = "        missing_code(c, pc);\n        return;"
    if source.count(anchor) != 1 or "[offline-ee] entry" in source:
        raise ValueError("Unexpected EE dispatch structure")
    return source.replace(anchor, r'''        // Private coverage probe only. Leave invalid addresses to the normal halt path.
        if (pc >= 0x10000u && pc < 0x02000000u && !(pc & 3u)) {
            static std::set<std::uint32_t> seen;
            if (seen.size() < 128 && seen.insert(pc).second)
                std::fprintf(stderr, "[offline-ee] entry 0x%08X\n", pc);
            [[clang::musttail]] return interpret(c, 0u, depth);
        }
''' + anchor)


def build(runner, ninja, *, rewrite=instrument, destination=None):
    folder = runner.resolve(strict=True).parent
    src = folder.parents[1]
    if not src.is_relative_to(ROOT) or "local" not in src.parts or " " in str(src):
        raise ValueError("Use a trusted private build with no spaces in the source path")
    link = sp.check_output([ninja, "-C", folder, "-t", "commands", "ps2run"], text=True).splitlines()[-1]
    argv = link.split(" && ")[1].split()
    lib, = [word for word in argv if word.endswith("/libps2runtime.a")]
    runtime = Path(lib).resolve(strict=True).parent
    if not runtime.is_relative_to(src) or argv[argv.index("-o")+1] != "ps2run.exe":
        raise ValueError("Unexpected Ninja layout")
    commands = sp.check_output([ninja, "-C", runtime, "-t", "commands"], text=True)
    cc, = [line.split(" -MD ")[0].split() for line in commands.splitlines() if line.endswith("/runtime/src/dispatch.cpp")]
    if cc[0] != argv[0] or not cc[0].endswith("clang++.exe"):
        raise ValueError("Unexpected compiler")
    env = dict(os.environ, PATH=str(Path(cc[0]).parent)+os.pathsep+os.environ["PATH"])
    out = destination or src.parent.parent / "android" / "ee-probe" / folder.name
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        d = Path(tmp)
        includes = src / "runtime/src"
        code = d / "dispatch.cpp"
        code.write_text(rewrite((includes / "dispatch.cpp").read_text()))
        obj = d / "offline.obj"
        sp.run([*cc, "-I"+str(includes), "-c", code, "-o", obj], check=True, cwd=runtime, env=env)
        argv[argv.index("-o")+1] = str(d / "offline.exe")
        argv.insert(argv.index(lib), str(obj))
        argv = [arg for arg in argv if not arg.startswith("-Wl,--out-implib,")]
        sp.run(argv, check=True, cwd=folder, env=env)
        for dll in folder.glob("*.dll"):
            target = out / dll.name
            if destination is None:
                shutil.copyfile(dll, target)
            elif not target.exists():
                target.hardlink_to(dll)
            elif not target.samefile(dll):
                raise ValueError(f"Different runtime library: {target.name}")
        (d / "offline.exe").replace(out / "offline.exe")
    print(out / "offline.exe")
    return out / "offline.exe"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runner", type=Path)
    parser.add_argument("--ninja", required=True, type=Path)
    args = parser.parse_args()
    build(args.runner, args.ninja.resolve(strict=True))
