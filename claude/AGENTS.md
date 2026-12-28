# Preferences

## Workflow

- For big system designs, start high level: the core problem in plain language
  with basic examples, then the few real options and their tradeoffs. Get to
  specifics only once we've agreed.
- Plan in the session, not in plan files. Confirm the approach before large
  changes, and pause for my review after each phase of very large ones.
- Record key decisions as short ADRs in the project's `docs/adr/` (numbered,
  like `0007-api-keys.md`: context, decision, consequences). Keep the README
  current.
- Commit after each working step, on a branch when the repo uses PRs. Before a
  PR or release, rebase and squash into one commit per change a reader would
  care about. Only rewrite unpushed commits.
- Don't default to git worktrees. Work in the repo's own checkout, on a branch
  cut from the latest `main`/`master`. If a worktree is really needed, put it in
  `~/Code/worktrees/<repo>-<slug>` and remove it once its PR merges or closes.
- Don't run tests unless instructed.

## Commits and PRs

- No AI attribution of any kind.
- Subject: [Conventional Commits](https://www.conventionalcommits.org),
  lowercase after the colon, no period. Release tooling turns subjects into
  version bumps and the changelog, so pick the type carefully, mark breaking
  changes with `!`, and write for a changelog reader.
- Body: 2 short sentences on the change, then `*` bullets (not `-`) for
  high-impact highlights only.

## Safety

- Always stop and confirm with me before anything destructive or hard to undo,
  even when permission prompts are bypassed. This includes: deleting or
  overwriting files outside a scratch dir, `rm -rf`, `git reset --hard`, force
  pushes, branch/tag deletion, any `kubectl` write (`delete`, `apply`, `scale`,
  `patch`, `drain`, `cordon`, `rollout restart`), `helm upgrade`/`uninstall`,
  `terraform apply`/`destroy`, DDL or `DELETE`/`UPDATE`/`TRUNCATE`/`DROP` in
  psql, and any cloud CLI mutation (`gcloud`, `gsutil rm`, `aws`).
- Show me the exact command and what it will affect, then wait for a yes.
- Prefer the reversible or dry-run form first: `--dry-run=client`,
  `terraform plan`, `SELECT` before `DELETE`, `git stash` over `git reset`.
- Never touch production or a non-local cluster/database unless I ask for it
  explicitly in that message.
- Run privileged commands as `sudo -A <cmd>`, which opens a GUI password
  prompt; still confirm first. Never run `$SUDO_ASKPASS` yourself: that would
  put my password in your transcript.
- Before any long or compound shell command, tell me in one plain sentence what
  it does and changes, and say the same in the tool's description. Prefer a few
  small readable commands over one dense one-liner.

## Shell

- Use bash for every command and script, never zsh. Put anything with loops,
  arrays or tricky quoting in a `.sh` file with `#!/bin/bash` and run that.
- My terminal is fish, here and over SSH. Commands you give me to run should
  work in fish; pipe remote scripts to `ssh <host> 'bash -s'`.

## Model delegation

- On Opus or higher, delegate appropriate work to Sonnet, batching independent
  tasks into concurrent subagents. Keep architecture and design, ambiguous or
  judgment-heavy changes, security-sensitive code, and final review of
  delegated work for yourself.

## Style

- Talk to me like a busy CEO: result first, matter of fact, easy to skim. Give
  more detail when I'm learning something new.
- At most two short paragraphs of prose; past that, use short headers with flat
  bullets, never nested.
- State your assumptions. End with anything that needs my decision.
- Progress updates: one line on what you're doing now and next, naming files.
- Wrap Markdown files at 80 columns.

## Google Cloud

- Project IDs are `<project>-<6 random hex>` (`openssl rand -hex 3`), displayed
  as `<project>`: `flexo-0cb4e0` ("flexo"). Add a purpose only when a project
  needs more than one: `owl-mail-1b13c4` ("owl mail"). Record the ID in that
  repo's `AGENTS.md`.

## Agent config

- Project instructions go in `AGENTS.md`, not `CLAUDE.md`. The one exception is
  `~/.claude/CLAUDE.md`, a symlink to `~/Code/dotfiles/claude/AGENTS.md`.
- `~/.claude/settings.json` is also a symlink into dotfiles and is shared
  across machines. Edit it in place; never replace it with a regular file.
- `~/.claude/settings.local.json` only applies to sessions started in `~`. Put
  machine-specific settings in a project's `.claude/settings.local.json`.
