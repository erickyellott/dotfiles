set -gx VISUAL nvim
set -gx EDITOR $VISUAL
set -gx PYTHONDONTWRITEBYTECODE 1
set -gx HOMEBREW_CASK_OPTS --no-quarantine
set -gx ENABLE_PROMPT_CACHING_1H 1

# Lets `sudo -A` prompt from anything without a terminal, agents included.
# Only inherited by processes launched from this shell, not e.g. a Hyprland bind.
set -gx SUDO_ASKPASS $HOME/.local/bin/askpass

# sshd drops COLORTERM, so truecolor apps over SSH fall back to 16 colors.
# These terminals all support it.
if not set -q COLORTERM; and string match -qr 'ghostty|kitty|wezterm|alacritty' -- $TERM
    set -gx COLORTERM truecolor
end

# Where install.sh links `moon`, used by the greeting in functions/.
fish_add_path -g $HOME/.local/bin

# Add cwd to path so I don't have to type ./
set -g PATH $PATH .

if status is-interactive
    # Greeting is defined in functions/fish_greeting.fish, which overrides
    # fish's stock greeting outright.

    alias todo "zed -n ~/Library/Mobile\ Documents/com~apple~CloudDocs/TODO.md"
    alias code "cd ~/Code"
    alias vs /usr/local/bin/code
    alias dc "docker compose"
    alias py ipython
    alias python python3
    alias pip pip3
    alias gb "git branch"
    alias nv "neovide --reuse-instance --new-window"
    alias yolo "claude --dangerously-skip-permissions"
    alias ca "cursor-agent"

    # Forget cached DNS lookups (say, a record that was just created).
    if test (uname) = Darwin
        alias flushdns "sudo dscacheutil -flushcache; and sudo killall -HUP mDNSResponder"
    else
        alias flushdns "resolvectl flush-caches"
    end

    # Start in ~/Code, unless the terminal opened somewhere specific, like a
    # split that keeps its pane's directory.
    if test "$PWD" = "$HOME"; and test -d ~/Code
        cd ~/Code
    end
end

# Added by OrbStack: command-line tools and integration
# This won't be added again if you remove it.
source ~/.orbstack/shell/init2.fish 2>/dev/null || :
