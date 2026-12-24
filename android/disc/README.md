# Disc images on Android

`open.hpp` gives the runtime the player's disc from one file descriptor: an ISO as it is, or a CHD through
[libchdr](https://github.com/rtissera/libchdr) 0.3.0 (BSD 3-Clause, commit `93d8c239ff0d4e8d7722985992649fce12d2463b`, unchanged). The desktop versions of
both TOCA games use the same libchdr commit; its archive and checksum are in each game's `scripts/WindowsPreviewSources.psd1`.

- `chd.hpp`: the reader. CHD version 5 with 2,048-byte sectors, as `chdman createdvd` makes them, with any codec. An ISO packed with
  `chdman createcd` by mistake also works. Audio CDs, hard disks and CHDs that need a parent file are refused with a reason. It keeps the last 2 MB
  of unpacked data. The runtime announces a read when the simulated drive starts it; a worker then unpacks ahead. A damaged part gives a read error, never wrong data.
- `build.sh`: sourced by a game's `android/build.sh`; compiles libchdr as one file.
- `NOTICE`: licences of miniz, zstd and dr_flac inside libchdr. Every APK's notices include it.
- `test.cpp`, `test.sh`: host tests on small images with every codec: `bash test.sh LIBCHDR_DIR`. With `CHD ISO` as further arguments it compares
  a whole disc byte by byte and prints the speed.

```sh
chdman createdvd -i "game.iso" -o "game.chd"
```
