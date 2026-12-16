#!/bin/sh

# Animated terminal UI specimen: REPLACE with what this recording shows.
#
# On a terminal it plays like a recording, redrawing one region in place. It
# hides the cursor while it plays and shows it again when it ends or is
# interrupted. At the end it holds the last frame and waits: Enter replays,
# Ctrl+C quits, and --once exits instead. Piped, or with --no-delay, it
# prints captioned key frames and never waits. It performs no product work
# and writes no files; the only input it reads is that Enter.
set -eu

program=${0##*/}
views='demo'

usage() {
    printf 'Usage: %s [--no-delay|--once] [demo|all]\n' "$program"
}

delay=yes
repeat=yes
case ${1:-} in
    --no-delay) delay=no; shift ;;
    --once) repeat=no; shift ;;
esac
if [ "$#" -gt 1 ]; then
    usage >&2
    exit 2
fi
view=${1:-demo}

case ${COLUMNS:-} in
    ''|*[!0-9]*) width=88 ;;
    *) width=$COLUMNS ;;
esac
if [ "$width" -lt 48 ]; then
    width=48
elif [ "$width" -gt 120 ]; then
    width=120
fi

# Animate only on a terminal; anything else gets the storyboard.
animate=no
if [ -t 1 ] && [ "$delay" = yes ]; then
    animate=yes
fi

# fx-dark's styles: the composer bar and tokens in bright white (tokens
# bold), dim text in 245, dividers in 240, and a selected picker row on a
# 239 background. Write each style as ${name}: a multibyte character right
# after $name becomes part of the name in some shells.
bar= tag= dim= rule_style= sel= strong= reset= cursor= cl= e=
if [ "$animate" = yes ] && [ -z "${NO_COLOR+x}" ]; then
    e=$(printf '\033')
    bar="${e}[38;5;255m"
    tag="${e}[1;38;5;255m"
    dim="${e}[38;5;245m"
    rule_style="${e}[38;5;240m"
    sel="${e}[48;5;239m${e}[38;5;255m"
    strong="${e}[1m"
    reset="${e}[0m"
fi
if [ "$animate" = yes ]; then
    e=$(printf '\033')
    # Clear each line before drawing it, and draw the cursor as a reverse
    # cell, since the real one is hidden while the recording plays.
    cl="$(printf '\r')${e}[2K"
    if [ -z "${NO_COLOR+x}" ]; then
        cursor="${e}[7m ${e}[0m"
    else
        cursor='|'
    fi
    printf '%s[?25l' "${e}"
    trap 'printf "%s[0m%s[?25h" "${e}" "${e}"' EXIT
    trap 'exit 130' INT TERM
fi

rule_text=
i=0
while [ "$i" -lt "$width" ]; do
    rule_text="${rule_text}─"
    i=$((i + 1))
done

# Every frame is this many rows, so redrawing in place never leaves stale
# rows behind. Raise it to the tallest frame; the bottom stays put, as fx's
# footer does.
frame_rows=15

# ---- Scene state -------------------------------------------------------
#
# sh has no local variables: every name below is global, and show() runs
# between typed keys. Give each function's working variables names no
# other function uses, or a redraw will overwrite them mid-scene.

transcript=     # rows above the composer, already styled
text=           # what is typed in the composer
picker=none     # none, or the name of an open list
choice=0        # the selected row in that list

reset_scene() {
    transcript= text= picker=none choice=0
}

# ---- Drawing -----------------------------------------------------------

buf=
rows=0
drawn=no

emit() {
    buf="${buf}${cl}$1
"
    rows=$((rows + 1))
}

rule() {
    emit "${rule_style}${rule_text}${reset}"
}

# cell STYLE WIDTH TEXT: TEXT padded to WIDTH, or cut with an ellipsis.
# Values here are ASCII, so byte counts are column counts.
cell() {
    if [ "${#3}" -gt "$2" ]; then
        printf '%s%.*s…%s' "$1" "$(($2 - 1))" "$3" "${reset}"
    else
        printf '%s%-*s%s' "$1" "$2" "$3" "${reset}"
    fi
}

composer_row() {
    composer_text=$(printf '%.*s' "$((width - 4))" "$text")
    emit "${bar}┃${reset} ${composer_text}${cursor}"
}

footer() {
    emit "${dim}auto · opus 5.5 · low${reset}"
}

# pick_row SELECTED LABEL DETAIL: a list row. The detail is the last
# column, so it is cut but never padded.
pick_row() {
    if [ "$1" = yes ]; then
        row_style=${sel} row_marker='>'
    else
        row_style= row_marker=' '
    fi
    row_detail_w=$((width - 1 - 2 - 18 - 2))
    row_label=$(cell "$row_style" 18 "$2")
    if [ "${#3}" -gt "$row_detail_w" ]; then
        row_detail=$(printf '%.*s…' "$((row_detail_w - 1))" "$3")
    else
        row_detail=$3
    fi
    emit "${row_marker} ${row_label}  ${dim}${row_detail}${reset}"
}

hints() {
    rule
    if [ "$width" -ge 64 ]; then
        emit "${dim}↑↓ navigate     enter use     esc close${reset}"
    else
        emit "${dim}↑↓  enter  esc${reset}"
    fi
}

