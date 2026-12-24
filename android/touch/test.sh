#!/usr/bin/env bash
# Host tests of the touch controls; no device, game or SDK needed.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$(mktemp -d); trap 'rm -rf -- "$out"' EXIT
cd "$here"
"${CXX_HOST:-g++}" -std=c++20 -O1 -g -Wall -Wextra -fsanitize=address,undefined -fno-sanitize-recover=all -Igt3 -I. \
    test.cpp gt3/tests/test_touch.cpp gt3/input/*.cpp gt3/base/*.cpp -o "$out/test"
"$out/test"
