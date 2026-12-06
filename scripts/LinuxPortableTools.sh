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

select_linux_tools() {
    local spec package_key wrapper_key tools_root sdk manager log
    spec="$support/linux-sdk.explicit"
    package_key=$(sha256sum < "$spec" | cut -c1-16)
    tools_root="$setup/linux-tools-$package_key"
    sdk="$tools_root/sdk"
    if [[ ${WRC_LINUX_TOOLS:-} != portable && ! -f $tools_root/ready ]] && host_linux_tools_available; then
        sdk_key=
        return
    fi

    if [[ ! -f $tools_root/ready ]]; then
        ((prepare)) || fail 3 'Run --prepare to download the portable Linux build tools and prepare this disc.'
        command -v curl >/dev/null || fail 3 'The portable Linux setup needs curl to download its build tools.'
        mkdir -p -- "$tools_root"
        progress 0.1 'Downloading the pinned Linux build tools'
        manager="$tools_root/micromamba"
        local url='https://github.com/mamba-org/micromamba-releases/releases/download/2.9.0-0/micromamba-linux-64'
        local sha='366cd9cd8be14df1ab8ed50352a82111082a36686b2d389fdb79a92c3fafb3e3'
        if [[ ! -x $manager ]]; then
            curl -fLSs --retry 2 --output "$manager.part" "$url" ||
                fail 3 'Unable to download the Linux tool installer. Check your connection and retry setup.'
            printf '%s  %s\n' "$sha" "$manager.part" | sha256sum --check --status ||
                fail 3 'The Linux tool installer did not match its published checksum.'
            chmod +x -- "$manager.part"
            mv -f -- "$manager.part" "$manager"
        fi
        printf '%s  %s\n' "$sha" "$manager" | sha256sum --check --status ||
            fail 3 'The cached Linux tool installer did not match its published checksum.'
        log="$data/logs/linux-tools.log"
        if ! MAMBA_ROOT_PREFIX="$tools_root/mamba" CONDA_PKGS_DIRS="$tools_root/packages" \
            XDG_CACHE_HOME="$tools_root/cache" "$manager" --no-rc create --yes -p "$sdk" --file "$spec" > "$log" 2>&1; then
            tail -n 8 -- "$log" >&2
            fail 3 'Unable to install the pinned Linux build tools. See logs/linux-tools.log.'
        fi
        [[ -x $sdk/bin/clang++ && -x $sdk/bin/ld.lld && -x $sdk/bin/pkg-config.bin ]] ||
            fail 3 'The Linux build tool installation is incomplete.'
        : > "$tools_root/ready"
    fi

    wrapper_key=$(sha256sum < "$support/LinuxCompiler.sh" | cut -c1-16)
    sdk_key="$package_key-$wrapper_key"
    local wrappers="$tools_root/bin-$wrapper_key"
    if [[ ! -x $wrappers/clang++ || ! -x $wrappers/clang || ! -x $wrappers/pkg-config ]]; then
        mkdir -p -- "$wrappers"
        install -m 755 -- "$support/LinuxCompiler.sh" "$wrappers/clang++"
        ln -sf -- clang++ "$wrappers/clang"
        ln -sf -- clang++ "$wrappers/pkg-config"
    fi
    export PATH="$wrappers:$sdk/bin:$PATH"
    export WRC_SDK="$sdk" CC="$wrappers/clang" CXX="$wrappers/clang++"
    export CMAKE_PREFIX_PATH="$sdk${CMAKE_PREFIX_PATH:+:$CMAKE_PREFIX_PATH}"
}
