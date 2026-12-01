#!/bin/sh

set -eu

program=${0##*/}
if [ "$#" -lt 2 ]; then
    printf 'Usage: %s <preview.sh> <view> [<view> ...]\n' "$program" >&2
    exit 2
fi

preview=$1
shift

fail() {
    printf 'FAIL: %s\n' "$1" >&2
    exit 1
}

[ -f "$preview" ] || fail "preview does not exist: $preview"
[ -x "$preview" ] || fail "preview is not executable: $preview"
sh -n "$preview" || fail 'shell syntax is invalid'

first_line=$(sed -n '1p' "$preview")
case $first_line in
    '#!/bin/sh'|'#!/usr/bin/env sh') ;;
    *) fail 'preview must use a POSIX sh shebang' ;;
esac

if grep -Eq '(^|[;&|[:space:]])(bash|curl|wget|stty|tput|clear|read)([;&|[:space:]]|$)|\?1049[hl]' "$preview"; then
    fail 'preview contains a dependency, input read, network call, clear, or terminal-mode operation'
fi

for view in "$@"; do
    output=$(NO_COLOR=1 COLUMNS=80 "$preview" "$view") || fail "view failed: $view"
    [ -n "$output" ] || fail "view is empty: $view"
done

all_output=$(NO_COLOR=1 COLUMNS=80 "$preview" all) || fail 'all view failed'
[ -n "$all_output" ] || fail 'all view is empty'

escape=$(printf '\033')
case $all_output in
    *"$escape"*) fail 'NO_COLOR output contains ANSI escapes' ;;
    *) ;;
esac

narrow_output=$(NO_COLOR=1 COLUMNS=48 "$preview" all) || fail 'narrow all view failed'
normalized_output=$(printf '%s\n' "$narrow_output" | sed \
    -e 's/─/-/g' \
    -e 's/›/>/g' \
    -e 's/↑/^/g' \
    -e 's/↓/v/g' \
    -e 's/●/o/g' \
    -e 's/▲/!/g' \
    -e 's/✓/+/g' \
    -e 's/⚠/!/g' \
    -e 's/·/./g')
if printf '%s\n' "$normalized_output" | awk -v limit=48 'length($0) > limit { exit 1 }'; then
    :
else
    fail 'a plain-output line exceeds COLUMNS=48'
fi

"$preview" --help >/dev/null || fail '--help failed'
set +e
"$preview" __unknown_view__ >/dev/null 2>&1
unknown_status=$?
set -e
[ "$unknown_status" -eq 2 ] || fail 'unknown view must exit 2'

printf 'PASS: %s\n' "$preview"
