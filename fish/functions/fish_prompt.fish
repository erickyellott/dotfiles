function fish_prompt
    set -l cmd_status $status

    # Always shown: shells on a remote Rex host don't set SSH_TTY.
    set -l host (prompt_hostname)
    set -l host_color cyan
    switch $host
        case butterfree
            set host_color yellow
        case shellder
            set host_color green
        case gengar
            set host_color magenta
    end

    # A colored block over SSH, plain colored text otherwise.
    if test -n "$SSH_TTY"
        echo -n (set_color -b $host_color black)" $host "(set_color --reset)' '
    else
        echo -n (set_color $host_color)$host(set_color brblack)' • '
    end
    echo -n (set_color -o blue)(prompt_pwd)' '

    # Green, or red after a failed command. Root gets a red #.
    if fish_is_root_user
        echo -n (set_color -o red)'# '
    else if test $cmd_status -ne 0
        echo -n (set_color -o red)'❯ '
    else
        echo -n (set_color -o green)'❯ '
    end
    set_color --reset
end
