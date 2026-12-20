"""Relink recorded VU programs into a separate private Windows test runner."""
from pathlib import Path
import argparse
import os
import subprocess as sp
import tempfile
import shutil

ROOT = Path(__file__).resolve().parents[2]


def combine(original, fresh):
    anchor = "const ps2::vu::Program kVuPrograms[] = {"
    def parts(t):
        head, table = t.split(anchor)
        entries, _ = table.split("};", 1)
        return head, [line for line in entries.splitlines() if "{0x" in line]
    old_head, old = parts(original)
    new_head, new = parts(fresh)
    if not any("vu1_" in line for line in new):
        raise ValueError("Expected recorded VU1 entries")
    if any("vu1_" in line for line in old):
        raise ValueError("Pilot only supports a VU0-only baseline")
    if {line.split(",")[1].strip() for line in old} & {line.split(",")[1].strip() for line in new}:
        raise ValueError("Unexpected overlap between recorded and baseline programs")
    table = new_head + "\n".join(line for line in old_head.splitlines() if line.startswith("void vu0_"))
    table += "\n" + anchor + "\n" + "\n".join(old+new) + "\n};\n}\n"
    return table + "void register_generated_vu() { ps2::vu::register_programs(gen::kVuPrograms, %du); }\n" % (len(old)+len(new))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runner", type=Path)
    parser.add_argument("--ninja", type=Path, required=True)
    a = parser.parse_args()
    build = a.runner.resolve(strict=True).parent
    src = build.parents[1]
    local = ROOT/"r-racing-evolution"/"local"
    if not src.is_relative_to(local) or " " in str(src):
        raise ValueError("Use the existing RRE Ninja build in a local path without spaces")
    dest = local/"android"
    recorded = dest/"recordings"/"vu1"
    if not list(recorded.glob("*.bin")):
        raise ValueError("Use offline_probe.py --record-vu first")
    lines = sp.check_output([a.ninja, "-C", build, "-t", "commands", "ps2run"], text=True).splitlines()
    link = lines[-1].split(" && ")[1].split()
    if "libps2game.a" not in link or "ps2run.exe" not in link or link[link.index("-o")+1] != "ps2run.exe":
        raise RuntimeError("Unexpected linker invocation")
    cmd, = [l for l in lines if l.endswith("/vu1_000.cpp") and " -c " in l]
    original = Path(cmd.split(" -c ")[1]).with_name("vu1_table.cpp")
    cc = cmd.split(" -MD ")[0].split()
    env = dict(os.environ, PATH=str(Path(cc[0]).parent)+os.pathsep+os.environ["PATH"])
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        stage = Path(tmp)
        command = [src/"build/tools/vurecomp.exe", recorded, stage]
        vu0 = recorded.with_name("vu0")
        if any(vu0.glob("*.bin")):
            command.extend(["--vu0-dir", vu0])
        sp.run(command, check=True, env=env)
        table = stage/"vu1_table.cpp"
        table.write_text(combine(original.read_text(), table.read_text()))
        objects = []
        for cpp in sorted(stage.glob("vu1_*.cpp")):
            obj = cpp.with_suffix(".obj")
            sp.run([*cc, "-c", cpp, "-o", obj], check=True, env=env, cwd=build)
            objects.append(obj)
        link = [s for s in link if "out-implib" not in s]
        link[link.index("-o")+1] = stage/"offline.exe"
        i = link.index("libps2game.a")
        link[i:i] = objects
        sp.run(link, cwd=build, env=env, check=True)
        for file in build.glob("*.dll"):
            shutil.copyfile(file, dest/file.name)
        (stage/"offline.exe").replace(dest/"offline.exe")
    print("Private offline runner ready")


if __name__ == "__main__":
    main()
