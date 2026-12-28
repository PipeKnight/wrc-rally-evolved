"""Verify exactly the packaged files, not just the intermediate library."""
from pathlib import Path
import re
import struct
import subprocess
import sys
import zipfile


def verify(apk, abi, flavor, renderer="", vectors=""):
    lib = f"lib/{abi}/libdriver.so"
    with zipfile.ZipFile(apk) as z:
        expected = {"AndroidManifest.xml", "assets/NOTICE.txt", "assets/card.bin", "classes.dex", "resources.arsc",
                    "res/mipmap-nodpi-v4/driver.png", lib}
        names = z.namelist()
        if len(set(names)) != len(names) or set(names) != expected or z.testzip():
            raise ValueError(f"Unexpected APK contents: {names}")
        for name, source in [(lib, "libdriver.so"), ("classes.dex", "dex/classes.dex"),
                             ("assets/NOTICE.txt", "assets/NOTICE.txt"), ("assets/card.bin", "assets/card.bin"),
                             ("res/mipmap-nodpi-v4/driver.png", "res/mipmap-nodpi/driver.png")]:
            if z.read(name) != Path(source).read_bytes():
                raise ValueError(f"Packaged content differs: {name}")
        if z.getinfo(lib).compress_type != zipfile.ZIP_STORED:
            raise ValueError("Native library must be uncompressed")
        elf = z.read(lib)
    if elf[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<HH", elf, 16) != (3, {"arm64-v8a": 183, "x86_64": 62}[abi]):
        raise ValueError("Expected an Android 64-bit shared object")
    offset, = struct.unpack_from("<Q", elf, 32)
    stride, count = struct.unpack_from("<HH", elf, 54)
    loads = [struct.unpack_from("<IIQQQQQQ", elf, offset + i * stride) for i in range(count)]
    loads = [h for h in loads if h[0] == 1]
    if not loads or any(h[7] < 16384 or (h[2] - h[3]) % 16384 for h in loads):
        raise ValueError("ELF LOAD segments must support 16 KiB pages")
    symbols = subprocess.check_output(["llvm-nm", "-D", "--defined-only", "libdriver.so"], text=True)
    methods = set(re.findall(r"Java_org_pipeknight_mobile_Driver_(\w+)", symbols))
    touch = set(re.findall(r"Java_org_pipeknight_mobile_TouchView_(\w+)", symbols))
    if methods != {"boot", "screen", "state", "input", "note"} or touch != {"configure", "area", "event", "tilt", "widgets"}:
        raise ValueError(f"Unexpected JNI entry points: {methods} {touch}")
    translated = "register_generated_code" in symbols
    if translated != (flavor in ("personal", "bench", "release")):
        raise ValueError("Wrong translation mode")
    if ("ordered_draw" in symbols) != (renderer == "ordered"):
        raise ValueError("Wrong Vulkan renderer")
    if renderer == "ordered" and "_ZN10frame_drop9configureEj" not in symbols:
        raise ValueError("The options for leaving out pictures do not reach the renderer")
    if vectors:
        if not translated or not renderer or vectors not in symbols:
            raise ValueError("Missing or incompatible offline VU table")
    # The unmodified runtime exports a weak, empty register_generated_vu hook.
    elif re.search(r" [Tt] \S*register_(?:mobile|leaf|generated)_vu", symbols):
        raise ValueError("Unexpected offline VU table")
    print(f"Renderer: {renderer or 'standard'}, offline VU: {vectors or 'none'}")
    print(f"Verified {abi} {flavor}: {len(loads)} LOAD segments, {len(methods | touch)} JNI entry points")


if __name__ == "__main__":
    verify(*sys.argv[1:])
