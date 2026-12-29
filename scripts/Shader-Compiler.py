"""Put Microsoft's shader compiler (DXC) beside the Windows runner.

With Direct3D 12 the game compiles its shaders at every start. DXC needs a few seconds for that, the old compiler of Windows (FXC) up to minutes. So
without DXC the game uses Vulkan. The first build downloads DXC, and goes on without it when the download fails. This step tries again:
the setup calls it, and a normal start does so in the background while the game runs. Nothing here may stop the setup or the game.
The files stay on this computer: Microsoft's terms (LICENSE-MS.txt, kept with them) let everybody install them, passing them on has conditions."""

import argparse
import hashlib
import io
import os
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

NAME = "dxc_2026_09_29.zip"  # the same file as in the sources' scripts/fetch_dxc.sh
URL = "https://github.com/microsoft/DirectXShaderCompiler/releases/download/v1.9.2609/" + NAME
SHA256 = "ad31b1fc8443175d204f77a611fdb3ef2ec42759bdc2f1167368de24a4a7e7f1"
LIBRARIES = ("dxil.dll", "dxcompiler.dll")
MISSING = ("Microsoft's shader compiler (DXC) could not be downloaded. The game uses Vulkan until it is there. "
           "It is tried again while you play, and by the next setup.")


def complete(folder):
    """The game takes DXC only when both libraries are there."""
    return all((folder / name).is_file() and (folder / name).stat().st_size for name in LIBRARIES)


def write(target, data):
    """Never a half-written library under its own name."""
    partial = target.with_name(target.name + ".partial")
    partial.write_bytes(data)
    partial.replace(target)


def download(limit):
    end = time.monotonic() + limit
    data = bytearray()
    with urllib.request.urlopen(URL, timeout=30) as answer:
        while block := answer.read(1 << 16):
            data += block
            if time.monotonic() > end:
                raise TimeoutError("the download took too long")
    return bytes(data)


def archive(backend, limit):
    """A file that the player saved by hand counts as well, as in the sources' own scripts."""
    saved = backend / "downloads" / NAME
    data = saved.read_bytes() if saved.is_file() else b""
    if hashlib.sha256(data).hexdigest() != SHA256:
        data = download(limit)
        if hashlib.sha256(data).hexdigest() != SHA256:
            raise ValueError("the downloaded file is not the expected one")
    return data


def provide(backend, runner, limit=600):
    """Both libraries beside the runner. An OSError, ValueError or zipfile.BadZipFile when that is not possible now."""
    if complete(runner.parent):
        return
    stored = backend / "third_party" / "dxc"
    if not complete(stored):
        files = {}
        with zipfile.ZipFile(io.BytesIO(archive(backend, limit))) as package:
            for entry in package.namelist():
                path = entry.replace("\\", "/")
                name = path.rpartition("/")[2]
                if path in ("bin/x64/dxcompiler.dll", "bin/x64/dxil.dll") or ("/" not in path and name.startswith(("LICENSE", "LICENCE"))):
                    files[name] = package.read(entry)
        if not set(LIBRARIES) <= set(files):
            raise ValueError("the downloaded file has no libraries")
        stored.mkdir(parents=True, exist_ok=True)
        for name in sorted(files, key=LIBRARIES.count):  # the licence first
            write(stored / name, files[name])
    for name in LIBRARIES:
        write(runner.parent / name, (stored / name).read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", required=True, type=Path)
    parser.add_argument("--runner", required=True, type=Path)
    args = parser.parse_args()
    if complete(args.runner.parent):
        return 0
    print("Adding Microsoft's shader compiler", flush=True)
    try:
        provide(args.backend, args.runner)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        print(f"{MISSING} ({type(error).__name__})", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
