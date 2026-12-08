# Architecture

`skill-tickets` is a Claude Code skill that gives any repository a local
ticket system for long-running, ordered work. The skill carries the whole
specification, the scripts and the hooks. A project that uses it carries only
its tickets and a thin rule.

This document describes the target design. [Open decisions](#open-decisions)
lists what is not settled.

- [Division of responsibility](#division-of-responsibility)
- [Skill repository layout](#skill-repository-layout)
- [Project layout](#project-layout)
- [Invocations](#invocations)
- [Ticket file](#ticket-file)
- [States](#states)
- [Ledger](#ledger)
- [Dependencies and batches](#dependencies-and-batches)
- [Taking a ticket](#taking-a-ticket)
- [The context ticket](#the-context-ticket)
- [Storage and commits](#storage-and-commits)
- [History](#history)
- [Worktrees](#worktrees)
- [Versioning](#versioning)
- [Enforcement](#enforcement)
- [Open decisions](#open-decisions)

## Division of responsibility

| Lives in the skill | Lives in the project |
|---|---|
| The format, states, taking procedure and commit rules | Tickets and the ledger |
| Scripts that check and change tickets | A thin, generated rule that makes the skill ambient |
| Hooks that run the checks | Nothing else |

The project holds no copy of the specification, no templates, no
configuration file and no project-specific addendum. Project facts that
matter to agents belong in the project's own rules or `AGENTS.md`, or in a
ticket body. The skill is the single source of truth for how tickets work, so
every project using it follows the same rules.

## Skill repository layout

```
SKILL.md          trigger conditions, a short model, pointers to references
references/       the specification split by topic: format, states, taking
                  and batches, working, ledger, commits, worktrees
scripts/tickets   the CLI; see references/commands.md
scripts/tickets-stop.sh
                  the Stop hook wrapper
templates/        files the script renders: rule.md, ticket.md, todo.md,
                  ticket-context.md
references/commands.md
                  the CLI reference
VERSION           the skill's semantic version
AGENTS.md         versioning policy and contribution rules
ARCHITECTURE.md   this document
```

`SKILL.md` stays small because it is loaded whenever the skill triggers. The
references are read on demand. Nothing is injected at load time; the agent
reads `TODO.md` when it needs the ledger.

## Project layout

```
.claude/rules/tickets.md   thin rule, written once by `init`
.tickets/
  TODO.md                  the ledger
  <slug>.md                one file per ticket
  archive/                 finished tickets that left the root
```

## Invocations

The skill is invoked explicitly, never ambiently:

- `/tickets init` — create `.tickets/`, `TODO.md` and the thin rule; the one
  place where the storage mode is chosen.
- `/tickets take <slug>` — claim a ticket and its batch, then bind this
  worktree to the ticket.
- A plain-language request such as "do ticket foo-bar" maps to `take`.
- The remaining operations — `new`, `block`, `done`, `release`, `lint`,
  `archive` — are plain script calls.

## Ticket file

A ticket is one markdown file named by its slug: a plain, descriptive,
lowercase, hyphenated name. The slug never changes after creation, because the
ledger, dependency links and artifact links point at it.

Frontmatter fields:

- `title` — one line, always double-quoted, because titles commonly contain
  `: ` which is a parse error in an unquoted YAML scalar.
- `state` — see [States](#states).
- `session` — a Claude Code session id. Absent in `backlog`; the working
  session in `inprogress`; the last session that worked on the ticket in
  `blocked` and `done`.
- `depends` — the slugs of the tickets this one depends on; see
  [Dependencies and batches](#dependencies-and-batches).
- `tickets-version` — the skill version that last wrote the file. See
  [Versioning](#versioning).

The frontmatter is the authority for a ticket's state. The body carries
context, dependencies, blocks and artifacts:

- an optional `# TOC` section, an optional `# dependencies` section, then an H1
  equal to the title with free-form prose: what the ticket is for, what counts
  as finished, and context a later session needs;
- `## Tasks` — the agent's own checklist;
- `## Stage N: <name>` — prose on a complex idea that arose during the work,
  written when the idea exists;
- `## Blocked` — present exactly while the state is `blocked`; each block is a
  `###` subsection saying what is needed, from whom, and how to tell it is
  resolved;
- `## Artifacts` — links to deliverables, each added as soon as the artifact
  exists.

## States

| State | Meaning | `session` |
|---|---|---|
| `backlog` | Known work that nobody has started. | absent |
| `inprogress` | A session is working on it now. | the working session |
| `blocked` | Work cannot continue until something outside the agent's reach is resolved. | the last session that worked on it |
| `done` | Finished; deliverables are linked. | the last session that worked on it |

Transitions:

- `backlog` → `inprogress`: a session takes the ticket.
- `inprogress` → `blocked`: the session writes `## Blocked` and stops.
- `blocked` → `inprogress`: a session takes the ticket once every block is
  resolved; the taking commit removes the resolved blocks.
- `inprogress` → `done`: the work is finished.
- `inprogress` → `backlog`: a session gives the ticket up unfinished. It
  removes `session` and records in the body what is already done.

`done` is final. Follow-up work is a new ticket.

A ticket is never left `inprogress` when its session ends: the session
finishes, blocks or releases it first.

## Ledger

`TODO.md` carries the version stamp in its frontmatter and two sections.
`## Open` lists every ticket that is not done in priority order; the first
entry is the next ticket to take. `## Done` lists finished tickets, newest
first. An entry is one line, the slug as link text followed by `·` and the
ticket's state:

```markdown
- [store-engine-seam](store-engine-seam.md) · backlog
```

Position in `## Open` is the order, so reprioritizing is moving a line. A
ticket that becomes `done` moves to the top of `## Done`. Every state change
updates the ledger line in the same commit as the ticket file.

## Dependencies and batches

A ticket that depends on other tickets carries them in the `depends`
frontmatter list, which the scripts read. The body keeps a `# dependencies`
section for the human: one bullet per dependency, with a link and a
one-or-two-sentence reason why *this* ticket needs *that* one.

A ticket and its unfinished dependencies, transitively, form a batch. The
dependencies are real prerequisites, so a batch is taken whole and worked in
one session. Within the batch, each ticket keeps its own lifecycle: finish,
block or release each one separately, and record any wait on a batch mate in
the ticket body.

The batch is a directed acyclic graph, so the session can schedule it. See
[Open decisions](#open-decisions) for how work inside a batch is parallelized.

## Taking a ticket

`scripts/tickets take` implements the procedure:

1. Read the ticket's frontmatter as it is on disk.
2. Proceed only if the state is `backlog`, or `blocked` with every block
   resolved. A ticket `inprogress` under another session stays with that
   session; if that session looks dead, ask the human.
3. Read the session id from `$CLAUDE_CODE_SESSION_ID`.
4. Resolve `# dependencies`. A `done` dependency is satisfied. A dependency
   `inprogress` under another session is waited on. Every other dependency
   joins the batch, following their own dependencies transitively.
5. Commit the claim for the whole batch in one commit: each ticket gets
   `state: inprogress` and the session id, and every ledger line changes. The
   commit comes before any other work, so the claim is visible to every other
   session. The commit contains only the paths the script touched.
6. Work the batch in this session.

An agent asked to pick the next ticket takes the first `backlog` entry of
`## Open`, batch and all.

## The context ticket

A session often works in the context of a ticket without being asked to
finish it: the user names a ticket, then steers the session towards whatever
slice of it matters right now. The context ticket reaches the session through
the worktree's `.claude/rules/ticket.md`, which Claude Code loads on its own;
its text carries the ticket and how to read it:

- the ticket is background; the session's goal is what the user asks for;
- completing a task of the ticket, or deciding the work done already
  satisfies a requirement of it, means ticking the task and linking the
  artifact — not changing the ticket's state;
- the state changes only when the session is finishing, blocking or releasing
  the ticket.

Claim and commitment are separate. Taking a ticket commits it to this
session, so no other session touches it; it does not oblige this session to
finish it. The `blocked` and release transitions cover the partial outcomes.

## Storage and commits

The skill detects the storage mode from the filesystem:

- **Nested repository** — `.tickets/.git` exists. The directory is its own
  repository, excluded from the project repository through
  `.git/info/exclude`. Ticket commits go on the branch checked out there. This
  suits a project whose repository the user does not administer, and it keeps
  ticket state shared across all of the project's worktrees.
- **In-project** — `.tickets/` is tracked by the project repository. Ticket
  commits follow the project's own commit rules, and the skill does not commit
  on a branch the user's rules protect. Ticket state rides the branch; see
  [Worktrees](#worktrees).

`init` makes the choice once, by creating or not creating the nested
repository.

One state transition is one commit: the ticket file and its ledger line
together. Commit messages carry no issue-tracker keys and no attribution
trailers. Nothing is pushed unless the human asks. The message forms are in
[History](#history).

## History

The ticket state is versioned in git, and the history is the system's record:
the life of a ticket — appearing in `backlog`, being claimed, blocking,
being released, being finished — must be readable straight from the log of
the repository that holds `.tickets/`, with no other source needed. This is
why one state transition is one commit, why the ledger line moves in the same
commit as the ticket file, and why `lint` treats a dangling state as a defect:
a broken invariant is not just a wrong file, it is a hole in the record.

The subject forms follow the storage mode:

- **Nested repository** — a short imperative naming the ticket by slug, such
  as `take store-engine-seam` or `block store-engine-seam on human review`.
  In a repository that holds only tickets, the subject needs no namespace.
- **In-project** — the same imperative under an `ai(ticket):` prefix, such as
  `ai(ticket): take store-engine-seam`, so ticket commits are separable from
  the project's own history by subject alone.

Ticket creation and archiving are transitions too, and get the same treatment:
a ticket appears with its `new` commit and leaves the root with its `archive`
commit, so the log covers the whole life from creation to the archive move.

## Worktrees

Ticket state is coordination state, and the two storage modes share it
differently:

- **Nested repository** — `.tickets/` is untracked by the project, so it
  exists only in the main checkout. Scripts locate it from any worktree by
  walking up from the working directory, then following
  `git rev-parse --git-common-dir` to the main worktree. Every session
  reads and writes the same files, so a claim is visible everywhere; the
  script commits by pathspec under a lock, so concurrent sessions sharing
  one working copy never stage each other's files. This is the mode for
  multi-worktree work.
- **In-project** — `.tickets/` is tracked, so ticket state rides the branch:
  claims made on a feature branch are visible to the sessions of that
  worktree, and propagate to other branches by merging, ledger conflicts
  included. This mode suits a single-checkout project or a project whose
  ticket commits land on an integration branch quickly.

No symlink, copy or synchronization is involved in either mode.

A worktree created for a ticket claims that ticket: the `take` of the batch
and the worktree creation are one step, so no other session can take it.
Taking writes a worktree-local rule file, `.claude/rules/ticket.md`, naming
the claimed slugs and saying the worktree exists to work on them. Claude Code
loads that file into every session started in the worktree, so the session
learns its context ticket without being told. The file is untracked and is
not required for the claim, which the frontmatter and the claim commit
already carry. A session can also work on a ticket without a worktree: the
invocation itself names the ticket, and a session that took a ticket finds it
by its own session id in the frontmatter.

Finding where a claimed ticket is being worked on is derivable, not stored.
The frontmatter says the ticket is `inprogress` and names the owning session,
but not the location. To locate the work, list the project repository's
worktrees with `git worktree list --porcelain` and read each one's
`ticket.md`. The file lives inside the worktree, so removing the worktree
removes the reference to it, and the scan carries no state that can drift. A
ticket claimed without a worktree leaves only the frontmatter to go on;
peeking at such work means asking the session that holds it. The frontmatter
stays the authority: a `ticket.md` naming a ticket the frontmatter says is
free is a leftover, not a claim.

## Versioning

The skill follows semantic versioning, recorded in the `VERSION` file. A major
version changes the format in a way that needs migration, a minor version adds
an optional field or a script command, and a patch version fixes bugs or prose.
`AGENTS.md` states the policy.

Every markdown file the skill writes — tickets, `TODO.md` and the generated
rule — carries `tickets-version` in its frontmatter, set to the skill version
at the time of writing. `lint` compares the stamp's major version with the
skill's and reports files that need migration.

## Enforcement

Prose rules cover only judgment: what a block says, when a ticket is finished,
how to split work. Mechanical rules are checked by `scripts/tickets lint`:

- every ticket appears in the ledger exactly once, with the state its
  frontmatter holds;
- `## Blocked` exists exactly while the state is `blocked`;
- `session` is present exactly in the states that require it;
- every ticket referenced in a body is listed in that ticket's `depends`
  list;
- the version stamp is present and its major version matches the skill's.

The hooks ship in the skill's own `SKILL.md` frontmatter, so installing the
skill registers them:

- `Stop` runs `lint` and warns about `inprogress` tickets owned by the ending
  session.

The generated rule in `.claude/rules/tickets.md` is about ten lines. It makes
two requirements ambient even when the user does not mention tickets: ticketed
work is taken, never invented ad hoc, and no ticket is left `inprogress` when a
session ends. `init` writes it once and never overwrites it, so a project may
add its own lines.

## Open decisions

- **Parallel batches.** The orchestrating session holds the claim and is the
  only writer of tickets, the ledger and ticket commits. It sorts the batch
  into layers of tickets whose dependencies are done, runs one subagent per
  ticket of a layer in an isolated worktree, and lands each layer before
  starting the next. Undecided: whether subagents commit in their worktrees or
  hand diffs to the orchestrator; whether an optional `touches:` hint serializes
  tickets that edit the same files; how isolated worktrees fit the user's
  worktree rules.
- **Ticket table of contents.** Whether tickets carry a `# TOC` section, and
  past what heading count.
- **`## Stage` sections.** Whether they stay distinct from findings and
  decisions.
- **Ledger.** Whether the state suffix is generated from frontmatter, leaving
  only order as hand-kept data.
- **Blocked on the human.** Whether waiting for the human gets its own state,
  so one search lists what needs them.
- **Dropping work.** A state or transition for tickets that become irrelevant.
- **Dead sessions.** Timestamps such as when a ticket was taken and last
  updated, so a stale `inprogress` is detectable.
- **Archive.** The directory layout and a slug-only link form that survives
  moving files.
- **Packaging.** A plain skill, or a plugin that bundles the skill, hooks and
  script.
- **In-project storage.** How ticket commits satisfy a rule that forbids
  commits on the protected branch.
