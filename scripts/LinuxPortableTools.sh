#!/usr/bin/env bash
# Sourced by AppRun while it holds the setup lock.

host_linux_tools_available() {
    local tool
    [[ -n ${CXX:-} ]] || return 1
    for tool in cc cmake git ninja pkg-config python3 unzip; do
        command -v "$tool" >/dev/null || return 1
    done
    pkg-config --exists sdl2
}

# GNU tar includes names, modes, contents and symlink targets. Ignore changing
# timestamps, owner IDs and hard link layout. Fail on any read error.
linux_sdk_digest() (
    set -o pipefail
    export LC_ALL=C
    unset TAR_OPTIONS
    [[ -d $1 && ! -L $1 ]] || return 1
    tar --sort=name --format=gnu --numeric-owner --owner=0 --group=0 \
        --mtime=@0 --hard-dereference -C "$1" -cf - . | sha256sum | cut -d' ' -f1
)

linux_sdk_core() (
    cd -- "$1" || return 1
    [[ ! -L bin && -x bin/clang++ && -x bin/ld.lld && -x bin/pkg-config.bin &&
       -x bin/ninja && -x bin/cmake && -x bin/python3 && -x bin/git ]] || return 1
    # These entry points are byte-stable across install prefixes. Git, Python
    # and pkg-config contain the selected directory and use the full receipt.
    sha256sum --check --status <<'PINS'
dbdb326f7e001899d8fe01296f688ead9dae2a6c4bd980eaefc35ea5b2072f3e  bin/clang++
f2febeb33f1ec43684e533fff9db2c76af9141194eb0394c2875aff0f7863b8e  bin/ld.lld
44fa79e40567826b6a2fec508bfe83a6331b969a07cd1e89b23cecded8597720  bin/cmake
295d6db0235d00b2dd280f732e108568cc006a49918614db3f719d5a9d2d4ebf  bin/ninja
PINS
)

