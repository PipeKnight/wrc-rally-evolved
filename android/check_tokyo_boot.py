"""Use the staged C++ runtime, independent of the four Python importers."""
from pathlib import Path
import subprocess
import tempfile

from tokyo import REPOS,image_type,installed,select


def main():
    here=Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(dir=".") as name:
        work=Path(name).resolve()
        binary=work/"selector"
        subprocess.run(["g++","-std=c++20","-O2","-ffunction-sections","-fdata-sections","-Wl,--gc-sections",
                        "-Iengine/runtime/include","-Iengine/runtime/src",here/"check_tokyo_boot.cpp",
                        "engine/runtime/src/disc.cpp","engine/runtime/src/os.cpp","-o",binary],check=True)
        cores={g:select(g,*installed(g)) for g in REPOS}
        for game,c in cores.items():
            info=c.metadata
            image=image_type(c.runner.parents[2])(c.disc)
            with image.file:
                row,=[r for r in image.files() if r[0].upper()==info["boot"]]
                image.file.seek(2048*row[2])
                (work/"loader").write_bytes(image.file.read(row[3]))
            subprocess.run([binary,info["boot"],info["identity"]["program"],*info["archives"],
                            c.executable,work/"loader",c.disc,*[o.disc for g,o in cores.items() if g!=game]],check=True)


if __name__=="__main__": main()
