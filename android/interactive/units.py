#!/usr/bin/env python3
"""The engine files that a build has to compile from the patched folder: those a patch changed and those that include a header it changed or added.
Everything else may come from the standard runtime, which is built from the unpatched engine.
usage: units.py ENGINE/runtime PATCHED/runtime [COMPILED.cpp ...]    prints the files that COMPILED lacks, one a line; exit 0
       units.py --check ENGINE/runtime PATCHED/runtime COMPILED...   the same, but exit 1 if there is one
       units.py --check-changed ...                                  exit 1 only for a file that a patch changed, name the rest"""
import pathlib
import re
import sys

INCLUDE = re.compile(r'^[ \t]*#[ \t]*include[ \t]*["<]([^">]+)[">]', re.M)


def needed(engine, patched):
    files = {p.relative_to(patched).as_posix(): p.read_bytes() for d in ("src", "include") for p in (patched / d).rglob("*") if p.suffix in (".cpp", ".hpp", ".h", ".inc")}
    changed = {n for n, data in files.items() if not (engine / n).is_file() or (engine / n).read_bytes() != data}
    by_end = {}
    for name in files:
        parts = name.split("/")
        for i in range(len(parts)):
            by_end.setdefault("/".join(parts[i:]), []).append(name)
    includes = {}
    for name, data in files.items():
        hit = set()
        for text in INCLUDE.findall(data.decode("utf-8", "replace")):
            while text.startswith("../"):
                text = text[3:]
            hit.update(by_end.get(text, ()))     # every file with that name: too many rather than too few
        includes[name] = hit
    reached = {}

    def reasons(name, seen):
        if name in reached:
            return reached[name]
        out = {name} if name in changed else set()
        for other in includes[name] - seen:
            out |= reasons(other, seen | {other})
        if len(seen) == 1:
            reached[name] = out
        return out

    return {name: reasons(name, {name}) for name in files if name.endswith(".cpp") and reasons(name, {name})}


def main(argv):
    check = argv[0] if argv[:1] and argv[0].startswith("--check") else ""
    engine, patched, *compiled = argv[1:] if check else argv
    patched = pathlib.Path(patched).resolve()
    for folder in pathlib.Path(engine), patched:
        if not (folder / "src").is_dir():
            sys.exit(f"units.py: no engine in {folder}")
    # The build scripts keep gs.cpp and gpu.cpp once more beside the patched folder, so names count, not paths.
    have = {pathlib.PurePath(c).name for c in compiled}
    missing = {n: why for n, why in needed(pathlib.Path(engine), patched).items() if pathlib.PurePath(n).name not in have}
    for name, why in sorted(missing.items()):
        print(patched / name)
        print(f"{name}: " + ("changed by a patch" if name in why else "includes " + ", ".join(sorted(why))), file=sys.stderr)
    if not check:
        return 0
    return int(any(check == "--check" or name in why for name, why in missing.items()))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
