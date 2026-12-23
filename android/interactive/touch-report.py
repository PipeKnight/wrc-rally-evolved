"""Reconcile a short UI route with its installed package and selected field interval."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pilot_manifest import file_hash
from rig_report import save_audit


def report(folder, apk, first, last):
    log = folder / "driver.log"
    route = folder / "touch.json"
    data = json.loads(route.read_bytes())
    game = {"org.pipeknight.toca2.personal": 2, "org.pipeknight.toca3.personal": 3}[data["package"]]
    hz = {2: 50, 3: 60}[game]
    if data["apk"] != file_hash(apk) or len(data["captures"]) != 4:
        raise ValueError("unmatched APK or incomplete capture set")
    for label, digest in data["captures"].items():
        if not re.fullmatch(r"\d+|end", label) or file_hash(folder / (label + ".png")) != digest:
            raise ValueError("mismatched capture")
    text = log.read_text()
    # Measure only the counter delta inside the requested window. Logcat may omit
    # a startup line; record that separately and never infer priming from this check.
    if (text.count("Vulkan=1 audio=1") != 1 or "card flush returned: Stopped" not in text or
            text.count("Audio started") > 1 or "Audio paused" in text):
        raise ValueError("interrupted or incomplete run")
    pattern = (r"^(\d\d-\d\d \d\d:\d\d:\d\d\.\d+) +(\d+) +(\d+) I Driver\s*: "
               r"Field (\d+) audio=(\d+) missed=(\d+) xruns=(-?\d+)$")
    records = re.findall(pattern, text, re.M)
    if len({r[1:3] for r in records}) != 1:
        raise ValueError("missing field markers or changed guest thread")
    year = datetime.strptime(folder.name, "touch-%Y%m%d-%H%M%S").year
    rows = {int(f): (datetime.strptime(f"{year}-{t}", "%Y-%m-%d %H:%M:%S.%f"), int(a), int(m), int(x))
            for t, _, _, f, a, m, x in records}
    final = int(re.search(r"Session ended after (\d+) fields;", text)[1])
    if (len(rows) != len(records) or list(rows) != list(range(250, final+1, 250)) or
            first >= last or first not in rows or last not in rows):
        raise ValueError("incomplete field window")
    for a, b in zip(list(rows.values()), list(rows.values())[1:]):
        if a[0] >= b[0] or a[1] >= b[1] or a[2] > b[2] or not 0 <= a[3] <= b[3]:
            raise ValueError("inconsistent time, audio or xrun counters")
    start, end = rows[first], rows[last]
    if start[1] <= 0 or end[1]-start[1]+end[2]-start[2] != (last-first)*(48000//hz):
        raise ValueError("unexpected guest PCM count")
    seconds = (end[0] - start[0]).total_seconds()
    result = dict(apk=data["apk"], route=file_hash(route), log=file_hash(log), hz=hz,
                  first=first, last=last, seconds=seconds, fields_per_second=(last-first)/seconds,
                  speed_percent=100*(last-first)/seconds/hz, frames=end[1]-start[1],
                  missed=end[2]-start[2], xruns=end[3]-start[3], captures=data["captures"],
                  start_logged="Audio started" in text)
    path = folder / f"touch-{first}-{last}-v1.json"
    save_audit(path, result)
    print(path, file_hash(path))
    print({k:v for k,v in result.items() if k not in ("captures","log","route")})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("apk", type=Path)
    p.add_argument("first", type=int)
    p.add_argument("last", type=int)
    args = p.parse_args()
    report(args.folder, args.apk, args.first, args.last)
