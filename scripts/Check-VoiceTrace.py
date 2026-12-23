"""Find quiet dry-mix intervals in a known SPU2 voice group."""
import argparse
from pathlib import Path
import re


def windows(lines, core, first, last):
    expected = None
    for line in lines:
        if not line.startswith('[voice] '):
            continue
        _, stamp, *voices = line.split()
        stamp = int(stamp)
        if expected is not None and stamp != expected:
            raise ValueError(f'Incomplete voice trace at window {expected}')
        expected = stamp + 1
        peak = 0
        others = 0
        for token in voices:
            m = re.fullmatch(r'([01])\.(\d{1,2}):[0-9A-F]{5},\d+,\d+,\d+,(\d+)', token)
            if not m or int(m[2]) > 23:
                raise ValueError(f'Invalid voice entry at window {stamp}')
            if int(m[1]) == core and first <= int(m[2]) <= last:
                peak = max(peak, int(m[3]))
            else:
                others = max(others, int(m[3]))
        yield stamp, peak, others
    if expected is None:
        raise ValueError('No voice trace found. Use PS2_VOICE_TRACE=1 for the race.')


def intervals(samples, threshold=128):
    start = None
    for stamp, peak, other in samples:
        if peak < threshold and other >= threshold:
            if start is None:
                start = stamp
        elif start is not None:
            yield start, stamp - 1
            start = None
    if start is not None:
        yield start, stamp


def bus_windows(lines, core, first, last):
    """Validate a stereo bus alongside the same run's individual voice logs."""
    spec = f'{core}:{first}-{last}'
    for line in lines:
        if not line.startswith('[bus] '):
            continue
        parts = line.split()
        if len(parts) != 6 or parts[2] != spec:
            raise ValueError(f'Expected PS2_VOICE_BUS={spec}')
        stamp, left, right, quiet = map(int, (parts[1], *parts[3:]))
        if stamp < 1 or min(left, right, quiet) < 0 or quiet > stamp * 4800:
            raise ValueError(f'Invalid bus counters at window {stamp}')
        yield stamp, left, right, quiet


def check_bus(voices, bus, limit_ms):
    if not voices or [x[0] for x in voices] != [x[0] for x in bus]:
        raise ValueError('Missing or misaligned bus trace. Enable PS2_VOICE_TRACE and PS2_VOICE_BUS.')
    return [(v[0], b[3], v[2]) for v, b in zip(voices, bus) if b[3] >= limit_ms * 48]


def bus_states(lines, core, first, last, bus):
    """Optional occupancy counters in 32-sample batches within each 100 ms."""
    spec = f'{core}:{first}-{last}'
    states = {}
    for line in lines:
        if not line.startswith('[bus-state] '):
            continue
        parts = line.split()
        if len(parts) != 6 or parts[2] != spec:
            raise ValueError(f'Expected PS2_VOICE_BUS={spec} state')
        stamp, active, gain, pitched = map(int, (parts[1], *parts[3:]))
        if (stamp in states or not 0 <= gain <= active <= 4800 or
                not 0 <= pitched <= active or (active | gain | pitched) % 32):
            raise ValueError(f'Invalid bus state at window {stamp}')
        states[stamp] = (active, gain, pitched)
    if states and list(states) != [x[0] for x in bus]:
        raise ValueError('Incomplete or misaligned bus state trace')
    return states


def event_context(bus, events, start_field, hz, limit_ms):
    """Match quiet windows to nearby input fields, without excusing failures.

    The bus counter is the longest quiet run seen in a 100 ms window,
    including a possible continuation from the preceding window. Its exact
    end sample is unknown. A single event may explain several windows.
    """
    if hz not in (50, 60) or start_field < 0 or limit_ms < 1:
        raise ValueError('Invalid refresh rate, origin or quiet limit')
    end = start_field + len(bus) * hz // 10
    if len(set(events)) != len(events) or any(t < start_field or t >= end for t in events):
        raise ValueError('Use distinct event fields inside the trace')
    for stamp, _, _, length in bus:
        if length < 48 * limit_ms:
            continue
        # Include the partial window containing the start of the run and
        # up to 100 ms for input processing. Compare integer sample times.
        lo = (stamp - 2) * 4800 - length
        hi = stamp * 4800
        near = [t for t in events if lo * hz <= (t - start_field) * 48000 < hi * hz]
        yield stamp, near


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    parser.add_argument('--core', type=int, choices=[0, 1], default=0)
    parser.add_argument('--first', type=int, default=0)
    parser.add_argument('--last', type=int, default=11)
    parser.add_argument('--threshold', type=int, default=128)
    parser.add_argument('--max-quiet-ms', type=int,
                        help='Fail on a summed stereo gap of this many ms or more. '
                             'Requires a matching PS2_VOICE_BUS trace at threshold 128.')
    parser.add_argument('--event-field', type=int, action='append', default=[],
                        help='Repeat for each input field to correlate with gaps. Never suppresses failures.')
    parser.add_argument('--start-field', type=int, help='First field of this trace')
    parser.add_argument('--hz', type=int, choices=(50, 60), help='Guest refresh rate')
    args = parser.parse_args()
    if args.event_field and None in (args.start_field, args.hz, args.max_quiet_ms):
        parser.error('Events require --start-field, --hz and --max-quiet-ms')
    if not 0 <= args.first <= args.last < 24 or args.threshold < 1:
        parser.error('Expected an ordered voice range from 0 to 23 and a positive threshold')
    with args.log.open(encoding='utf-8', errors='replace') as source:
        data = list(windows(source, args.core, args.first, args.last))
    gaps = list(intervals(data, args.threshold))
    print(len(data), 'windows of 100 ms, minimum group peak', min(x[1] for x in data))
    print(len(gaps), 'quiet intervals with another voice audible')
    for start, end in gaps:
        print(f'{(start - 1) / 10:.1f} to {end / 10:.1f} s')
    if args.max_quiet_ms is not None:
        if args.max_quiet_ms < 1 or args.threshold != 128:
            parser.error('Stereo monitoring requires positive milliseconds and threshold 128')
        with args.log.open(encoding='utf-8', errors='replace') as source:
            bus = list(bus_windows(source, args.core, args.first, args.last))
        failures = check_bus(data, bus, args.max_quiet_ms)
        if args.event_field:
            for stamp, nearby in event_context(bus, args.event_field, args.start_field, args.hz, args.max_quiet_ms):
                label = ', '.join(map(str, nearby)) or 'none'
                print(f'Window {stamp}, nearby input fields {label}')
        with args.log.open(encoding='utf-8', errors='replace') as source:
            states = bus_states(source, args.core, args.first, args.last, bus)
        print('Minimum stereo peaks', min(x[1] for x in bus), min(x[2] for x in bus),
              'longest quiet run', round(max(x[3] for x in bus) / 48, 3), 'ms')
        for stamp, length, other in failures:
            print(f'Window {stamp}, {length / 48:.2f} ms quiet, other voice peak {other}')
        if states and failures:
            # A quiet run can start in a previous window. Report each
            # affected window once, without attributing the entire gap to it.
            affected = {key for stamp, length, _ in failures
                        for key in range(max(1, stamp - (length + 4799) // 4800), stamp + 1)}
            for key in sorted(affected & states.keys()):
                active, gain, pitched = states[key]
                print(f'Window {key} of 100 ms, inactive {(4800-active)/48:.2f} ms, '
                      f'active with zero volume registers {(active-gain)/48:.2f} ms, '
                      f'active with zero pitch {(active-pitched)/48:.2f} ms')
        if failures:
            raise SystemExit(1)


if __name__ == '__main__':
    main()
