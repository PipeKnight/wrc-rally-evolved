# Windows 11 probe

## Disc matrix

| Disc | Setup | Native run |
| --- | --- | --- |
| `SCES-53247` v2.00, PAL | ISO inspection and Windows x64 build passed | Original boot code ran and unpacked live code. Menu and racing are still under investigation. |
| `SCES-53247` v1.01, PAL | Inspector accepts the retail serial and reads the revision from the disc | Requires a complete image for a real test. |
| `SCES-53680`, French retail edition | Inspector accepts the retail serial | Requires a complete image for a real test. |

The supplied ZIP and 7z each contained the same 3,691,479,040-byte ISO. Their extracted data matched byte for byte by streaming SHA-256. That comparison was used to count test inputs and avoid a duplicate ISO. The launcher does not use a whole-disc hash to accept an image or choose a build. A synthetic inspection test exercised both retail IDs, independent revision metadata, changed ELF cache keys, rejection of an unrelated game and rejection of missing archive entries.

## First native boot

The pinned backend translated the disc's boot ELF to one C++ unit. The entry point is in the packed loader at `0x00642848`, and the first load segment declares an empty executable region starting at `0x00100000`. The loader populated that region during startup. The runtime first compiled the newly loaded code at `0x00100008` on frame 22 and compiled additional code windows as the game initialized.

On the RTX 4070, the Windows x64 runner opened a Direct3D 12 window and ran 4,600 PAL guest frames. The disc was read and the game initialized its IOP and GS. The renderer reported only 17 primitives and produced no menu capture. The run stopped at the requested frame limit. See the local log under `local/qa/boot-001/logs/`.

A headless run with the software renderer and IOP tracing read the game's packed data, including interface resources and localization, and reached a controller RPC. The last observed RPC was sent to the IOP endpoint at `0x0004477C` and returned. That finding locates current startup activity but does not establish a cause for the blank window. The trace is under `local/qa/software-002/`.

A second windowed run used the software renderer, reused the translated code cache and started with an isolated memory card path. It reported the same 17 primitives and 302 SIF call commands before reaching the 1,350-frame limit. No frame or memory card was created. The title screen has not been reached with either renderer.
