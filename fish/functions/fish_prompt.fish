function fish_prompt
        if test -n "$SSH_TTY"
                echo -n (set_color brred)"$USER"(set_color white)'@'
        end
        # Always shown: shells on a remote Rex host don't set SSH_TTY.
        echo -n (set_color -o yellow)(prompt_hostname)(set_color --reset)' '
    
        echo -n (set_color blue)(prompt_pwd)' '
    
        set_color -o
        if fish_is_root_user
                echo -n (set_color red)'# '
        end
        echo -n (set_color red)'❯'(set_color yellow)'❯'(set_color green)'❯ '
        set_color --reset
end
