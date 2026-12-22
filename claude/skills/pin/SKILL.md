---
name: pin
description: Pin (bookmark) Claude Code sessions to a local file, independent of the app's own pins. Use when the user types /pin or asks to pin, bookmark, unpin or list pinned sessions.
argument-hint: "[title] | list | rm <number or title> | <other session's title>"
---

Pins live in `~/.claude/pins.json` on this machine. Always go through the
script; don't edit the file by hand.

```sh
python3 ~/.claude/skills/pin/pin.py add "<title>"   # pin this session
python3 ~/.claude/skills/pin/pin.py list
python3 ~/.claude/skills/pin/pin.py rm <number or exact title>
python3 ~/.claude/skills/pin/pin.py add "<title>" --remote session_...
```

- `/pin` alone: pin this session. Write a specific title of 3-6 words from the
  conversation. Pinning again updates the existing pin.
- To pin a different session, find its `session_...` ID with the
  claude-code-remote `list_sessions` tool, paging until it is found, then use
  `--remote`. If several match, ask which one. If its transcript is on this
  machine (`~/.claude/projects/*/<id>.jsonl`, matched by `bridgeSessionId`), add
  `--local <id> --cwd <dir>` to include a resume command.
- For `list`, show each pin as a markdown link to its URL so it can be tapped
  on a phone, with the resume command when there is one.
- For `rm`, run `list` first unless given an exact title or number.
- This does not change pins in the Claude app; don't claim it does.
