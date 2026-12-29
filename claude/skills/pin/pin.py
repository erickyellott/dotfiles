#!/usr/bin/env python3
"""Pin, name and tidy Claude Code sessions on this machine.

pins                  pick a pinned thread and resume it
pins <title>          resume that one
pins list             print pins
pins suggest          threads that look worth pinning
pins clean            archive old unpinned threads (asks first)
pins restore [name]   bring back an archived thread
pins rename <thread> <name>
pins add <title> [--thread <id or name>]
pins rm <number or title>
pins dismiss <thread> stop suggesting it until it's used again

A thread is a session ID, the start of one, or an exact name.
"""

import argparse
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

CLAUDE = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
PROJECTS = CLAUDE / "projects"
PINS = CLAUDE / "pins.json"
DISMISSED = CLAUDE / "pins-dismissed.json"
# One file per session: its message count and the name `pins rename` gave it, so
# the hook knows when to check and can tell Claude's names from the user's own.
NAMES = CLAUDE / "pins-names"
# Outside projects/, so Claude Code's cleanupPeriodDays never reaches them.
ARCHIVE = CLAUDE / "sessions-archive"
BACKUP = CLAUDE / "pins-backup"

GRACE_DAYS = 7
CHECK_EVERY = 10  # messages between checks that a name still fits
NAME_WORDS = 4
FILLER = set(
    "a an and at by during for from in into my of off on or our the to via vs with".split()
)


# --- files --------------------------------------------------------------------


def read_json(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)


def load():
    return read_json(PINS, [])


def save(pins):
    write_json(PINS, pins)


def transcripts(root=PROJECTS):
    return {p.stem: p for p in root.glob("*/*.jsonl")}


def parts(transcript):
    """A session is <id>.jsonl plus, sometimes, an <id>/ directory."""
    side = transcript.with_suffix("")
    return [transcript] + ([side] if side.is_dir() else [])


def files(transcript):
    for part in parts(transcript):
        yield from (
            (f for f in part.rglob("*") if f.is_file()) if part.is_dir() else [part]
        )


def move(transcript, root):
    dest = root / transcript.parent.name
    for part in parts(transcript):
        if (dest / part.name).exists():
            sys.exit(f"already exists, nothing moved: {dest / part.name}")
    dest.mkdir(parents=True, exist_ok=True)
    # Transcript last: if this is interrupted, the thread is still findable.
    for part in reversed(parts(transcript)):
        part.rename(dest / part.name)
    return dest / transcript.name


def back_up(session_id, source=None):
    """Hard-link a pinned thread: no extra space, and it outlives cleanup."""
    source = source or transcripts().get(session_id)
    if not source:
        return
    for file in files(source):
        link = BACKUP / file.relative_to(PROJECTS)
        if link.exists():
            if link.samefile(file):
                continue
            link.unlink()
        link.parent.mkdir(parents=True, exist_ok=True)
        os.link(file, link)


def refresh(pins):
    """Back up pinned threads, and retitle pins whose thread was renamed."""
    found = transcripts()
    changed = False
    for pin in pins:
        path = found.get(pin.get("local"))
        if not path:
            continue
        back_up(pin["local"], path)
        name = transcript_name(path)
        if name and name != pin.get("name"):
            if "name" in pin:
                pin["title"] = name
            pin["name"] = name
            changed = True
    if changed:
        save(pins)


def bring_back(transcript):
    """Return an archived or backed-up thread to where claude looks for it."""
    if transcript.is_relative_to(BACKUP):
        for file in list(files(transcript)):
            dest = PROJECTS / file.relative_to(BACKUP)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                os.link(file, dest)
        restored = PROJECTS / transcript.relative_to(BACKUP)
    else:
        restored = move(transcript, PROJECTS)
    # Restart the cleanup clock, or the next claude launch could delete it.
    for file in files(restored):
        os.utime(file)
    return restored


# --- sessions -----------------------------------------------------------------


