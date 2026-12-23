"""Exercise the actual staged SS1 cache and retry path with an independent mock GPU buffer."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from profile_frontend import once
import wrc_upload


def build():
    def gpu(engine):
        return Path(engine+"/runtime/src/gs/gpu/gpu.cpp").read_text()
    code=wrc_upload.gpu(gpu("engine-wrc"))
    other=gpu("engine")
    if wrc_upload.OVERLAP not in other:
        raise ValueError("review common upload policy")
    cache=code[code.index("constexpr std::uint32_t kCacheWords"):code.index("std::uint32_t arena_append(")]
    # Keep production entry sizes. A small ring forces many wraps, partial
    # evictions and blocked retries without allocating large random textures.
    cache=once(cache,"kCacheWords = 4u << 20;","kCacheWords = 2048;")
    start=code.index("std::uint64_t queue_upload(")
    logic=code[code.index("    std::uint32_t offset = 0, source = 0;",start):
               code.index("    const std::uint32_t rec[11]",start)]
    return cache,logic


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--resource-dir",type=Path)
    args=p.parse_args()
    src=Path(__file__).parent.resolve()
    resources=["-resource-dir",args.resource_dir] if args.resource_dir else []
    with tempfile.TemporaryDirectory(dir=".") as name:
        folder=Path(name).resolve()
        cache,logic=build()
        (folder/"cache.inc").write_text(cache)
        (folder/"upload.inc").write_text(logic)
        exe=folder/"ring"
        subprocess.run(["clang++-18",*resources,"-std=c++20","-O2","-fsanitize=undefined,address",
                        "-fno-sanitize-recover=all","-I"+str(folder),"-I"+str(src),
                        src/"check_wrc_upload.cpp","-o",exe],check=True)
        for arm in (0,1):
            subprocess.run([exe,str(arm)],check=True)
