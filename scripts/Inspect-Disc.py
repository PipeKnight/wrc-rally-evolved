"""Identify a WRC: Rally Evolved DVD and select a runner by comparing its boot ELF."""

import argparse
import itertools
import json
import re
import struct
import sys
from pathlib import Path


RETAIL_SERIALS = frozenset({"SCES-53247", "SCES-53680"})
ARCHIVES = ("WRC/DATA/DVD.BIN", "WRC/DATA/DVD.DAT")


def read_file(image, entry, maximum):
    name, _, sector, length = entry
    if not 0 < length <= maximum:
        raise ValueError(f"{name} has an unexpected length.")
    image.file.seek(sector * 2048)
    data = image.file.read(length)
    if len(data) != length:
        raise ValueError(f"{name} is truncated.")
    return data


def inspect(image):
    files = {entry[0].upper(): entry for entry in image.files()}
    if "SYSTEM.CNF" not in files:
        raise ValueError("The DVD is missing SYSTEM.CNF.")
    config = read_file(image, files["SYSTEM.CNF"], 4096).decode("utf-8-sig")
    fields = {}
    for line in config.splitlines():
        key, separator, value = line.partition("=")
        if separator:
            fields.setdefault(key.strip().upper(), []).append(value.strip())

    boots = fields.get("BOOT2", [])
    boot = (re.fullmatch(r"cdrom0:[\\/]([A-Z]{4})_(\d{3})\.(\d{2})(?:;1)?", boots[0], re.I)
            if len(boots) == 1 else None)
    if not boot:
        raise ValueError("SYSTEM.CNF must name one PS2 boot executable in the DVD root.")
    prefix, high, low = boot.groups()
    prefix = prefix.upper()
    serial = f"{prefix}-{high}{low}"
    if serial not in RETAIL_SERIALS:
        raise ValueError(f"{serial} is not a recognized retail WRC: Rally Evolved serial.")
    program = f"{prefix}_{high}.{low}"

    for name in (program, *ARCHIVES):
        if name not in files:
            raise ValueError(f"The DVD is missing {name}.")
        _, _, sector, length = files[name]
        if length <= 0 or sector * 2048 + length > image.size:
            raise ValueError(f"{name} extends beyond the DVD image.")

    version = fields.get("VER", ["unknown"])[0]
    video = fields.get("VMODE", ["PAL"])[0].upper()
    if video not in {"PAL", "NTSC"}:
        raise ValueError(f"Unknown video mode {video!r}.")
    elf = read_file(image, files[program], 32 * 1024 * 1024)
    if len(elf) < 52 or elf[:7] != b"\x7fELF\x01\x01\x01" or struct.unpack_from("<HH", elf, 16) != (2, 8):
        raise ValueError(f"{program} is not a little-endian MIPS ELF executable.")

    return {
        "serial": serial,
        "program": program,
        "version": version,
        "video": video,
    }, elf


def runner_slot(backend, identity, elf):
    prefix = f"wrc-{identity['serial'].lower()}-"
    games = backend / "games"
    builds = backend / "build"
    for game in sorted(games.glob(f"{prefix}*")):
        # Existing numeric slots and older cache directories can both be reused.
        if not re.fullmatch(r"[a-z0-9-]+", game.name):
            continue
        cached = game / "disc" / identity["program"]
        if cached.is_file() and cached.stat().st_size == len(elf) and cached.read_bytes() == elf:
            return game.name

    for index in itertools.count(1):
        name = f"{prefix}{index:04d}"
        if not (games / name).exists() and not (builds / f"native-{name}").exists():
            return name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", type=Path)
    parser.add_argument("iso", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.backend.resolve() / "scripts"))
    from disc import Image

    try:
        backend = args.backend.resolve()
        image = Image(args.iso)
        with image.file:
            identity, elf = inspect(image)
        identity["runner_slot"] = runner_slot(backend, identity, elf)
        print(json.dumps(identity))
    except (OSError, ValueError, struct.error) as error:
        parser.exit(2, f"WRC disc inspection failed. {error}\n")


if __name__ == "__main__":
    main()
