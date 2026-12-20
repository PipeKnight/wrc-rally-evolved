#!/usr/bin/env bash
set -euo pipefail
exec bash "$(dirname "$0")/build-pilot-variant.sh" "$1" batch "${2:-audit}"
