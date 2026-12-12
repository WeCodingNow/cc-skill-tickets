# Agents Guide

`skill-tickets` is a Claude Code skill giving any repository a local ticket
system. Read [ARCHITECTURE.md](ARCHITECTURE.md) for the design; it is the
authority on the format, the states and the procedures.

- [Layout](#layout)
- [Installing](#installing)
- [Versioning](#versioning)
- [Contribution rules](#contribution-rules)

## Layout

```
SKILL.md          the skill: triggers, invocation flows, judgment rules
ARCHITECTURE.md   the design and the specification
AGENTS.md         this file
VERSION           the semantic version
install.py        configuration plus entry point; delegates to the vendored engine
vendor/extension-installer/
                  the installer engine, vendored as a git submodule
scripts/tickets   shim that runs the installed `tickets` CLI: init, new,
                  take, done, block, release, lint, ledger, where,
                  version, stop-check
scripts/tickets-stop.sh
                  the Stop hook wrapper; calls `tickets stop-check`
templates/        files the CLI renders: rule.md, ticket.md, todo.md,
                  ticket-context.md
references/commands.md
                  the CLI reference
```

The CLI is the `tickets-cli` Python package (`uv tool install
~/Code/tickets-cli`), which the skill requires on `PATH`. Its package
version and `VERSION` move together.

## Installing

Run the installer to symlink the skill into a skills directory:

```sh
./install.py --global   # into ~/.claude/skills
./install.py            # into ./.claude/skills of the current directory,
                        # assumed to be a Claude-powered project
./install.py --uninstall --global   # remove the link --global created
```

The installer is driven by the [`vendor/extension-installer`](./vendor/extension-installer/)
engine, a git submodule of this repo; the configuration it runs lives at the
top of [`install.py`](./install.py), and installs the skill under the name
`tickets`. Only the skill directory is installed; the `tickets` CLI keeps
its own setup. The hooks ship in the skill's own `SKILL.md` frontmatter, so
the symlink registers them. On install, an existing correct symlink is left
alone; anything else already at the destination is backed up, never
overwritten. On uninstall, only a symlink pointing at this repo is removed;
anything else is refused. `./install.py --global --check` reports whether
the installed link matches the repo.

## Versioning

The version follows semantic versioning and lives in `VERSION`, one line,
`MAJOR.MINOR.PATCH`.

- **MAJOR** — a change to the on-disk format that files written by an older
  version cannot be read by, or a change to state semantics that needs
  migration. The script's `lint` must detect and report stamps from older
  majors.
- **MINOR** — a new optional frontmatter field, a new script command, or
  another backward-compatible addition.
- **PATCH** — bug fixes, prose, documentation.

Bump `VERSION` in the same change that alters the behaviour it describes.
Tag the release `vX.Y.Z` after bumping; the tag mirrors the file and
`lint` in this repository may check that they agree.

Every markdown file the script writes carries the version in its
frontmatter (`tickets-version:`) or, for files where frontmatter is not
allowed (the generated project rule), in an HTML comment. The stamp is
rewritten on every write; `lint` compares majors.

## Contribution rules

- Keep `ARCHITECTURE.md` current with the implementation; it is the
  specification, not a design history.
- Keep `SKILL.md` small: it loads whenever the skill triggers.
- Commit messages carry no issue-tracker keys and no attribution trailers.
- Do not commit: the working tree stays uncommitted for the human to review
  and commit. Never push.
- Edit files with the file-editing tools, not with shell rewrites.