# CMake looks for its list of compilers with a search pattern below its own folder, and the libraries of the set for their build types in the same
# way. Square brackets have a meaning there, so in a folder such as "Games [PS2]" it would find neither. sed writes new files, the package cache
# keeps its own.
linux_sdk_brackets() {
    local module file search='${CMAKE_ROOT}/Modules/Compiler/*-' library='file(GLOB _cmake_config_files "${CMAKE_CURRENT_LIST_DIR}/'
    [[ $1 == *[][]* ]] || return 0
    for module in "$1"/share/cmake-*/Modules/CMakeCompilerIdDetection.cmake; do
        [[ -f $module ]] || return 1
        grep -qF -- "$search" "$module" || continue
        [[ ${2:-} == repair ]] || return 1
        sed -i -e 's|^function(compiler_id_detection .*|&\n  string(REGEX REPLACE "([][])" "[\\\\1]" compiler_module_root "${CMAKE_ROOT}")|' \
            -e 's|[$]{CMAKE_ROOT}/Modules/Compiler/[*]-|${compiler_module_root}/Modules/Compiler/*-|' "$module"
        grep -q '^  string(REGEX REPLACE .* compiler_module_root ' "$module" || return 1
    done
    for file in "$1"/lib/cmake/*/*.cmake; do
        [[ -f $file ]] && grep -qF -- "$library" "$file" || continue
        [[ ${2:-} == repair ]] || return 1
        sed -i 's|^file(GLOB _cmake_config_files "[$]{CMAKE_CURRENT_LIST_DIR}/|string(REGEX REPLACE "([][])" "[\\\\1]" _cmake_config_place "${CMAKE_CURRENT_LIST_DIR}")\nfile(GLOB _cmake_config_files "${_cmake_config_place}/|' "$file"
    done
}

linux_sdk_valid() {
    local actual
    [[ -f $tools_root/ready && ! -L $tools_root/ready && ! -L $sdk ]] || return 1
    linux_sdk_core "$sdk" && linux_sdk_brackets "$sdk" || return 1
    actual=$(linux_sdk_digest "$sdk") || return 1
    [[ $(<"$tools_root/ready") == "v2 $spec_hash $prefix_hash $actual" ]]
}

# Use a fresh package cache. A previous SDK may share modified files with
# micromamba's unpacked package cache. Reuse only independently verified archives.
install_linux_sdk() (
    set -euo pipefail
    local stage old= committed=0 line file rel src digest sum
    stage=$(mktemp -d "$tools_root/.install-XXXXXXXX")
    trap 'if [[ $committed == 0 && -n $old && -d $old/sdk ]]; then
              if [[ -e $sdk ]]; then mv -T -- "$sdk" "$old/failed-sdk"; fi
              mv -T -- "$old/sdk" "$sdk"
          fi
          if [[ $stage == "$tools_root"/.install-???????? && ! -L $stage ]]; then rm -rf -- "$stage"; fi' EXIT
    while IFS= read -r line || [[ -n $line ]]; do
        [[ $line == https://* ]] || continue
        rel="https/${line#https://}"
        rel=${rel%#*}
        # An installation that ended while the caches changed places left them in a folder of its own.
        for src in "$tools_root/packages/$rel" "$tools_root"/previous-????????/"packages/$rel"; do
            [[ ! -f $src || -L $src ]] || break
        done
        [[ -f $src && ! -L $src ]] || continue
        file="$stage/packages/$rel"
        mkdir -p -- "${file%/*}"
        cp --reflink=auto -- "$src" "$file"
        sum=$(sha256sum < "$file")
        if [[ ${sum%% *} != "${line##*#}" ]]; then unlink -- "$file"; fi
    done < "$spec"
    if [[ -e $sdk ]]; then
        old=$(mktemp -d "$tools_root/previous-XXXXXXXX")
        mv -T -- "$sdk" "$old/sdk"
    fi
    # The installer reads this variable as a YAML list, so the path stands in quotes. Without them square brackets and commas in it end the setup.
    MAMBA_ROOT_PREFIX="$stage/mamba" CONDA_PKGS_DIRS="'${stage//\'/\'\'}/packages'" \
        XDG_CACHE_HOME="$stage/cache" "$manager" --no-rc create --yes --no-pyc \
        --safety-checks enabled --extra-safety-checks -p "$sdk" --file "$spec"
    linux_sdk_core "$sdk" || exit 1
    linux_sdk_brackets "$sdk" repair || exit 1
    # The setup runs Python with -I, which ignores PYTHONDONTWRITEBYTECODE. Let it write its start-up
    # cache now, or the first run after the receipt changes the folder and --direct refuses to start.
    "$sdk/bin/python3" -I -c pass
    digest=$(linux_sdk_digest "$sdk")
    # Keep a reusable download cache. What it holds unpacked shares its files with the set beside it. The cache of an older set
    # would keep that set's files on the disk, so it goes with it, once every archive is in the new one.
    if [[ -d $tools_root/packages && ! -L $tools_root/packages ]] && linux_sdk_archives "$stage/packages"; then
        [[ -n $old ]] || old=$(mktemp -d "$tools_root/previous-XXXXXXXX")
        mv -T -- "$tools_root/packages" "$old/packages"
    fi
    if [[ ! -e $tools_root/packages && ! -L $tools_root/packages ]]; then
        mv -T -- "$stage/packages" "$tools_root/packages"
    fi
    # The receipt comes last: without it the next setup installs once more, with it only deleting is left to do.
    printf 'v2 %s %s %s\n' "$spec_hash" "$prefix_hash" "$digest" > "$stage/ready"
    mv -T -- "$stage/ready" "$tools_root/ready"
    committed=1
)

linux_sdk_archives() {
    local line rel
    while IFS= read -r line || [[ -n $line ]]; do
        [[ $line == https://* ]] || continue
        rel="https/${line#https://}"
        [[ -f $1/${rel%#*} ]] || return 1
    done < "$spec"
}

# Deletes the set that a new one replaced, and what an interrupted installation left. Only call this with a verified set in place.
# Only folders that install_linux_sdk or select_linux_tools made: their name, and nothing in them but what those two put there.
clear_old_linux_sdk() (
    shopt -s nullglob dotglob
    for folder in "$tools_root"/.install-???????? "$tools_root"/previous-????????; do
        name=${folder##*/}
        [[ -d $folder && ! -L $folder && -r $folder && $name =~ ^(previous|[.]install)-[A-Za-z0-9]{8}$ ]] || continue
        for entry in "$folder"/*; do
            [[ ! -L $entry ]] || continue 2
            case "$name/${entry##*/}" in
                previous-*/sdk | previous-*/failed-sdk | previous-*/packages | previous-*/wrappers) [[ -d $entry ]] || continue 2 ;;
                .install-*/packages | .install-*/mamba | .install-*/cache) [[ -d $entry ]] || continue 2 ;;
                .install-*/ready) [[ -f $entry ]] || continue 2 ;;
                *) continue 2 ;;
            esac
        done
        rm -rf -- "$folder" || :  # what stays goes at the next setup
    done
)

# Says how far the tools have come while install_linux_sdk (process $1) works: first the downloads, then the packages in place.
show_linux_sdk() {
    local count bytes=302227439 have=0 now done at said=
    count=$(grep -c '^https://' "$spec")
    while kill -0 "$1" 2>/dev/null; do
        # While files come and go, find complains; the next look is better.
        now=$(find "$tools_root"/.install-*/packages -type f \( -name '*.conda*' -o -name '*.tar.bz2*' \) -printf '%s\n' 2>/dev/null |
            awk '{ n += $1 } END { printf "%.0f", n }') || now=0
        if ((now > have)); then have=$now; fi
        if ((have > bytes)); then have=$bytes; fi
        done=$(find "$sdk/conda-meta" -name '*.json' 2>/dev/null | wc -l) || done=0
        if ((done > count)); then done=$count; fi
        if ((done)); then at="0.0$((6 + 3 * done / count)) Installing the build tools, $done of $count"
        else at="0.0$((1 + 4 * have / bytes)) Downloading the build tools, $((have / 1000000)) of $((bytes / 1000000)) MB"; fi
        if [[ $at != "$said" ]]; then said=$at; progress "${at%% *}" "${at#* }"; fi
        sleep 3
    done
}

