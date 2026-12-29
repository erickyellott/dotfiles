---
name: pin
description: Pin, name, archive and restore Claude Code sessions on this machine with the `pins` command, independent of the app's own pins. Use when the user types /pin or asks to pin, bookmark, unpin, list, rename, clean up, archive or restore sessions or threads.
argument-hint: "[title] | list | suggest | clean | restore [name] | rename <thread> <name> | rm <number or title>"
---

Always go through the script; don't edit its files or move transcripts by hand.
A `<thread>` is a session ID, its first 8 characters, or its exact name.

```sh
pins add "<title>"                      # pin this session
pins add "<title>" --thread <thread>    # pin another one on this machine
pins add "<title>" --remote session_... # pin one from another machine
pins list
pins rm <number or title>
pins suggest                            # busy, recent unpinned threads
pins dismiss <thread>                   # stop suggesting one
pins clean [--days 7]                   # preview only, unless given --yes
pins restore [<thread>]                 # no argument lists the archive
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
- For `clean`, run `suggest` and the preview, show the user both, and wait for a
  yes before running it with `--yes`. It moves threads to
  `~/.claude/sessions-archive/`, where `pins` deletes them after 90 days.
- Pinned transcripts are also hard-linked into `~/.claude/pins-backup/`, so they
  outlive Claude Code's own cleanup.
- This does not change pins or sessions in the Claude app; don't claim it does.
