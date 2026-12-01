#!/bin/sh

# Static terminal UI specimen. It intentionally performs no product work,
# reads no input, writes no files, and leaves terminal modes untouched.
set -eu

program=${0##*/}
view=${1:-overview}

if [ "$#" -gt 1 ]; then
    printf 'Usage: %s [overview|details|empty|all]\n' "$program" >&2
    exit 2
fi

case ${COLUMNS:-} in
    ''|*[!0-9]*) width=88 ;;
    *) width=$COLUMNS ;;
esac
if [ "$width" -lt 48 ]; then
    width=48
elif [ "$width" -gt 120 ]; then
    width=120
fi

strong=
muted=
accent=
positive=
warning=
rule_style=
reset=
if [ -t 1 ] && [ -z "${NO_COLOR+x}" ]; then
    escape=$(printf '\033')
    strong="${escape}[1;38;5;255m"
    muted="${escape}[38;5;245m"
    accent="${escape}[1;38;5;75m"
    positive="${escape}[1;38;5;78m"
    warning="${escape}[1;38;5;221m"
    rule_style="${escape}[38;5;240m"
    reset="${escape}[0m"
fi

rule_text=
rule_index=0
while [ "$rule_index" -lt "$width" ]; do
    rule_text="${rule_text}─"
    rule_index=$((rule_index + 1))
done

value_column=$((width * 2 / 3))
label_width=$((value_column - 2))
value_width=$((width - value_column))

rule() {
    printf '%s%s%s\n' "$rule_style" "$rule_text" "$reset"
}

heading() {
    rule
    printf '%s%.*s%s\n\n' "$muted" "$width" "$1" "$reset"
}

row() {
    state=$1
    label=$2
    value=$3
    case $state in
        selected) marker='› '; style=$strong ;;
        good) marker='● '; style=$positive ;;
        warn) marker='▲ '; style=$warning ;;
        *) marker='  '; style=$muted ;;
    esac
    printf '%s%s%-*.*s%.*s%s\n' \
        "$style" "$marker" \
        "$label_width" "$label_width" "$label" \
        "$value_width" "$value" \
        "$reset"
}

copy() {
    style=$1
    content=$2
    printf '%s%.*s%s\n' "$style" "$width" "$content" "$reset"
}

navigation() {
    rule
    printf '%s%.*s%s\n' "$muted" "$width" "$1" "$reset"
}

render_overview() {
    heading 'Project setup'
    row selected 'Connection' 'ready'
    row normal 'Environment' 'Production'
    row normal 'Release' 'rel_2026_08_23'
    navigation '↑↓ Navigate     Enter Open     Esc Close'
}

render_details() {
    heading 'Environment · Production'
    row good 'API' 'healthy'
    row warn 'Workers' 'degraded'
    row normal 'Region' 'iad1'
    copy "$muted" 'Long values are clipped to the current terminal width.'
    navigation '↑↓ Navigate     Enter Use     Esc Back'
}

render_empty() {
    heading 'Connections'
    printf '\n'
    copy "$strong" 'No connections yet'
    copy "$muted" 'Connect a service to make it available here.'
    printf '\n'
    copy "$accent" '[ Connect a service ]'
    printf '\n'
    navigation 'Enter Connect     Esc Back'
}

render() {
    case $1 in
        overview) render_overview ;;
        details) render_details ;;
        empty) render_empty ;;
        *) return 1 ;;
    esac
}

case $view in
    overview|details|empty)
        render "$view"
        ;;
    all)
        for screen in overview details empty; do
            render "$screen"
            [ "$screen" = empty ] || printf '\n\n'
        done
        ;;
    -h|--help|help)
        printf 'Usage: %s [overview|details|empty|all]\n' "$program"
        printf 'Print a static terminal UI mockup and exit.\n'
        ;;
    *)
        printf '%s: unknown view: %s\n' "$program" "$view" >&2
        printf 'Usage: %s [overview|details|empty|all]\n' "$program" >&2
        exit 2
        ;;
esac
