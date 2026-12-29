# One color per machine, shared by the prompt and the greeting's moon.
function host_color --description "This machine's color; --hex for the moon's shade of it"
    # The terminal theme's yellow and green are close, so the moon's shades are
    # pushed further apart.
    set -l color cyan 5fc9d6
    switch (prompt_hostname)
        case butterfree
            set color yellow f0c040
        case shellder
            set color green 5fcf5f
        case gengar
            set color magenta c397d8
    end

    if test "$argv[1]" = --hex
        echo $color[2]
    else
        echo $color[1]
    end
end
