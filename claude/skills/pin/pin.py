#!/usr/bin/env python3
"""Pin, name and tidy Claude Code sessions on this machine.

pins                  browse open, pinned, suggested and archived threads
pins <title>          resume a pinned thread, or jump to it if it's open
pins list             print pins
pins suggest          print threads that look worth pinning
pins clean            archive old unpinned threads (asks first)
pins restore [name]   bring back an archived thread
pins rename <thread> <name>
pins add <title> [--thread <id or name>]
pins rm <number or title>
pins dismiss <thread> stop suggesting it until it's used again

A thread is a session ID, the start of one, or an exact name.
"""

import argparse
import curses
import functools
import json
import locale
import math
import os
import re
import shlex
import shutil
import signal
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
# When each thread was archived: {id: timestamp}
ARCHIVED = ARCHIVE / "archived.json"

GRACE_DAYS = 7
ARCHIVE_DAYS = 90  # archived threads are deleted this long after archiving
SUGGESTIONS = 20
MIN_MESSAGES = 5
HALF_LIFE_DAYS = 14  # how fast an unused thread stops being suggested
REFRESH_SECONDS = 5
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
    if root == ARCHIVE:
        dates = read_json(ARCHIVED, {})
        dates[transcript.stem] = datetime.now(timezone.utc).isoformat()
        write_json(ARCHIVED, dates)
    return dest / transcript.name


def days_left(dates, session_id):
    archived = datetime.fromisoformat(dates[session_id])
    left = archived + timedelta(days=ARCHIVE_DAYS) - datetime.now(timezone.utc)
    return math.ceil(left / timedelta(days=1))


def expire():
    """Permanently delete threads archived more than ARCHIVE_DAYS ago. One with
    no recorded date starts its clock now, so it's never deleted early."""
    found = transcripts(ARCHIVE)
    if not found:
        return
    now = datetime.now(timezone.utc).isoformat()
    recorded = read_json(ARCHIVED, {})
    dates = {i: recorded.get(i, now) for i in found}
    keep = {p.get("local") for p in load()} | set(running())
    for session_id, path in found.items():
        if session_id not in keep and days_left(dates, session_id) <= 0:
            for part in parts(path):
                shutil.rmtree(part) if part.is_dir() else part.unlink()
            del dates[session_id]
    if dates != recorded:
        write_json(ARCHIVED, dates)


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
    """Open sessions: {id: state}, from the files each claude process keeps."""
    found = {}
    for path in (CLAUDE / "sessions").glob("*.json"):
        try:
            state = json.loads(path.read_text())
            os.kill(state["pid"], 0)
        except PermissionError:
            pass
        except (OSError, ValueError, KeyError):
            continue
        found[state.get("sessionId")] = state
    return found


@functools.cache
def where(pid):
    """Where an open session runs, as (label, Rex pane). Only its process's
    environment says."""
    ps = ["ps", "eww", "-o", "command=", "-p", str(pid)]
    env = subprocess.run(ps, capture_output=True, text=True, check=False).stdout
    if pane := re.search(r"\bREX_BLOCK=(block:[\w-]+)", env):
        return "local", pane[1]
    # Started from the Claude app or claude.ai through `claude remote-control`.
    if "CLAUDE_CODE_ENVIRONMENT_KIND=bridge" in env:
        return "remote", None
    return "local", None


