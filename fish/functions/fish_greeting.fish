# The moon at tonight's real phase, in this machine's color (host_color.fish).
# Shaded where the terminal has truecolor, flat braille elsewhere.
#
#   set -U moon_greeting 0    turn it off
#   set -U moon_cols 58       width in columns
#   set -U moon_aspect 2.4    cell height : width, if the moon looks oblong
#   set -U moon_color d54e53  any hex, or a fish color name (flat braille)
#
# Rendering costs ~100ms, so the result is cached per day, size and color.
function fish_greeting --description "The moon at its current phase"
    set -q moon_greeting; and test "$moon_greeting" = 0; and return

    set -l aspect 2.35
    # Rex's cells are squatter than Ghostty's.
    set -q REX_BLOCK; and set aspect 2.0
    set -q moon_aspect; and set aspect $moon_aspect

    set -l color (host_color --hex)
    set -q moon_color; and set color (string replace -r '^#' '' -- $moon_color)

    set -l shade none
    if contains -- "$COLORTERM" truecolor 24bit; and string match -qri '^[0-9a-f]{6}$' -- $color
        set shade $color
    end

    # Cached flush left, then centered for this terminal below.
    set -l cols 42
    set -q moon_cols; and set cols $moon_cols
    set -l dir $HOME/.cache/moon
    set -l cache $dir/(date +%F)-$shade-$aspect-$cols.txt

    if not test -s $cache
        command -q moon; or return
        command mkdir -p $dir
        # Write via a pid-suffixed temp so two shells starting at once cannot
        # read a half-written moon.
        if command moon --cols $cols --pad 0 --aspect $aspect --color $shade >$cache.$fish_pid 2>/dev/null
            command mv -f $cache.$fish_pid $cache
        else
            command rm -f $cache.$fish_pid
            return
        end
        command find $dir -name '*.txt' -mtime +1 -delete 2>/dev/null
    end

    set_color $color
    set -l pad (math "max(0, floor(($COLUMNS - $cols) / 2))")
    set -l margin (string repeat -n $pad ' ')
    string replace -r '^(?=.)' -- "$margin" <$cache
    set_color normal
end
