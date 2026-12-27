"""Which code differs between two libdriver.so of the same sources? The code is cut at the exported functions, the instructions are compared one by one, and the
address fields of B/BL, ADRP/ADR, ADD and LDR/STR (immediate) are left out, because everything behind a changed function moves. usage: lib-diff.py OLD NEW LLVM_BIN"""
import re, struct, subprocess, sys
def load(path):
    data = open(path, 'rb').read(); run = lambda tool, *a: subprocess.run([f'{sys.argv[3]}/{tool}', *a, path], capture_output=True, text=True, check=True).stdout
    sec = {m[1]: tuple(int(x, 16) for x in m.group(2, 3, 4)) for m in re.finditer(r'\]\s+(\.[\w.]+)\s+\S+\s+([0-9a-f]+)\s+([0-9a-f]+)\s+([0-9a-f]+)', run('llvm-readelf', '-SW'))}
    a, o, n = sec['.text']; names = {}
    for l in run('llvm-nm', '-D', '--defined-only').splitlines():
        v, k, s = l.split(' ', 2); v = int(v, 16)
        if a <= v < a + n: names.setdefault(v, s)
    return data, sec, a, data[o:o + n], names
def plain(w):
    if w & 0x7C000000 == 0x14000000: return w & 0xFC000000                # B, BL
    if w & 0x1F000000 == 0x10000000: return w & 0x9F00001F                # ADR, ADRP
    if w & 0x7F800000 == 0x11000000: return w & 0xFFC003FF                # ADD immediate
    if w & 0x3B000000 == 0x39000000: return w & 0xFFC003FF                # LDR, STR unsigned immediate
    return w
A, B = load(sys.argv[1]), load(sys.argv[2]); cuts = []
for d in (A, B):
    k = sorted(d[4]); cuts.append([('start', 0, k[0] - d[2])] + [(d[4][x], x - d[2], (k[i + 1] if i + 1 < len(k) else d[2] + len(d[3])) - d[2]) for i, x in enumerate(k)])
print('exported functions', len(cuts[0]), len(cuts[1]), 'same order:', [c[0] for c in cuts[0]] == [c[0] for c in cuts[1]])
same = moved = 0
other = {c[0]: c for c in cuts[1]}      # by name: a new function shifts the order
print('only in one:', sorted({c[0] for c in cuts[0]} ^ set(other)))
for (n, s, e), (m, t, f) in ((c, other[c[0]]) for c in cuts[0] if c[0] in other):
    x, y = ([plain(w) for w, in struct.iter_unpack('<I', c[i:j])] for c, i, j in ((A[3], s, e), (B[3], t, f)))
    if x == y: same += len(x)
    elif len(x) == len(y) and (odd := [i for i in range(len(x)) if x[i] != y[i]]) and all((x[i] == 0x14000000) != (y[i] == 0x14000000) and ((y if x[i] == 0x14000000 else x)[i] & 0x3B000000) == 0x39000000
                                and (A[2] + s + 4 * i if x[i] == 0x14000000 else B[2] + t + 4 * i) & 0xFFF in (0, 4, 8) for i in odd):
        moved += len(odd); same += len(x) - len(odd)      # a load at a page start became a jump to its copy: ld.lld --fix-cortex-a53-843419
    else:
        head = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y))); tail = next((i for i, (p, q) in enumerate(zip(x[::-1], y[::-1])) if p != q), 0)
        print(f'differs behind {n[:110]}: {len(x)} -> {len(y)} instructions, equal at the start {head}, at the end {tail}, at {A[2] + s + 4 * head:#x} old, {B[2] + t + 4 * head:#x} new')
print('loads replaced by a jump to a copy for the Cortex-A53 fault, in one of the two:', moved); print('equal instructions', same, 'of', len(A[3]) // 4)
for s in ('.rodata',):
    p, q = (d[0][d[1][s][1]:d[1][s][1] + d[1][s][2]] for d in (A, B)); print(s, 'identical' if p == q else f'{sum(a != b for a, b in zip(p, q))} bytes differ of {len(p)}')
