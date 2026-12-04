# WRC: Rally Evolved Recomp

This project builds a native runner for the PlayStation 2 game WRC: Rally Evolved from the user's own DVD image. It uses a pinned [ps2-native-recomp snapshot](https://github.com/exoteric33/ps2-native-recomp/tree/157e1781de61c1b338986a8f6350024838c048f1) to translate the boot ELF into C++ and provide the PS2 runtime.

Both tested European revisions start Finland SS1 on Windows 11 and reload a previously created profile from a PS2 memory card image. Stage completion and result reload are still under investigation.

## Windows bring-up

Use Windows x64, PowerShell and Git. The script downloads the pinned backend and a portable toolchain into the project's ignored local directory. Extract the ISO from its archive first. The same script inspects the image, builds the native runner and starts it.

```powershell
.\scripts\Run-Windows.ps1 -Disc 'C:\Discs\WRC Rally Evolved.iso' -Mode Inspect
.\scripts\Run-Windows.ps1 -Disc 'C:\Discs\WRC Rally Evolved.iso'
```

Use `-Mode Prepare` to build without opening the game. The disc stays in its original location. By default, saves and settings go under `local/player/`. Set `-DataDirectory` to use another directory.

The runner starts with English as the emulated console language so the initial menus show their labels. Choose the game language on the game's language screen.

## Disc compatibility

The probe reads `SYSTEM.CNF`, checks that the boot executable is a PS2 ELF and checks the `WRC/DATA/DVD.BIN` and `WRC/DATA/DVD.DAT` entries. It recognizes the documented retail IDs `SCES-53247` and `SCES-53680`. It reuses a runner when the ELF matches byte for byte and creates a new cache slot for changed code. The running game always reads the selected image. No disc or executable checksum is needed.

Retail Original and Platinum discs can share `SCES-53247` while having different revision metadata. Identification of an edition and successful native gameplay are separate checks. See the [verification record](docs/windows-probe.md) and [disc list](https://wiki.pcsx2.net/index.php?title=WRC%3A_Rally_Evolved).

Keep disc images, extracted files, generated code, runners, saves, and test captures local.