def local_time(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone()


def typed_text(entry):
    """What the user typed, or "" for tool results and injected messages."""
    if entry.get("isMeta") or entry.get("isSidechain"):
        return ""
    content = entry.get("message", {}).get("content")
    if isinstance(content, list):
        if any(b.get("type") == "tool_result" for b in content):
            return ""
        content = " ".join(b.get("text", "") for b in content)
    text = (content or "").strip()
    return "" if text.startswith(("<", "[SYSTEM NOTIFICATION")) else text


class Session:
    WANTED = (b'"user"', b'"custom-title"', b'"ai-title"', b"bridgeSessionId")

    def __init__(self, path):
        self.path, self.id = path, path.stem
        self.custom = self.generated = self.first = self.remote = self.cwd = None
        self.prompts, self.days, self.last = 0, set(), None
        with path.open("rb") as lines:
            for line in lines:
                if any(w in line for w in self.WANTED):
                    try:
                        self.read(json.loads(line))
                    except ValueError:
                        continue
        if not self.last:
            self.last = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)

    def read(self, entry):
        kind = entry.get("type")
        if bridge := entry.get("bridgeSessionId"):
            self.remote = re.sub("^cse_", "session_", bridge)
        self.cwd = self.cwd or entry.get("cwd")
        if kind == "custom-title":
            self.custom = entry.get("customTitle")
        elif kind == "ai-title":
            self.generated = entry.get("aiTitle")
        elif kind == "user" and (text := typed_text(entry)):
            when = local_time(entry["timestamp"])
            self.first = self.first or " ".join(text.split())[:60]
            self.prompts += 1
            self.days.add(when.date())
            self.last = max(self.last or when, when)

    @property
    def name(self):
        return self.custom or self.generated or self.first or "(empty)"

    @property
    def age(self):
        return datetime.now(timezone.utc) - self.last

    @property
    def size(self):
        return sum(f.stat().st_size for f in files(self.path))

    def row(self):
        return (
            f"{self.id[:8]}  {ago(self.age):>6}  {self.prompts:>4} msgs  "
            f"{self.size / 1e6:>6.1f} MB  {self.name}"
        )


def ago(age):
    return "today" if age.days < 1 else f"{age.days}d ago"


def running():
    ids = set()
    for path in (CLAUDE / "sessions").glob("*.json"):
        try:
            state = json.loads(path.read_text())
            os.kill(state["pid"], 0)
        except (ProcessLookupError, ValueError, KeyError):
            continue
        except OSError:
            pass
        ids.add(state.get("sessionId"))
    return ids


def find(target, root=PROJECTS):
    found = transcripts(root)
    ids = [i for i in found if i.startswith(target)] if len(target) >= 6 else []
    if not ids:
        ids = [i for i, p in found.items() if Session(p).name.lower() == target.lower()]
    if len(ids) != 1:
        sys.exit(f"{len(ids)} threads match {target!r}")
    return Session(found[ids[0]])


def worth_pinning(pins):
    pinned = {p.get("local") for p in pins}
    dismissed = read_json(DISMISSED, {})
    picks = []
    for session_id, path in transcripts().items():
        if session_id in pinned:
            continue
        s = Session(path)
        busy = s.prompts >= 20 or (s.prompts >= 10 and len(s.days) >= 2)
        seen = dismissed.get(session_id)
        if busy and not (seen and s.last <= datetime.fromisoformat(seen)):
            picks.append(s)
    return sorted(picks, key=lambda s: s.prompts, reverse=True)


# --- naming -------------------------------------------------------------------


def short_name(title):
    """'Transcoding delay on Mac playback' -> 'transcoding delay mac playback'"""
    words = title.lower().split()
    kept = [w for w in words if w not in FILLER] or words
    return " ".join(kept[:NAME_WORDS]).strip(" .,:;-")


