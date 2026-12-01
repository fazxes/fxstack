#!/bin/sh

set -eu

program=${0##*/}
if [ "$#" -ne 1 ]; then
    printf 'Usage: %s <output.sh>\n' "$program" >&2
    exit 2
fi

output=$1
if [ -e "$output" ]; then
    printf '%s: refusing to overwrite: %s\n' "$program" "$output" >&2
    exit 2
fi

script_dir=$(CDPATH= cd "$(dirname "$0")" && pwd)
template=$script_dir/../assets/terminal-ui-mockup.sh
parent=${output%/*}
if [ "$parent" != "$output" ]; then
    mkdir -p "$parent"
fi

cp "$template" "$output"
chmod +x "$output"
printf 'Created %s\n' "$output"
