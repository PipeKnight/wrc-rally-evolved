"""Prepare and collect a clocked TEST run. The caller owns the device lease."""
import json
from pathlib import Path
from subprocess import TimeoutExpired

from audit_clock import GRIDS
from audit_race import audit


def clock_plan(route, seconds, plan):
    """Keep diagnostics unchanged. Pad the stop field for report export."""
    explicit = "clock" in plan
    diagnostic = plan.keys() & {"record", "check", "slow", "skip", "half", "cores", "profile", "log"}
    if route not in ("2l", "3", "3e") or diagnostic:
        if explicit:
            raise ValueError("clock requires 2l, 3 or 3e with default settings and no diagnostics")
        return plan
    # Older 21-minute commands already include a one-minute tail.
    if not explicit and seconds not in (60, 1200, 1260):
        return plan
    duration = int(plan.get("clock", 1200 if seconds == 1260 else seconds))
    if duration not in (60, 1200):
        raise ValueError("clock must be 60 or 1200")
    first, rate, _ = GRIDS[route.rstrip("l")]
    if int(plan["rate"]) != rate:
        raise ValueError("wrong grid rate")
    return plan | {"clock": duration, "last": max(int(plan["last"]), first + rate * (duration + 36))}


def clear_outputs(bench, files):
    report, clock = f"{files}/report.txt", f"{files}/race-clock.bin"
    if bench.sh(f"rm -f {report} {clock} && test ! -e {report} && test ! -e {clock} && echo cleared") != "cleared":
        raise ValueError("could not clear TEST outputs")


def collect(bench, files, out, run, game, plan):
    """Preserve both files even if one transfer fails. Never reuse a host copy."""
    out = Path(out)
    report = out / f"{run}-report.txt"
    clock = out / f"{run}-clock.bin"
    receipt = out / f"{run}-audit.json"
    if any(path.exists() for path in (report, clock, receipt)):
        raise FileExistsError(f"existing evidence for {run}")
    errors = []
    for source, target in (("race-clock.bin", clock), ("report.txt", report)):
        try:
            response = bench.adb("pull", f"{files}/{source}", target)
            if not target.is_file() or not target.stat().st_size:
                errors.append(f"{source}: empty or missing transfer: {response}")
        except (OSError, RuntimeError, TimeoutExpired) as exc:
            errors.append(f"{source}: {exc}")
    log = (out / f"{run}-stream.log").read_text(encoding="utf-8", errors="replace")
    result = audit(game, log, report.read_text(encoding="utf-8", errors="replace") if report.exists() else "",
                   plan["clock"], clock.read_bytes() if clock.exists() else None)
    if result.get("end_field") != plan["last"]:
        errors.append("wrong stop field")
    result["issues"].extend(errors)
    result["complete_and_within_limits"] = not result["issues"]
    receipt.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if result["issues"]:
        raise ValueError(f"{receipt}: " + "; ".join(result["issues"]))
    return receipt