def set_name(session, name, auto=False):
    """Append the records /rename writes. An open session picks it up from the
    name hook on its next prompt."""
    stat = session.path.stat()
    records = (
        {"type": "custom-title", "customTitle": name, "sessionId": session.id},
        {"type": "agent-name", "agentName": name, "sessionId": session.id},
    )
    text = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in records)
    with session.path.open("rb") as f:
        f.seek(-1, os.SEEK_END)
        if f.read() != b"\n":
            text = "\n" + text
    with session.path.open("a") as f:
        f.write(text)
    os.utime(session.path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    state = read_json(name_file(session.id), {})
    state.update(name=name, before=session.custom, auto=auto)
    write_json(name_file(session.id), state)


def name_file(session_id):
    NAMES.mkdir(exist_ok=True)
    return NAMES / f"{session_id}.json"


def transcript_name(path):
    """The last name written to a transcript, if any."""
    name = None
    if path.exists():
        with path.open("rb") as lines:
            for line in lines:
                if b'"custom-title"' in line:
                    try:
                        entry = json.loads(line)
                    except ValueError:
                        continue
                    if entry.get("type") == "custom-title":
                        name = entry.get("customTitle")
    return name


def is_script():
    """True for claude -p. Threads started from the phone also look like that,
    apart from being marked as a bridge."""
    entry = os.environ.get("CLAUDE_CODE_ENTRYPOINT", "")
    kind = os.environ.get("CLAUDE_CODE_ENVIRONMENT_KIND")
    return entry.startswith("sdk") and kind != "bridge"


def hook_name():
    """UserPromptSubmit hook: every so often, have Claude name the thread or check
    that the name it chose still fits. Names the user set are left alone."""
    event = json.load(sys.stdin)
    if is_script() or event.get("prompt", "").startswith(("<", "[SYSTEM")):
        return
    session_id, title = event["session_id"], event.get("session_title")
    state = read_json(name_file(session_id), {})
    name, output = state.get("name"), {}

    if name and title != name and title in (None, state["before"]):
        # Renamed while open: the running session doesn't know yet.
        output["sessionTitle"] = title = name
    elif not title and (title := transcript_name(Path(event["transcript_path"]))):
        output["sessionTitle"] = title
    if title and title == name:
        state["before"] = name

    if not title or (title == name and state["auto"]):
        today = date.today().isoformat()
        count = state["messages"] = state.get("messages", 0) + 1
        due = (
            count - state.get("checked", 0) >= CHECK_EVERY
            or state.get("day", today) != today
            or (not title and count in (1, 3))
        )
        state["day"] = today
        if due:
            state["checked"] = count
            script = shlex.quote(str(Path(__file__).absolute()))
            command = f'python3 {script} rename --auto {session_id} "<name>"'
            style = "2-4 lowercase words, the shorter the better"
            output["additionalContext"] = (
                f"This thread is named {json.dumps(title)}. If its main topic has "
                f"moved on, rename it ({style}): {command}. A side question isn't "
                "a new topic. No need to discuss it."
                if title
                else "This thread has no name yet. If its main topic is clear, name "
                f"it ({style}) so the user can find it later: {command}. "
                "Otherwise leave it; you'll be asked again. No need to discuss it."
            )
        write_json(name_file(session_id), state)
    elif output and name:
        write_json(name_file(session_id), state)

    if output:
        output["hookEventName"] = "UserPromptSubmit"
        print(json.dumps({"hookSpecificOutput": output}))


# --- picking ------------------------------------------------------------------


def interactive():
    return sys.stdin.isatty() and sys.stdout.isatty()


def pick(rows, header, multi=False, expect=None):
    """Show {key: label} in fzf. Returns (key pressed, chosen keys)."""
    if not shutil.which("fzf"):
        sys.exit("needs fzf: brew install fzf")
    command = ["fzf", "--delimiter=\t", "--with-nth=2..", "--no-sort"]
    command += ["--height=~60%", "--reverse", f"--header={header}"]
    command += ["--multi"] if multi else []
    command += [f"--expect={expect}"] if expect else []
    text = "\n".join(f"{key}\t{label}" for key, label in rows.items())
    result = subprocess.run(
        command, check=False, input=text, stdout=subprocess.PIPE, text=True
    )
    if result.returncode:
        return None, []
    lines = result.stdout.splitlines()
    pressed = lines.pop(0) if expect else None
    return pressed, [line.split("\t")[0] for line in lines]


# --- commands -----------------------------------------------------------------


def show(number, pin):
    print(f"{number}. {pin['title']}  ({pin['host']}, {pin['pinned']})")
    if pin.get("remote"):
        print(f"   https://claude.ai/code/{pin['remote']}")
    if pin.get("local"):
        print(f"   cd {shlex.quote(pin['cwd'])} && claude --resume {pin['local']}")


def pin_thread(pins, title, local, remote, cwd):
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
    pin.update(title=title, pinned=date.today().isoformat())
    found = {"local": local, "remote": remote, "cwd": cwd}
    pin.update({k: v for k, v in found.items() if v})
    save(pins)
    if local:
        back_up(local)
    show(pins.index(pin) + 1, pin)


def pin_session(pins, session, title=None):
    cwd = session.cwd or str(Path.home())
    title = title or session.custom or short_name(session.name)
    pin_thread(pins, title, session.id, session.remote, cwd)


def current_session():
    local = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not local:
        sys.exit("not inside a Claude Code session; use --thread or --remote")
    for path in (CLAUDE / "sessions").glob("*.json"):
        try:
            state = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if state.get("sessionId") == local:
            return local, state.get("bridgeSessionId"), state.get("cwd")
    return local, None, os.getcwd()


def cmd_add(args):
    pins = load()
    if args.thread:
        pin_session(pins, find(args.thread), args.title)
    elif args.remote:
        if not args.remote.startswith("session_"):
            sys.exit("--remote takes a session_... ID")
        pin_thread(pins, args.title, None, args.remote, None)
    else:
        pin_thread(pins, args.title, *current_session())


def match_pin(pins, target):
    matches = [
        p
        for i, p in enumerate(pins, 1)
        if target == str(i) or target.lower() == p["title"].lower()
    ] or [p for p in pins if target.lower() in p["title"].lower()]
    if len(matches) != 1:
        sys.exit(f"{len(matches)} pins match {target!r}")
    return matches[0]


def cmd_rm(args):
    pins = load()
    pin = match_pin(pins, args.target)
    backup = transcripts(BACKUP).get(pin.get("local"))
    if backup and pin["local"] in transcripts():
        # Only the extra links go; the thread itself stays in projects/.
        for part in parts(backup):
            shutil.rmtree(part) if part.is_dir() else part.unlink()
    elif backup:
        move(backup, ARCHIVE)
        print("its transcript was only in the pin backup; moved to the archive")
    pins.remove(pin)
    save(pins)
    print(f"unpinned: {pin['title']}")


def cmd_list(args):
    pins = load()
    refresh(pins)
    for i, pin in enumerate(pins, 1):
        show(i, pin)
    if not pins:
        print("no pins")


def open_pin(target):
    pins = load()
    refresh(pins)
    if target:
        pin = match_pin(pins, target)
    else:
        if not interactive():
            return cmd_list(None)
        found = transcripts() | {}
        backups = transcripts(BACKUP)
        live = running()
        rows = []
        for i, p in enumerate(pins):
            path = found.get(p.get("local")) or backups.get(p.get("local"))
            if path:
                s = Session(path)
                mark = "  (open)" if s.id in live else ""
                rows.append((s.last, i, f"{p['title']:<32} {ago(s.age)}{mark}"))
        if not rows:
            sys.exit("no pins with a transcript on this machine")
        rows.sort(reverse=True)
        _, chosen = pick({i: label for _, i, label in rows}, "resume a pinned thread")
        if not chosen:
            return
        pin = pins[int(chosen[0])]
    local = pin.get("local")
    if not local:
        sys.exit(f"not on this machine: https://claude.ai/code/{pin['remote']}")
    if local not in transcripts():
        backup = transcripts(BACKUP).get(local) or transcripts(ARCHIVE).get(local)
        if not backup:
            sys.exit(f"transcript is gone: {local}")
        bring_back(backup)
    if os.path.isdir(pin["cwd"]):
        os.chdir(pin["cwd"])
    sys.stdout.flush()
    os.execvp("claude", ["claude", "--resume", local])


def dismiss(sessions):
    dismissed = read_json(DISMISSED, {})
    dismissed.update({s.id: s.last.isoformat() for s in sessions})
    write_json(DISMISSED, dismissed)


def cmd_dismiss(args):
    session = find(args.thread)
    dismiss([session])
    print(f"won't suggest until it's used again: {session.name}")


def cmd_suggest(args):
    picks = worth_pinning(load())
    if not picks:
        print("nothing to suggest")
    elif not interactive():
        for s in picks:
            print(s.row())
    else:
        by_id = {s.id: s for s in picks}
        key, chosen = pick(
            {s.id: s.row() for s in picks},
            "worth pinning?  tab: select   enter: pin   ctrl-x: dismiss   esc: skip",
            multi=True,
            expect="ctrl-x",
        )
        if key == "ctrl-x":
            dismiss([by_id[i] for i in chosen])
        else:
            for i in chosen:
                pin_session(load(), by_id[i])


def cmd_clean(args):
    if interactive():
        cmd_suggest(args)
    pins = load()
    refresh(pins)
    keep = {p.get("local") for p in pins} | running()
    keep.add(os.environ.get("CLAUDE_CODE_SESSION_ID"))
    old = [Session(p) for i, p in transcripts().items() if i not in keep]
    old = sorted(
        (s for s in old if s.age >= timedelta(days=args.days)), key=lambda s: s.age
    )
    if not old:
        print("nothing to archive")
        return
    for s in old:
        print(s.row())
    total = sum(s.size for s in old) / 1e6
    print(f"\n{len(old)} unpinned threads, {total:.0f} MB, idle {args.days}+ days")
    if not args.yes:
        if not interactive():
            print("nothing moved; run again with --yes to archive them")
            return
        if input(f"move them to {ARCHIVE}? [y/N] ").strip().lower() != "y":
            print("nothing moved")
            return
    for s in old:
        move(s.path, ARCHIVE)
    print(f"archived {len(old)}; undo with: pins restore <name>")


def cmd_restore(args):
    if args.thread:
        session = find(args.thread, ARCHIVE)
    else:
        archived = sorted(
            (Session(p) for p in transcripts(ARCHIVE).values()), key=lambda s: s.age
        )
        if not archived:
            print("archive is empty")
            return
        if not interactive():
            for s in archived:
                print(s.row())
            return
        _, chosen = pick({s.id: s.row() for s in archived}, "restore a thread")
        if not chosen:
            return
        session = next(s for s in archived if s.id == chosen[0])
    bring_back(session.path)
    print(f"restored: {session.name}\n   claude --resume {session.id}")


def cmd_rename(args):
    session = find(args.thread)
    if args.auto and session.custom:
        ours = read_json(name_file(session.id), {})
        known = (ours.get("name"), ours.get("before"))
        if not (ours.get("auto") and session.custom in known):
            sys.exit(f"the user named this thread {session.custom!r}; leaving it")
    set_name(session, args.name, args.auto)
    pins = load()
    for pin in pins:
        if pin.get("local") == session.id:
            pin["title"] = pin["name"] = args.name
            save(pins)
    print(f"{session.name} -> {args.name}")


def main():
    parser = argparse.ArgumentParser(
        prog="pins", description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", metavar="command")

    def command(name, run, *arguments):
        p = commands.add_parser(name)
        p.set_defaults(run=run)
        for flags, options in arguments:
            p.add_argument(*flags, **options)

    command(
        "add",
        cmd_add,
        (["title"], {}),
        (["--thread"], {}),
        (["--remote"], {}),
    )
    command("rm", cmd_rm, (["target"], {}))
    command("list", cmd_list)
    command("suggest", cmd_suggest)
    command("dismiss", cmd_dismiss, (["thread"], {}))
    command(
        "clean",
        cmd_clean,
        (["--days"], {"type": int, "default": GRACE_DAYS}),
        (["--yes"], {"action": "store_true"}),
    )
    command("restore", cmd_restore, (["thread"], {"nargs": "?"}))
    command(
        "rename",
        cmd_rename,
        (["thread"], {}),
        (["name"], {}),
        (["--auto"], {"action": "store_true", "help": argparse.SUPPRESS}),
    )
    command("hook-name", lambda args: hook_name())

    argv = sys.argv[1:]
    if not argv or (argv[0] not in commands.choices and argv[0][0] != "-"):
        return open_pin(" ".join(argv))
    args = parser.parse_args(argv)
    args.run(args)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
