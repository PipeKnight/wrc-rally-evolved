# Measuring slow stages on Windows

Finish setup once. Run the same special stage twice at native 1x and leave the output size and car unchanged. Drive for at least 30 seconds in each run. Note when the slowdown starts. A warm second run helps distinguish first-use work from persistent slowdown.

Download [Measure-FrameTime.py](../scripts/Measure-FrameTime.py) and put it next to the portable EXE. From a terminal in that folder, run the following command using the Python interpreter already installed by the default portable setup.

```powershell
.\WrcRecompData\cache\setup\portable\python\python.exe -I -B .\Measure-FrameTime.py --launcher .\WrcRecomp-Windows-x64.exe
```

Choose the same settings as before. Quit the game normally to print the table. The tool sets `PS2_FRAME_LOG` only for this launch and discards its temporary trace when finished. It sends nothing online. If you have an existing trace, use `--trace frames.csv` instead of `--launcher`.

Share only the numeric rows covering the slowdown, stage name, CPU model and selected graphics API. Skip the rest of the terminal output since the game can print personal paths. Check the first GPU line in the newest `WrcRecompData/logs/runner-*.stderr.log` to see which adapter was used.

Each row covers about ten seconds of emulated frame timing. The last row may be shorter. Menu and loading frames count too. The reported rate is the number of emulated refreshes per second. It does not measure unique displayed images.

- High p99 and maximum frame times reveal pauses that average FPS hides.
- CPU time includes all process threads. A sustained value near 2 on a system with two logical processors suggests limited CPU headroom.
- Window wait includes rendering, presentation and synchronization. It cannot identify GPU saturation on its own. Compare standard and SDL presentation on the same section.
- Sound wait includes deliberate pacing. A high percentage alone does not indicate an audio fault.
- VU calls count interpreted vector programs. Compare the same stretch after warm-up before drawing conclusions.

On a low-memory PC also note available RAM and whether disk usage spikes during stalls. At 1x a lower window size does not reduce the internal render scale.
