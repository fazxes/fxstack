#!/usr/bin/env bash
set -euo pipefail

run_root="${1:-/private/tmp/fx-pr-gauntlet}"
mkdir -p "$run_root"
mktemp -d "${run_root%/}/run-$(date +%Y%m%d-%H%M%S)-XXXXXX"
