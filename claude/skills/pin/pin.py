#!/usr/bin/env python3
"""Bookmark Claude Code sessions in ~/.claude/pins.json."""

import argparse
import json
import os
import shlex
import socket
import sys
from datetime import date
from pathlib import Path

CLAUDE = Path.home() / ".claude"
PINS = Path(os.environ.get("CLAUDE_PINS_FILE", CLAUDE / "pins.json"))


def load():
    return json.loads(PINS.read_text()) if PINS.exists() else []


def save(pins):
    tmp = PINS.with_suffix(".tmp")
    tmp.write_text(json.dumps(pins, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(PINS)


def current_session():
    local = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not local:
        sys.exit("not inside a Claude Code session; use --remote")
    for path in (CLAUDE / "sessions").glob("*.json"):
        try:
            state = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if state.get("sessionId") == local:
            return local, state.get("bridgeSessionId"), state.get("cwd")
    return local, None, os.getcwd()


def show(number, pin):
    print(f"{number}. {pin['title']}  ({pin['host']}, {pin['pinned']})")
    if pin.get("remote"):
        print(f"   https://claude.ai/code/{pin['remote']}")
    if pin.get("local"):
        print(f"   cd {shlex.quote(pin['cwd'])} && claude --resume {pin['local']}")


def add(args):
    if args.remote:
        if not args.remote.startswith("session_"):
            sys.exit("--remote takes a session_... ID")
        local, remote = args.local, args.remote
        cwd = os.path.abspath(args.cwd) if local else None
    elif args.local:
        sys.exit("--local needs --remote")
    else:
        local, remote, cwd = current_session()

    pins = load()
    pin = next(
        (
            p
            for p in pins
            if (local and p.get("local") == local)
            or (remote and p.get("remote") == remote)
        ),
        None,
    )
    if pin is None:
        pin = {"host": socket.gethostname().split(".")[0]}
        pins.append(pin)
    pin.update(title=args.title, pinned=date.today().isoformat())
    found = {"local": local, "remote": remote, "cwd": cwd}
    pin.update({k: v for k, v in found.items() if v})
    save(pins)
    show(pins.index(pin) + 1, pin)


def remove(args):
    pins = load()
    matches = [
        p
        for i, p in enumerate(pins, 1)
        if args.target == str(i) or args.target.lower() == p["title"].lower()
    ]
    if len(matches) != 1:
        sys.exit(f"{len(matches)} pins match {args.target!r}; nothing removed")
    pins.remove(matches[0])
    save(pins)
    print(f"unpinned: {matches[0]['title']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("add")
    p.add_argument("title")
    p.add_argument("--remote")
    p.add_argument("--local")
    p.add_argument("--cwd", default=".")
    p = commands.add_parser("rm")
    p.add_argument("target")
    commands.add_parser("list")
    args = parser.parse_args()

    if args.command == "add":
        add(args)
    elif args.command == "rm":
        remove(args)
    else:
        pins = load()
        for i, pin in enumerate(pins, 1):
            show(i, pin)
        if not pins:
            print("no pins")


main()
