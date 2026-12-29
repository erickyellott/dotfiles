---
name: pin
description: Pin, name and clean up Claude Code sessions on this machine with the `pins` command, independent of the app's own pins. Use when the user types /pin or asks to pin, bookmark, unpin, list, rename or clean up sessions or threads.
argument-hint: "[title] | list | clean | rename <thread> <name> | rm <number or title>"
---

Always go through the script; don't edit its files or move transcripts by hand.
A `<thread>` is a session ID, its first 8 characters, or its exact name.

```sh
pins add "<title>"                      # pin this session
pins add "<title>" --thread <thread>    # pin another one on this machine
pins add "<title>" --remote session_... # pin one from another machine
pins list
pins rm <number or title>
pins clean                              # preview only, unless given --yes
pins rename <thread> "<name>"
```

- If `pins` isn't on the PATH, use `python3 ~/.claude/skills/pin/pin.py`.
- `/pin` alone: pin this session. Titles and names are 2-4 lowercase words, the
  shorter the better. Pinning again updates the existing pin.
- For a session on another machine, find its `session_...` ID with the
  claude-code-remote `list_sessions` tool, paging until it is found. If several
  match, ask which one.
- For `list`, show each pin as a markdown link to its URL so it can be tapped
  on a phone, with the resume command when there is one.
- For `rm`, run `list` first unless given an exact title or number.
- Plain `pins` opens a full-screen browser, so it's for the user, not for you.
- `clean` permanently deletes every thread that isn't pinned or open. Always show
  the user the preview and wait for a yes before running it with `--yes`.
- Pinned transcripts are also hard-linked into `~/.claude/pins-backup/`, so they
  outlive Claude Code's own cleanup.
- This does not change pins or sessions in the Claude app; don't claim it does.