def jump(state):
    """Focus the Rex pane an open session runs in. Returns an error or None."""
    _, pane = where(state["pid"])
    if not pane:
        if remote := state.get("bridgeSessionId"):
            return f"not in a Rex tab: claude.ai/code/{remote}"
        return "it's open, but not in a Rex tab"
    try:
        focus = ["rex", "focus", pane]
        done = subprocess.run(focus, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return "it's open, but rex isn't on the PATH"
    return done.stderr.strip().split("\n")[0] if done.returncode else None


def stop(state):
    """Ask an open session's claude process to exit. Returns an error or None."""
    pid = state["pid"]
    ps = ["ps", "-o", "command=", "-p", str(pid)]
    command = subprocess.run(ps, capture_output=True, text=True, check=False).stdout
    if "claude" not in command:
        return "its process is already gone"
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError as error:
        return error.strerror
    return None


def find(target, root=PROJECTS):
    found = transcripts(root)
    ids = [i for i in found if i.startswith(target)] if len(target) >= 6 else []
    if not ids:
        ids = [i for i, p in found.items() if Session(p).name.lower() == target.lower()]
    if len(ids) != 1:
        sys.exit(f"{len(ids)} threads match {target!r}")
    return Session(found[ids[0]])


def score(session):
    """Messages sent, halved for every two weeks since the last one."""
    days = session.age / timedelta(days=1)
    return session.prompts * 0.5 ** (days / HALF_LIFE_DAYS)


def worth_pinning(pins, sessions=None):
    pinned = {p.get("local") for p in pins}
    dismissed = read_json(DISMISSED, {})
    picks = []
    if sessions is None:
        sessions = map(Session, transcripts().values())
    for s in sessions:
        seen = dismissed.get(s.id)
        hidden = seen and s.last <= datetime.fromisoformat(seen)
        if s.id not in pinned and s.prompts >= MIN_MESSAGES and not hidden:
            picks.append(s)
    return sorted(picks, key=score, reverse=True)[:SUGGESTIONS]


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
    return pin


def pin_session(pins, session, title=None):
    cwd = session.cwd or str(Path.home())
    title = title or session.custom or short_name(session.name)
    return pin_thread(pins, title, session.id, session.remote, cwd)


def unpin(pins, pin):
    """Returns True if the thread only existed in the backup, now archived."""
    backup = transcripts(BACKUP).get(pin.get("local"))
    only_copy = backup and pin["local"] not in transcripts()
    if only_copy:
        move(backup, ARCHIVE)
    elif backup:
        # Only the extra links go; the thread itself stays in projects/.
        for part in parts(backup):
            shutil.rmtree(part) if part.is_dir() else part.unlink()
    pins.remove(pin)
    save(pins)
    return bool(only_copy)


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
        pin = pin_session(pins, find(args.thread), args.title)
    elif args.remote:
        if not args.remote.startswith("session_"):
            sys.exit("--remote takes a session_... ID")
        pin = pin_thread(pins, args.title, None, args.remote, None)
    else:
        pin = pin_thread(pins, args.title, *current_session())
    show(pins.index(pin) + 1, pin)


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
    if unpin(pins, pin):
        print("its transcript was only in the pin backup; moved to the archive")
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
    resume(match_pin(pins, target))


def resume(pin):
    local = pin.get("local")
    if not local:
        sys.exit(f"not on this machine: https://claude.ai/code/{pin['remote']}")
    if state := running().get(local):
        sys.exit(jump(state))
    if local not in transcripts():
        backup = transcripts(BACKUP).get(local) or transcripts(ARCHIVE).get(local)
        if not backup:
            sys.exit(f"transcript is gone: {local}")
        bring_back(backup)
    if os.path.isdir(pin["cwd"]):
        os.chdir(pin["cwd"])
    sys.stdout.flush()
    os.execvp("claude", ["claude", "--resume", local])


def interactive():
    return sys.stdin.isatty() and sys.stdout.isatty()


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
    for s in picks:
        print(s.row())
    if not picks:
        print("nothing to suggest")


def cmd_clean(args):
    expire()
    pins = load()
    refresh(pins)
    keep = {p.get("local") for p in pins} | set(running())
    keep.add(os.environ.get("CLAUDE_CODE_SESSION_ID"))
    old = [Session(p) for i, p in transcripts().items() if i not in keep]
    old = [s for s in old if s.age >= timedelta(days=args.days)]
    # Busiest first, so one worth pinning isn't buried.
    old.sort(key=lambda s: s.prompts, reverse=True)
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
    print(f"archived {len(old)}, to be deleted in {ARCHIVE_DAYS} days")
    print("bring one back with: pins restore <name>")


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
        if interactive():
            return browse(archive=True)
        for s in archived:
            print(s.row())
        return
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


# --- browser ------------------------------------------------------------------


class Row:
    def __init__(self, session=None, pin=None):
        self.session, self.pin = session, pin
        self.id = session.id if session else pin.get("local") or pin["remote"]
        self.name = pin["title"] if pin else session.name


def wrap_keys(keys, width):
    lines = [""]
    for key in keys.split(" "):
        joined = f"{lines[-1]}  {key}".strip(" ")
        if lines[-1] and len(joined) > width:
            lines.append(key)
        else:
            lines[-1] = joined
    return [line.replace("\xa0", " ") for line in lines]


class Browser:
    """The full-screen list. Every change is saved right away and can be undone."""

    # Non-breaking spaces keep each key with its label when the row wraps.
    KEYS = (
        "enter\xa0open p\xa0pin/unpin r\xa0rename a\xa0close/archive x\xa0hide "
        "u\xa0undo tab\xa0archived q\xa0quit"
    )
    ARCHIVE_KEYS = "enter\xa0restore u\xa0undo tab\xa0back q\xa0quit"

    def __init__(self, archive=False):
        self.archive = archive
        self.selected, self.top = 0, 0
        self.message = ""
        self.undos = []
        self.pins = []
        self.cache = {}
        self.sessions = {}
        self.follow = None  # thread to keep selected when the order changes
        expire()
        self.reload()

    def read(self, path):
        """Threads are only read again when their file has changed."""
        stat = path.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
        if self.cache.get(path, (None,))[0] != stamp:
            self.cache[path] = (stamp, Session(path))
        return self.cache[path][1]

    def reload(self):
        before = self.sessions
        self.sessions = {i: self.read(p) for i, p in transcripts().items()}
        self.archived = [self.read(p) for p in transcripts(ARCHIVE).values()]
        self.archived.sort(key=lambda s: s.last, reverse=True)
        self.dates = read_json(ARCHIVED, {})
        self.live = running()
        # In place, since undo steps hold on to this list.
        self.pins[:] = load()
        ids = [p.get("local") for p in self.pins]
        if any(before.get(i) is not self.sessions.get(i) for i in ids):
            refresh(self.pins)

    def tick(self):
        if self.rows:
            self.follow = self.rows[self.selected].id
        try:
            self.reload()
        except (OSError, ValueError):
            pass  # a file moved or was half-written; the next tick gets it

    def sections(self):
        if self.archive:
            return [("ARCHIVED", [Row(s) for s in self.archived])]
        backups = transcripts(BACKUP)
        pinned = []
        for pin in self.pins:
            session = self.sessions.get(pin.get("local"))
            if not session and pin.get("local") in backups:
                session = Session(backups[pin["local"]])
            pinned.append(Row(session, pin))
        oldest = datetime.min.replace(tzinfo=timezone.utc)
        pinned.sort(key=lambda r: r.session.last if r.session else oldest, reverse=True)
        shown = {row.id for row in pinned}
        opened = [r for r in pinned if r.id in self.live]
        opened += [
            Row(s)
            for i, s in self.sessions.items()
            if i in self.live and i not in shown
        ]
        opened.sort(key=lambda r: r.session.last if r.session else oldest, reverse=True)
        closed = [s for i, s in self.sessions.items() if i not in self.live]
        return [
            ("OPEN", opened),
            ("PINNED", [r for r in pinned if r.id not in self.live]),
            ("SUGGESTED", [Row(s) for s in worth_pinning(self.pins, closed)]),
        ]

    # Drawing

    def run(self, screen):
        self.screen = screen
        curses.curs_set(0)
        curses.use_default_colors()
        bright = 8 if curses.COLORS >= 16 else 0
        curses.init_pair(1, curses.COLOR_YELLOW + bright, -1)
        curses.init_pair(2, curses.COLOR_BLUE + bright, -1)
        while True:
            self.draw()
            screen.timeout(REFRESH_SECONDS * 1000)
            key = screen.getch()
            if key == -1:
                self.tick()
                continue
            self.message = ""
            if key in (ord("q"), 27):
                return None
            if chosen := self.press(key):
                return chosen

    def put(self, y, x, text, style=0):
        height, width = self.screen.getmaxyx()
        if 0 <= y < height and x < width - 1:
            self.screen.addnstr(y, x, text, width - 1 - x, style)

    def draw(self):
        yellow, blue = curses.color_pair(1), curses.color_pair(2)
        self.screen.erase()
        height, width = self.screen.getmaxyx()
        self.rows, lines, at = [], [], 0
        for title, rows in self.sections():
            lines += [("", 0, None)] if lines else []
            lines.append((f" {title}", blue | curses.A_BOLD, None))
            lines += [("   nothing here", curses.A_DIM, None)] if not rows else []
            for row in rows:
                lines.append(("", 0, row))
                self.rows.append(row)
        ids = [row.id for row in self.rows]
        if self.follow in ids:
            self.selected = ids.index(self.follow)
        self.follow = None
        self.selected = max(0, min(self.selected, len(self.rows) - 1))
        keys = self.ARCHIVE_KEYS if self.archive else self.KEYS
        opened = self.rows and self.rows[self.selected].id in self.live
        keys = keys.replace("close/archive", "close" if opened else "archive")
        keys = wrap_keys(keys, width - 3)
        self.message_row = height - 1 - len(keys)
        self.page = max(1, self.message_row - 1)
        if self.rows:
            row = self.rows[self.selected]
            at = next(i for i, line in enumerate(lines) if line[2] is row)
        # Keep the selection, and the heading above the first row, in view.
        low = 0 if self.selected == 0 else at
        self.top = min(self.top, low)
        self.top = max(self.top, at - self.page + 1, 0)

        column = max(18, min(40, width - 50))
        for y, (text, style, row) in enumerate(lines[self.top : self.top + self.page]):
            if not row:
                self.put(y, 0, text, style)
                continue
            current = self.rows and row is self.rows[self.selected]
            name = row.name if len(row.name) <= column else row.name[: column - 1] + "…"
            self.put(y, 1, "›" if current else " ", yellow)
            self.put(y, 3, name, yellow | curses.A_BOLD if current else 0)
            detail = "other machine"
            if s := row.session:
                detail = f"{ago(s.age):>8}  {s.prompts:>4} msgs"
                if self.archive and s.id in self.dates:
                    detail += f"  deletes in {days_left(self.dates, s.id)}d"
                if state := self.live.get(s.id):
                    status = "working" if state.get("status") == "busy" else "idle"
                    detail += f"  {where(state['pid'])[0]:<6}  {status}"
                    detail += ", pinned" if row.pin else ""
            self.put(y, column + 4, detail, 0 if current else curses.A_DIM)
        self.put(self.message_row, 1, self.message, yellow)
        for y, line in enumerate(keys, self.message_row + 1):
            self.put(y, 1, line, curses.A_DIM)
        self.screen.refresh()

    # Keys

    def press(self, key):
        half = self.page // 2
        moves = {
            ord("j"): 1,
            curses.KEY_DOWN: 1,
            ord("k"): -1,
            curses.KEY_UP: -1,
            4: half,  # ctrl-d
            21: -half,  # ctrl-u
            ord("g"): -len(self.rows),
            ord("G"): len(self.rows),
        }
        if key in moves:
            self.selected += moves[key]
        elif key == ord("\t"):
            self.archive = not self.archive
            self.selected = self.top = 0
        elif key == ord("u"):
            self.undo()
        elif self.rows:
            row = self.rows[self.selected]
            if key in (10, 13, curses.KEY_ENTER):
                return self.restore(row) if self.archive else self.open(row)
            actions = {
                "p": self.pin,
                "a": self.stow,
                "x": self.hide,
                "r": self.rename,
            }
            action = actions.get(chr(key)) if 0 < key < 256 else None
            if action and not self.archive:
                action(row)
        return None

    def did(self, message, undo):
        self.message = f"{message}  (u to undo)"
        self.undos.append((message, undo))

    def undo(self):
        if not self.undos:
            self.message = "nothing to undo"
            return
        message, undo = self.undos.pop()
        undo()
        self.message = f"undone: {message}"

    def open(self, row):
        if not row.session:
            self.message = f"not on this machine: claude.ai/code/{row.pin['remote']}"
        elif row.id in self.live:
            self.message = jump(self.live[row.id]) or f"jumped to {row.name}"
        else:
            cwd = row.session.cwd or str(Path.home())
            return row.pin or {"local": row.id, "cwd": cwd}
        return None

    def unpin(self, session_id):
        for pin in [p for p in self.pins if p.get("local") == session_id]:
            unpin(self.pins, pin)

    def repin(self, pin, index):
        self.pins.insert(index, pin)
        save(self.pins)
        if pin.get("local"):
            back_up(pin["local"])

    def pin(self, row):
        if not row.pin:
            pin_session(self.pins, row.session)
            self.did(f"pinned {row.name}", lambda: self.unpin(row.id))
            return
        index = self.pins.index(row.pin)
        if unpin(self.pins, row.pin):
            self.reload()
        self.did(f"unpinned {row.name}", lambda: self.repin(row.pin, index))

    def stow(self, row):
        if row.id in self.live:
            self.close(row)  # it can be archived once closed
            return
        if not row.session:
            self.message = f"can't archive: {row.name} isn't on this machine"
            return
        index = self.pins.index(row.pin) if row.pin else None
        stowed = row.pin and unpin(self.pins, row.pin)
        if not stowed:
            move(row.session.path, ARCHIVE)

        def undo():
            move(transcripts(ARCHIVE)[row.id], PROJECTS)
            if row.pin:
                self.repin(row.pin, index)
            self.reload()

        self.reload()
        self.did(f"archived {row.name}", undo)

    def restore(self, row):
        path = bring_back(row.session.path)

        def undo():
            move(path, ARCHIVE)
            self.reload()

        self.reload()
        self.did(f"restored {row.name}", undo)

    def hide(self, row):
        if row.pin:
            self.message = "that's a pin; p unpins it"
            return
        before = read_json(DISMISSED, {})
        dismiss([row.session])
        self.did(f"hid {row.name}", lambda: write_json(DISMISSED, before))

    def rename(self, row):
        if not row.session or row.id not in self.sessions:
            self.message = "its transcript isn't here to rename"
            return
        name = self.ask("name: ", row.name)
        if not name or name == row.name:
            return
        auto = read_json(name_file(row.id), {}).get("auto", False)
        self.set_name(row, name)
        self.did(f"renamed to {name}", lambda: self.set_name(row, row.name, auto))

    def set_name(self, row, name, auto=False):
        set_name(self.sessions[row.id], name, auto)
        self.sessions[row.id].custom = name
        for pin in self.pins:
            if pin.get("local") == row.id:
                pin["title"] = pin["name"] = name
                save(self.pins)

    def close(self, row):
        state = self.live[row.id]
        if state.get("status") == "busy" and not self.confirm(
            f"Claude is still working in {row.name}. Close it? y/n"
        ):
            return
        error = stop(state)
        self.message = (
            f"can't close {row.name}: {error}" if error else f"closing {row.name}"
        )
        # Usually gone within a second; if not, a later refresh catches it.
        curses.napms(800)
        self.tick()
        self.follow = None

    def confirm(self, question):
        self.message = question
        self.draw()
        self.message = ""
        self.screen.timeout(-1)
        return self.screen.getch() == ord("y")

    def ask(self, label, text):
        """A one-line editor on the message row. Escape cancels."""
        curses.curs_set(1)
        self.screen.timeout(-1)
        while True:
            y = self.message_row
            self.screen.move(y, 0)
            self.screen.clrtoeol()
            self.put(y, 1, label + text, curses.color_pair(1))
            key = self.screen.get_wch()
            if key in ("\n", "\r", "\x1b"):
                curses.curs_set(0)
                return text.strip() if key != "\x1b" else None
            if key in ("\x7f", "\b", curses.KEY_BACKSPACE):
                text = text[:-1]
            elif key == "\x15":  # ctrl-u
                text = ""
            elif isinstance(key, str) and key.isprintable():
                text += key


def browse(archive=False):
    os.environ.setdefault("ESCDELAY", "25")
    locale.setlocale(locale.LC_ALL, "")
    if chosen := curses.wrapper(Browser(archive).run):
        resume(chosen)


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
    if not argv:
        return browse() if interactive() else cmd_list(None)
    if argv[0] not in commands.choices and not argv[0].startswith("-"):
        return open_pin(" ".join(argv))
    args = parser.parse_args(argv)
    args.run(args)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
