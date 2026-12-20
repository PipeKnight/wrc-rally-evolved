#!/usr/bin/env bash
set -euo pipefail
exec bash "$(dirname "$0")/build-pilot-variant.sh" "$1" mesh "${2:-audit}"
