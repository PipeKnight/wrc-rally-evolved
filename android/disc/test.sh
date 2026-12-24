#!/usr/bin/env bash
# Host tests for chd.hpp. Usage: bash test.sh LIBCHDR_DIR [CHD ISO]  (needs chdman and python3)
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
lib=$(realpath -e "${1:?missing libchdr source directory}")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
python3 - <<'PY'
# 4 MB in 2,048-byte sectors: text, noise, zeros and a wave, so that every codec finds work.
import math, random, struct
r = random.Random(5)
b = bytearray()
for i in range(2000):
    k = i // 40 % 4
    b += ((b"sector %06d " % i) * 200)[:2048] if k == 0 else r.randbytes(2048) if k == 1 else bytes(2048) if k == 2 else \
        b"".join(struct.pack("<h", int(9000 * math.sin((i * 1024 + j) / 19))) for j in range(1024))
open("disc.iso", "wb").write(b)
open("music.bin", "wb").write(r.randbytes(2352 * 600))
open("music.cue", "w").write('FILE "music.bin" BINARY\n  TRACK 01 AUDIO\n    INDEX 01 00:00:00\n')
b[5000] ^= 1
open("other.iso", "wb").write(b)
open("empty.chd", "wb").write(b"MComprHD")
PY
make() { chdman "$@" >/dev/null 2>&1 || { chdman "$@"; exit 1; }; }
make createdvd -i disc.iso -o dvd.chd
for codec in zlib zstd huff flac none; do make createdvd -c "$codec" -i disc.iso -o "$codec.chd"; done
make createdvd -hs 131072 -i disc.iso -o large.chd
make createcd -i disc.iso -o cd.chd
make createhd -i disc.iso -o hard-disk.chd
make createcd -i music.cue -o music.chd
make createdvd -i other.iso -op dvd.chd -o child.chd
head -c 100 dvd.chd > cut-head.chd
python3 - <<'PY'
b = bytearray(open("dvd.chd", "rb").read())
for i in range(len(b) // 2, len(b) // 2 + 64): b[i] ^= 0x5A
open("bad.chd", "wb").write(b)
PY
"${CC:-cc}" -O2 -w -I"$lib/include" -c "$lib/unity.c" -o chdr.o
"${CXX:-c++}" -std=c++20 -O2 -Wall -Wextra -I"$lib/include" "$src/test.cpp" chdr.o -lpthread -o test
if [[ $# -eq 3 ]]; then ./test "$2" "$3"; else ./test .; fi
