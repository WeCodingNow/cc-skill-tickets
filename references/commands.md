# Command reference

`scripts/tickets` — Python 3, standard library only. Every command locates
the working `.tickets/` on its own: it walks up from the working directory,
then follows `git rev-parse --git-common-dir` to the main worktree's copy.
Nested storage therefore shares one copy across all of the project's
worktrees; in-project storage rides the branch, so a worktree sees the
claims of its own branch. All mutations take an exclusive lock on
`.tickets/.lock` and commit by pathspec, so concurrent sessions sharing one
working copy never stage each other's files. Every commit message is the
subject given in the command sections below under an `ai(tickets):` prefix:
`ai(tickets): take <slug>`.

Session id resolution, wherever a command needs one: `--session ID`, else
`$CLAUDE_CODE_SESSION_ID`.

The ticket file's directory follows its state: backlog tickets
sit in the root, `blocked` in `blocked/`, `inprogress` in `in-progress/`,
`done` in `done/`. Every
command that changes the state moves the file and rewrites the ticket links
and the moved file's `../` links so they resolve from the new location.

- [init](#init)
- [new](#new)
- [take](#take)
- [done](#done)
- [block](#block)
- [release](#release)
- [lint](#lint)
- [ledger](#ledger)
- [where](#where)
- [version](#version)
- [stop-check](#stop-check)

## init

```
tickets init --nested|--in-project
```

Creates `.tickets/` with `TODO.md`, the thin rule at
`.claude/rules/tickets.md` (never overwritten), and `.tickets/.lock`.
`--nested` runs `git init` inside `.tickets/`, excludes `.lock` there and
`.tickets` in the parent repository. `--in-project` excludes
`.tickets/.lock` and `.claude/rules/ticket.md` in the project repository and
refuses nothing else — commits follow the same rules as every other
command. There is no re-init; the choice is permanent.

## new

```
tickets new <slug> "<title>" [--depends a,b]
```

Validates the slug (`[a-z0-9][a-z0-9-]*`), refuses an existing file, checks
that every `--depends` slug exists, writes the skeleton ticket and appends
the ledger line to the end of `## Open`. Commit: `new <slug>`. Move the
ledger line by hand to set the priority.

## take

```
tickets take <slug> [--session ID] [--bind|--no-bind]
```

Computes the batch: the ticket plus its `depends`, transitively. A `done`
dependency is satisfied; an `inprogress` dependency held by another session
aborts the take (wait, or ask the human if that session looks dead); a
`blocked` dependency with unresolved `###` sections aborts the take. Every
ticket in the batch becomes `inprogress` with the session id, the ledger
lines follow, one commit `take <slug>` carries it all. Then, when binding,
writes `.claude/rules/ticket.md` in the current worktree, one bullet per
batch ticket.

Binding is optional. Without a flag the script binds in a linked worktree
and does not bind in the main checkout, so a ticket taken there does not
orient later sessions in that checkout. `--bind` and `--no-bind` override
the default.

## done

```
tickets done <slug> [--session ID]
```

Refuses unless the ticket is `inprogress` under the calling session. Sets
`done`, moves the file to `.tickets/done/<slug>.md` and drops its ledger
line — a done ticket persists solely as its file. Commit: `done <slug>`.

## block

```
tickets block <slug> "<summary>" [--note "..."]
```

Refuses unless the ticket is `inprogress` under the calling session. Sets
`blocked`, writes a `## Blocked` section with a `### <summary>` subsection
carrying the note (or a placeholder telling the agent what the prose must
say), inserted before `## Artifacts` when that section exists. Commit:
`block <slug> on <summary>`.

## release

```
tickets release <slug> [--session ID]
```

Refuses unless the ticket is `inprogress` under the calling session. Sets
`backlog`, drops the session. The agent records in the body what is already
done. Commit: `release <slug>`.

## lint

```
tickets lint
```

Checks, one line per problem, exit 1 on any:

- every ticket file parses; state is valid; `session` present exactly in
  `inprogress`/`blocked`/`done`;
- the file sits in the directory its state maps to;
- `## Blocked` exists exactly while the state is `blocked`;
- the H1 equals the frontmatter title;
- the `tickets-version` stamp is present and its major matches the skill's;
- every `depends` entry exists, and the dependency graph has no cycles;
- `TODO.md` carries the stamp; every ticket that is not done appears exactly
  once, done tickets appear nowhere; ledger entries link through the file's
  current directory; no stray content outside `## Open`.

## ledger

```
tickets ledger
```

Regenerates `TODO.md` from the frontmatter: appends tickets missing from
the ledger to the end of `## Open`, drops entries whose ticket is done or
whose file is gone, reports both. No-op when already in sync.
Commit when it changes: `regenerate ledger`.

## where

```
tickets where <slug>
```

Lists the project repository's worktrees whose `.claude/rules/ticket.md`
names the slug. With no match, says who holds the claim (frontmatter) or
that the ticket is not claimed.

## version

Prints the skill version from `VERSION`.

## stop-check

The Stop hook entry point. Reads the hook JSON on stdin for `session_id`
(falls back to `$CLAUDE_CODE_SESSION_ID`), finds `inprogress` tickets owned
by that session, and exits 2 with a warning on stderr if any exist — the
session finishes, blocks or releases them before the turn ends. Exits 0
silently otherwise, including when no `.tickets/` exists.
