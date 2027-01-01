# Auditing a TOCA race on Android

The TEST app also plays touches for tests of the buttons: put `hands.txt` into its external files folder. Each new text that ends with a line `end` is played once.
`fingers MS X,Y [X,Y]` holds one or two fingers on the screen, `tilt MS DEGREES` gives the game that angle in place of the sensor's. `adb shell input` knows one finger only.

Use [build.py](build.py) to wrap the exact candidate. Keep the candidate and TEST
APK hashes, the installed APK hash and the common `libdriver.so` hash with each run.
Use a private working directory. Keep all discs, cards, states, traces, reports
and captures out of Git.

## Plan

Use the converted [16-lap DTM checkpoint](../../toca-release-2026-12-26.md#toca-2-the-16-lap-grid)
or the original 20-lap Clio checkpoint. Add `clock 60` or `clock 1200` to
`pilot.txt`. Leave out `record`, `check`, `slow`, `cores`, `profile`, `log` and overrides of the candidate's
graphics settings. The clock reads three copies of the game timer and the car's
position at each pad latch. The TEST app stores them in RAM along with the
monotonic timestamp and stick and throttle input. It writes `race-clock.bin` at
the stop field. The last timestamp must match the one in logcat.

| Grid | Rate | Restore | First | End after 60 s / 1200 s | Suggested `last` after 60 s / 1200 s |
|---|---:|---:|---:|---:|---:|
| TOCA 2 DTM | 50 | 8000 | 8700 | 11700 / 68700 | 13500 / 70500 |
| TOCA 3 Clio | 60 | 7100 | 7700 | 11300 / 79700 | 13460 / 81860 |

`last` leaves 36 extra seconds for the final 250-field sample, the enclosing
ten-second report row and the TEST app's 20-second copy interval. DTM starts 14
seconds after restore. Its report covers 70 or 1210 seconds around the requested
window. The clock trace always measures exactly 60 or 1200 seconds. A missing
row invalidates the run even when the clock is complete.

## Evidence

Before each launch remove stale **TEST outputs only** from the app's external
files directory. Stream `logcat -s Pilot Driver` from launch through the stop
marker. A final ring-buffer dump can lose the first minutes. Save `report.txt`
and `race-clock.bin` under unique names before the next start or uninstall.

The private phone runner uses [collect_race.py](collect_race.py) for routes
`2l` and `3`. `clock_plan` sets the stop field for 60 or 1200 seconds of
measurement; a legacy 1260-second invocation retains its extra time.
`clear_outputs` checks that the previous TEST outputs are gone before launch.
After closing the stream, `collect` pulls `RUN-clock.bin` and `RUN-report.txt`,
checks both against `RUN-stream.log`, writes `RUN-audit.json` and stops on
failure. Use a fresh run name for each attempt.

```sh
python3 -B audit_race.py 2 minute.log minute-report.txt --clock minute-clock.bin --seconds 60
python3 -B audit_race.py 3 warm.log warm-report.txt --clock warm-clock.bin --seconds 1200
```

The audit compares every timer sample with the [fixed HUD replay](../../toca_grid.py),
checks monotonic time, movement and steering, and checks speed, pauses, audio
frame counts, missed writes and xruns. Preserve failures and incomplete runs.
Check the phone temperature, audible continuity, APK identity and run order
separately. Three consecutive qualifying minutes precede the cold and warm runs.
The [release checklist](../../toca-release-2026-12-26.md) also requires playing
on the actual candidate, including controls and saves.

## Instrument check, 26 December 2026

The three DTM minutes at 18:31–18:37 used the superseded `68b552014791…`
library. **Exclude all three from release acceptance.** Each trace matched all
3,001 reference clock samples and the installed TEST APK matched the local
file. The largest drift was 0.00272%, the longest interval was 30.07 ms and
the xrun count never increased. An earlier attempt ended with only seven
report rows and the audit rejected it. The longer tail above gave nine rows
on all three repeats. Repeat the checks with the new candidate libraries.
