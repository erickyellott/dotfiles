Erick's dotfiles
====

vim
----

![vim](img/vim.png?raw=true)

tig
----

![tig](img/tig.png?raw=true)

Runs on macOS and Pop!_OS (COSMIC). Platform-specific pieces — casks, Hermes,
macOS defaults, COSMIC shortcuts — are selected automatically.

What this sets up
====

- **Ghostty** — terminal, Monaco on a Tomorrow Night Bright palette
- **Rex** — terminal workspace app (macOS), key bindings and theme in
  `rex/`
- **fish** — login shell, custom prompt, atuin history search on `Ctrl+R`
- **Neovim + Neovide** — AstroNvim-based config, macOS-style Cmd/Option
  keybindings, treesitter parsers prebuilt
- **Zed** — settings and keymap
- **Claude Code** — global instructions, settings, theme, status line, `/pin`.
  `~/.claude/settings.json` is a symlink, so `/config` and permission
  changes land in this repo.

  The status line shows the thread name and a filling bar for context and
  quota usage with the percentage printed inside it (green under 50%, yellow to
  80%, red above). API-key sessions have no quota, so they show accrued cost
  instead.

  `pins` manages threads on the current machine, from any directory:

  ```bash
  pins                  # browse open, pinned, suggested and archived threads
  pins flexo            # resume that one, or jump to its Rex tab if open
  pins clean            # archive unpinned threads idle for 7+ days (asks first)
  pins restore          # bring one back
  pins rename <thread> <name>
  ```

  Suggestions favor busy, recent threads. Keys are listed at the bottom of the
  screen; `a` closes an open thread and archives a closed one. `/pin` does the
  same from inside Claude.

  Pinned threads are kept forever. Claude Code deletes the rest after 90 idle
  days (`cleanupPeriodDays`), and `pins` deletes archived ones 90 days after
  they were archived.

  A hook has Claude name threads and, every 10 messages or on a new day, rename
  them if the topic has moved on. Names you set yourself are left alone.
- **Pi** — coding agent on local models served from gengar: settings, models, web
  search (Exa), and a purple take on the Claude Code look. Needs Tailscale.
- **llama.cpp on gengar** — `systemd/llm.service` serves the models tuned in
  `llm/models.ini` and frees the GPU after 30 idle minutes. It listens on
  localhost, and Tailscale shares it as `http://gengar:8090`. mise installs
  llama.cpp (`llm/mise.toml`), a week behind new builds, since the `llama-cpp`
  package is too old for these models. It expects the models in `~/models`. To
  enable it:

  ```bash
  mise install
  loginctl enable-linger
  systemctl --user enable --now llm
  tailscale serve --bg --tcp=8090 tcp://127.0.0.1:8090
  ```

  `drama-3` makes speech instead of text. Directions go in square brackets:

  ```bash
  curl http://gengar:8090/tts -H 'Content-Type: application/json' -o out.wav \
    -d '{"model": "drama-3", "input": "[warm, unhurried] Look up.", "n_predict": 1500}'
  ```

- **Hermes** — window manager, installed from its GitHub releases
- **k9s**, **git** — views, gitconfig, global gitignore

Homebrew packages are split: `brew/Brewfile` is shared, `brew/Brewfile.macos`
holds the casks (Linuxbrew has no cask support), and `brew/Brewfile.linux` is
for Pop!_OS additions. On Pop!_OS the script installs CLI tools only — GUI apps
come from apt, flatpak, or the Pop!_Shop.

Before you run it
====

On macOS, install the Xcode command line tools:

```bash
xcode-select --install
```

On Pop!_OS, install the Homebrew prerequisites:

```bash
sudo apt install build-essential procps curl file git
```

Create an SSH key and add it to GitHub at https://github.com/settings/keys:

```bash
ssh-keygen -t ed25519 -C "erick.yellott@gmail.com"
ssh-add
```

`install.sh` symlinks `ssh/config` over `~/.ssh/config` (backing up anything
already there), which sets `AddKeysToAgent` and `IdentityFile`. Cloning below
works without it, since ssh tries `~/.ssh/id_ed25519` by default anyway.

Clone the repo:

```bash
mkdir -p ~/Code
git clone git@github.com:erickyellott/dotfiles.git ~/Code/dotfiles
```

Machine profile
====

Work and personal machines differ in two places: the git email, and the Nuon
fish config. Which one a machine is comes from an untracked file:

```bash
mkdir -p ~/.config/dotfiles
echo work > ~/.config/dotfiles/profile   # or: personal
```

Absent, it defaults to `personal` (the committed config; the personal email
lives in `git/gitconfig` directly). On `work` the script links
`git/gitconfig.work` over it and adds the `fish/work/` files; switching back to
`personal` removes both again.

Run it
====

```bash
cd ~/Code/dotfiles
./install.sh
```

It installs Homebrew and the Brewfiles for the current platform, symlinks every
config, makes fish the login shell, and builds the treesitter parsers. On macOS
it also installs Hermes and sets a few system defaults. It is safe to re-run at
any time — anything already correct is left alone, and anything real in the way
is backed up to `<name>.bak.<timestamp>` first.

```bash
./install.sh --dry-run      # print what would change, change nothing
./install.sh --links-only   # just the symlinks; skip brew, shell, apps
```

Still to do by hand
====

- **Alfred** — load preferences from iCloud

  ![alfred](img/alfred-install.png?raw=true)

- **atuin** — import existing shell history once, then open a new shell:

  ```bash
  atuin import auto
  ```

- **Claude Code Remote Control** — lets the phone app start _new_ sessions on a
  machine; needs a `claude remote-control` host process alive full time.
  `install.sh` links and starts it on every machine (not with `--links-only`).
  It runs with `--permission-mode bypassPermissions`. To turn it off on one
  machine:

  ```bash
  # linux
  systemctl --user disable --now claude-remote-control
  systemctl --user disable --now claude-remote-control-restart.path

  # macos
  launchctl bootout gui/$(id -u)/com.erickyellott.claude-remote-control
  launchctl bootout gui/$(id -u)/com.erickyellott.claude-remote-control-restart
  launchctl bootout gui/$(id -u)/com.erickyellott.claude-remote-control-logrotate
  ```

  A re-run of `install.sh` starts it again.

  The `-restart` units restart the server after `brew upgrade` (macOS) or
  `mise upgrade` (Linux) replaces claude. Without them, new sessions fail with
  "Remote Control didn't finish connecting".

  On a laptop, `caffeine` (in `brew/Brewfile.macos`) keeps the Mac from dropping
  off when it sleeps. Logs are `journalctl --user -u claude-remote-control` on
  Linux and `~/Library/Logs/claude-remote-control.log` on macOS, where the
  `-logrotate` agent rotates it hourly past 10 MB and keeps one old copy.