# REPLACE: the example's list, one "label|detail" per line.
demo_items='/help|show commands and shortcuts
/model|choose a model
/resume|return to a saved session'

demo_rows() {
    demo_index=0
    old_ifs=$IFS
    IFS='
'
    for demo_item in $demo_items; do
        case ${demo_item%%|*} in
            "${text}"*) ;;
            *) continue ;;
        esac
        demo_selected=no
        [ "$demo_index" -eq "$choice" ] && demo_selected=yes
        pick_row "$demo_selected" "${demo_item%%|*}" "${demo_item#*|}"
        demo_index=$((demo_index + 1))
    done
    IFS=$old_ifs
    [ "$demo_index" -gt 0 ]
}

# Builds the frame for the current state into buf.
compose() {
    buf= rows=0
    if [ -n "${transcript}" ]; then
        old_ifs=$IFS
        IFS='
'
        for t in ${transcript}; do emit "$t"; done
        IFS=$old_ifs
        emit ''
    fi
    composer_row
    case $picker in
        demo)
            rule
            demo_rows || emit "  ${dim}no matches${reset}"
            hints ;;
        *)
            emit ''; footer ;;
    esac
    if [ "$rows" -gt "$frame_rows" ]; then
        printf '%s: frame needs %s rows but reserves %s\n' "$program" "$rows" "$frame_rows" >&2
        exit 1
    fi
}

# ---- Playback ----------------------------------------------------------

show() {
    [ "$animate" = yes ] || return 0
    compose
    pad=
    i=$rows
    while [ "$i" -lt "$frame_rows" ]; do
        pad="${pad}${cl}
"
        i=$((i + 1))
    done
    [ "$drawn" = yes ] && printf '%s[%dA' "${e}" "$frame_rows"
    printf '%s%s' "${pad}" "${buf}"
    drawn=yes
}

pause() {
    [ "$animate" = yes ] && sleep "$1"
    return 0
}

# key CAPTION SECONDS: a moment worth seeing. Animated, it holds the frame;
# as a storyboard, it prints the caption and the frame. Keep captions short
# enough for 48 columns.
key() {
    if [ "$animate" = yes ]; then
        show
        sleep "$2"
    else
        compose
        printf '%s── %s ──%s\n%s\n' "${dim}" "$1" "${reset}" "${buf}"
    fi
}

# type_text TEXT: animate ASCII keystrokes. Use static text for other scripts
# so shells that split strings by byte cannot emit partial UTF-8.
type_text() {
    if ! (export LC_ALL=C; case $1 in *[!\ -~]*) exit 1 ;; esac); then
        printf '%s: type_text requires printable ASCII\n' "$program" >&2
        exit 1
    fi
    typing_left=$1
    while [ -n "$typing_left" ]; do
        typing_key=${typing_left%"${typing_left#?}"}
        typing_left=${typing_left#?}
        text="${text}${typing_key}"
        show
        case $typing_key in
            ' ') pause 0.12 ;;
            *) pause 0.07 ;;
        esac
    done
}

# move_down N: moves the selection down N rows, one key at a time.
move_down() {
    moves_left=$1
    while [ "$moves_left" -gt 0 ]; do
        choice=$((choice + 1))
        show
        pause 0.45
        moves_left=$((moves_left - 1))
    done
}

# ---- Scenes ------------------------------------------------------------

# REPLACE: one function per take, built from key, type_text, move_down,
# and changes to the scene state.
scene_demo() {
    reset_scene
    key 'an empty composer' 1.2
    type_text '/'
    picker=demo
    key 'type /: commands' 1.4
    move_down 1
    key 'down to /model' 1.2
    text='/model' picker=none choice=0
    key 'enter: the command' 1.5
}

play() {
    case $1 in
        demo) scene_demo ;;
    esac
}

play_view() {
    case $1 in
        all)
            for scene in $views; do
                play "$scene"
                pause 1
            done
            ;;
        *) play "$1" ;;
    esac
}

# Holds the last frame until Enter, then replays it in the same place. The
# terminal echoes the Enter as a new line, so the cursor goes back up one
# row and clears it before the next frame redraws over this one.
replay_loop() {
    while :; do
        play_view "$1"
        if [ "$animate" = no ] || [ "$repeat" = no ]; then
            return 0
        fi
        printf '%s%senter replay · ctrl+c quit%s' "${cl}" "${dim}" "${reset}"
        IFS= read -r _ </dev/tty || return 0
        printf '%s[1A%s' "${e}" "${cl}"
    done
}

case $view in
    demo|all)
        replay_loop "$view"
        ;;
    -h|--help|help)
        usage
        printf 'Play an animated mockup. Views: %s, or all for every one.\n' "$views"
        printf 'Piped or with --no-delay, it prints the key frames instead. On a\n'
        printf 'terminal it waits at the end: Enter replays, Ctrl+C quits, --once exits.\n'
        ;;
    *)
        printf '%s: unknown view: %s\n' "$program" "$view" >&2
        usage >&2
        exit 2
        ;;
esac
