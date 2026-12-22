# WRC: Rally Evolved project rules

For WSL builds, sync sources and generated inputs into a project workspace under `$HOME` (e.g. `rsync -a`). Configure, build and test there, with build directories, intermediates and Cargo `--target-dir` on the native Linux filesystem. Avoid `/mnt/c` paths, including symlinks and cached paths. Copy only verified final artifacts back to C:. Remove obsolete WSL build directories after checking for active use and unique data.

Write all documentation, code comments and release notes in English. Use PipeKnight <34810566+PipeKnight@users.noreply.github.com> as both author and committer for automated commits.

Read the player's disc locally. Keep original discs, extracted game assets, translated game code, memory cards and test captures out of Git and public packages. Keep generated files under the ignored local directory. Reuse prepared builds and remove temporary copies that serve no further purpose.

Identify the game's discs through their boot configuration, executable and data layout. Use byte-for-byte ELF comparison when choosing a cached runner. Accept new revisions without requiring game file checksums. Only list an edition as verified once it has run.

Follow the [project guidance for recomp launchers](https://www.reddit.com/r/decomps/comments/1xyz4xo/an_open_letter_to_recompdecomp_devs_can_we_agree/). Provide a portable entry point, stable CLI settings and clear disc requirements. Keep player data local and preserve saves and settings across updates. For distribution, prepare a portable Windows executable and, when supported, matching Linux AppImage and tar.gz packages. Document tested and pending platforms and use controls, audio, stage completion and save reload as acceptance checks before describing a release as playable.