select_linux_tools() {
    local spec package_key wrapper_key tools_root sdk manager log spec_hash prefix_hash
    spec="$support/linux-sdk.explicit"
    spec_hash=$(sha256sum < "$spec" | cut -d' ' -f1)
    [[ $spec_hash == a7ea2849bfd095b4a25325284b61c099595b786af9304a7ce6912371f45d32bc ]] ||
        fail 3 'The Linux tool list has changed. Restore the launcher package.'
    package_key=${spec_hash:0:16}
    tools_root="$setup/linux-tools-$package_key"
    sdk="$tools_root/sdk"
    prefix_hash=$(printf '%s' "$sdk" | sha256sum | cut -d' ' -f1)
    if [[ ${WRC_LINUX_TOOLS:-} != portable && ! -f $tools_root/ready ]] && host_linux_tools_available; then
        sdk_key=
        return
    fi
    [[ ! -L $tools_root && ! -L $sdk && ! -L $tools_root/ready ]] ||
        fail 3 'Refusing a linked portable Linux tool folder or receipt.'
    if ! linux_sdk_valid; then
        ((prepare)) || fail 3 'Linux tools are missing, outdated or damaged. Run --prepare to repair them.'
        mkdir -p -- "$tools_root"
        progress 0.01 'Preparing verified Linux build tools'
        manager="$tools_root/micromamba"
        local url='https://github.com/mamba-org/micromamba-releases/releases/download/2.9.0-0/micromamba-linux-64'
        local sha='366cd9cd8be14df1ab8ed50352a82111082a36686b2d389fdb79a92c3fafb3e3'
        local part
        if [[ ! -x $manager || -L $manager ]] || [[ $(sha256sum < "$manager") != "$sha  -" ]]; then
            part=$(mktemp "$tools_root/.manager-XXXXXXXX")
            curl -fLSs --retry 2 --output "$part" "$url" ||
                fail 3 'Unable to download the Linux tool installer. Check your connection and retry setup.'
            [[ $(sha256sum < "$part") == "$sha  -" ]] ||
                fail 3 'The Linux tool installer did not match its published checksum.'
            chmod 755 -- "$part"
            mv -fT -- "$part" "$manager"
        fi
        log="$data/logs/linux-tools.log"
        # Run in a separate errexit context. Bash disables errexit throughout
        # a function invoked as an if-condition.
        local status=0
        install_linux_sdk > "$log" 2>&1 &
        local worker=$!
        show_linux_sdk "$worker" || true
        wait "$worker" || status=$?
        if ((status)); then
            tail -n 8 -- "$log" >&2
            fail 3 'Unable to verify or install the Linux build tools. See logs/linux-tools.log.'
        fi
    fi
    wrapper_key=$(sha256sum < "$support/LinuxCompiler.sh" | cut -c1-16)
    sdk_key="$package_key-$wrapper_key"
    # The set has ar and its like under a longer name only, which CMake does not look for.
    # Systems without binutils would end with CMAKE_AR-NOTFOUND.
    local wrappers="$tools_root/bin-$wrapper_key" long=x86_64-conda-linux-gnu- fresh name
    [[ ! -L $wrappers ]] || fail 3 'Refusing a linked compiler wrapper directory.'
    if [[ ! -x $wrappers/clang++ || -L $wrappers/clang++ ||
          $(readlink -- "$wrappers/clang") != clang++ || $(readlink -- "$wrappers/pkg-config") != clang++ ||
          $(readlink -- "$wrappers/ar") != "../sdk/bin/${long}ar" ]] ||
          ! cmp -s -- "$support/LinuxCompiler.sh" "$wrappers/clang++"; then
        fresh=$(mktemp -d "$tools_root/.wrappers-XXXXXXXX")
        install -m 755 -- "$support/LinuxCompiler.sh" "$fresh/clang++"
        ln -s -- clang++ "$fresh/clang"
        ln -s -- clang++ "$fresh/pkg-config"
        for name in ar ranlib nm strip objcopy objdump readelf; do
            ln -s -- "../sdk/bin/$long$name" "$fresh/$name"
        done
        if [[ -e $wrappers ]]; then mv -T -- "$wrappers" "$(mktemp -d "$tools_root/previous-XXXXXXXX")/wrappers"; fi
        mv -T -- "$fresh" "$wrappers"
    fi
    if ((prepare)); then clear_old_linux_sdk; fi
    export PYTHONDONTWRITEBYTECODE=1
    export PATH="$wrappers:$sdk/bin:$PATH"
    export WRC_SDK="$sdk" CC="$wrappers/clang" CXX="$wrappers/clang++"
    export CMAKE_PREFIX_PATH="$sdk${CMAKE_PREFIX_PATH:+:$CMAKE_PREFIX_PATH}"
}
