"""The build tools that the Linux package brings along: still accepted after the setup has used them?"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parent

# Stands in for micromamba: a small tool folder around the Python of this computer, with the start-up
# file of setuptools that makes Python write a cache in the real set.
MANAGER = """#!/bin/bash
while (($#)); do [[ $1 != -p ]] || sdk=$2; shift; done
site=$sdk/lib/python{version}/site-packages
[[ $CONDA_PKGS_DIRS == "'"*"'" ]] || {{ echo "the real one reads this as a YAML list: $CONDA_PKGS_DIRS"; exit 1; }}
packages=${{CONDA_PKGS_DIRS:1:-1}}
mkdir -p "$sdk/bin" "$site/_distutils_hack" "$packages" "$sdk/share/cmake-3.31/Modules"
printf '%s\\n' 'function(compiler_id_detection outvar lang)' '"${{CMAKE_ROOT}}/Modules/Compiler/*-"' > "$sdk/share/cmake-3.31/Modules/CMakeCompilerIdDetection.cmake"
ln -s "{python}" "$sdk/bin/python3"
printf "home = {home}\\ninclude-system-site-packages = false\\n" > "$sdk/pyvenv.cfg"
echo "x = 1" > "$site/_distutils_hack/__init__.py"
echo "import _distutils_hack" > "$site/distutils-precedence.pth"
"""


@unittest.skipUnless(sys.platform.startswith("linux"), "the tools of the Linux package")
class LinuxToolsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "set up [1]"
        self.root.mkdir()

    def bash(self, script):
        # As in AppRun. Only the checksums of the four real programs are left out.
        start = """set -euo pipefail
source "$1/LinuxPortableTools.sh"; support=$1 setup=$2
linux_sdk_core() { :; }; fail() { shift; echo "$*"; exit 3; }; progress() { :; }
"""
        run = subprocess.run(["bash", "-c", start + script, "bash", SCRIPTS, self.root], capture_output=True, text=True,
                             env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        return run.stdout.split("\n")[:-1]

    def test_says_how_far_the_downloads_and_the_packages_are(self):
        said = self.bash("""
spec=$support/linux-sdk.explicit tools_root=$setup/tools sdk=$setup/tools/sdk
mkdir -p "$tools_root/.install-12345678/packages/https"
progress() { printf '%s|%s\\n' "$1" "$2"; }
truncate -s 151113720 "$tools_root/.install-12345678/packages/https/a.conda.part"
sleep 4 & worker=$!
(sleep 2; mkdir -p "$sdk/conda-meta"; touch "$sdk/conda-meta/a.json") &
show_linux_sdk "$worker"; wait
""")
        self.assertEqual(said[0], "0.03|Downloading the build tools, 151 of 302 MB")
        self.assertRegex(said[1], r"^0\.06\|Installing the build tools, 1 of \d+$")

    def test_accepted_at_every_start_after_the_setup(self):
        manager = self.root / "manager"
        base = Path(sys.executable).resolve()
        manager.write_text(MANAGER.format(version="%d.%d" % sys.version_info[:2], python=base, home=base.parent))
        manager.chmod(0o755)
        said = self.bash("""
spec=$support/linux-sdk.explicit manager=$setup/manager tools_root=$setup/tools sdk=$setup/tools/sdk spec_hash=a prefix_hash=b
mkdir "$tools_root"
state() { if linux_sdk_valid; then echo accepted; else echo refused; fi; }
use() { "$sdk/bin/python3" -X utf8 -I -c "import _distutils_hack; print(_distutils_hack.__file__)"; }
install_linux_sdk; use; state; use; state
# v0.2.26 and v0.2.27 left a folder like this one. The next setup has to repair it.
touch "$sdk/changed later"; state
install_linux_sdk; use; state; use; state
""")
        self.assertEqual([line for line in said if "/" not in line], ["accepted"] * 2 + ["refused"] + ["accepted"] * 2)
        self.assertEqual(sum(str(self.root) in line for line in said), 4)  # Python did read the start-up file

    def test_brackets_in_the_folder(self):
        """tools of the version before, whose CMake does not know a compiler there, are repaired by the next setup"""
        said = self.bash("""
for folder in "$setup/plain" "$setup/new [2]"; do
    mkdir -p "$folder/share/cmake-3.31/Modules"; file=$folder/share/cmake-3.31/Modules/CMakeCompilerIdDetection.cmake
    printf '%s\\n' 'function(compiler_id_detection outvar lang)' '  file(GLOB a "${CMAKE_ROOT}/Modules/Compiler/*-DetermineCompiler.cmake")' > "$file"
    ln "$file" "$folder/cached"
    mkdir -p "$folder/lib/cmake/SDL2"; echo 'file(GLOB _cmake_config_files "${CMAKE_CURRENT_LIST_DIR}/SDL2Targets-*.cmake")' > "$folder/lib/cmake/SDL2/SDL2Targets.cmake"
done
setup=/tools; linux_sdk_brackets "$2/new [2]" || echo refused
linux_sdk_brackets "$2/new [2]" repair; linux_sdk_brackets "$2/new [2]" && echo accepted
cat "$2/new [2]"/share/cmake-3.31/Modules/* "$2/new [2]"/lib/cmake/SDL2/*; grep -c compiler_module_root "$2/new [2]/cached" || :
""")
        self.assertEqual(said, ["refused", "accepted", "function(compiler_id_detection outvar lang)",
                                '  string(REGEX REPLACE "([][])" "[\\\\1]" compiler_module_root "${CMAKE_ROOT}")',
                                '  file(GLOB a "${compiler_module_root}/Modules/Compiler/*-DetermineCompiler.cmake")',
                                'string(REGEX REPLACE "([][])" "[\\\\1]" _cmake_config_place "${CMAKE_CURRENT_LIST_DIR}")',
                                'file(GLOB _cmake_config_files "${_cmake_config_place}/SDL2Targets-*.cmake")', "0"])

    def test_names_without_binutils(self):
        said = self.bash("""
linux_sdk_valid() { :; }
export WRC_LINUX_TOOLS=portable; prepare=0
mkdir "$setup/linux-tools-$(sha256sum < "$support/linux-sdk.explicit" | cut -c1-16)"
( select_linux_tools )
folder=$(echo "$setup"/linux-tools-*/bin-*)
rm "$folder"/{ar,ranlib,nm,strip,objcopy,objdump,readelf}  # as v0.2.27 made it
( select_linux_tools )
for name in ar ranlib nm strip objcopy objdump readelf; do readlink "$folder/$name"; done
""")
        names = "ar ranlib nm strip objcopy objdump readelf".split()
        self.assertEqual(said[-7:], ["../sdk/bin/x86_64-conda-linux-gnu-" + name for name in names])


if __name__ == "__main__":
    unittest.main()
