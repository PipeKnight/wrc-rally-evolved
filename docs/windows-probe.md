# Windows 11 probe

## Disc matrix

| Disc | Setup | Native run |
| --- | --- | --- |
| `SCES-53247` v2.00, PAL | ISO inspection and Windows x64 build passed | Reached language selection and entered characters on the profile screen with scripted controller input and software rendering. |
| `SCES-53247` v1.01, PAL | ISO inspection selected the same Windows runner by exact ELF comparison | Reached language selection and entered characters on the profile screen with scripted controller input on Direct3D 12. |
| `SCES-53680`, French retail edition | Inspector accepts the retail serial | Requires a complete image for a real test. |

The ZIP and 7z each contained the same 3,691,479,040-byte v2.00 ISO. The separately supplied v1.01 ISO is 3,670,540,288 bytes. Both European discs have the same boot ELF and a 57-file directory listing. `SYSTEM.CNF`, the `DVD.BIN` index and the length of the `DVD.DAT` archive differ. Each launch keeps using the selected disc for assets. Four synthetic tests cover cache reuse across revisions, separate slots for different code of the same size, incomplete builds and reuse of previously prepared runners by exact ELF comparison.

## Baseline with ps2-native-recomp v0.0.5

The pinned backend translated the disc's boot ELF to one C++ unit. The entry point is in the packed loader at `0x00642848`, and the first load segment declares an empty executable region starting at `0x00100000`. The loader populated that region during startup. The runtime first compiled the newly loaded code at `0x00100008` on frame 22 and compiled additional code windows as the game initialized.

On the RTX 4070, the Windows x64 runner opened a Direct3D 12 window and ran 4,600 PAL guest frames. The disc was read and the game initialized its IOP and GS. The renderer reported only 17 primitives and produced no menu capture. The run stopped at the requested frame limit. See the local log under `local/qa/boot-001/logs/`.

A headless run with the software renderer and IOP tracing read the game's packed data, including interface resources and localization, and reached a controller RPC. The last observed RPC was sent to the IOP endpoint at `0x0004477C` and returned. That finding locates current startup activity but does not establish a cause for the blank window. The trace is under `local/qa/software-002/`.

A second windowed run used the software renderer, reused the translated code cache and started with an isolated memory card path. It reported the same 17 primitives and 302 SIF call commands before reaching the 1,350-frame limit. No frame or memory card was created. The title screen has not been reached with either renderer.

The v1.01 run also reached its 1,350-frame limit with 17 GS primitives. A short software run with the fast-forwarding of wait loops disabled reached 850 frames and reported the same GS primitive count. Both v1.01 runs ended with the main thread around the same SIF wait path seen in v2.00.

## GIF path status

The newer backend snapshot reported an unfinished VIF1 interrupt handler on both discs. The handler started GIF channel 2 in chain mode, then waited for `GIF_STAT.OPH` and `GIF_STAT.APATH`. The runtime consumed the DMA payload synchronously and never exposed the path ownership bits. The [PCSX2 GIF implementation](https://github.com/PCSX2/pcsx2/blob/master/pcsx2/Gif_Unit.h) provides a reference for when those bits are asserted.

The local backend patch exposes Path 3 ownership for an estimated duration when an unmasked transfer submits data. After the patch, v2.00 drew 249,495 GS primitives in a 2,000-frame software run and reached language selection. The v1.01 Direct3D 12 run reached the same screen and handled scripted controller input through the profile name screen in 3,050 frames. A v2.00 software run with a formatted scratch card and scripted input also reached the profile name screen. Runtime logs and captures are local under `local/qa/snapshot-005/`.

Both revisions logged a failed IOP allocation after loading the sound modules and continued into the user interface. The v2.00 software capture showed vertical streaking in the intro video. In a 3,930-frame follow-up, the profile keyboard responded to direction buttons and character selection, but profile confirmation and entry into a stage were not verified. Video playback, audio, special stages and save reload remain open.
