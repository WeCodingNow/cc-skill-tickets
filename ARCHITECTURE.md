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
- [Sessions](#sessions)
- [States](#states)
- [Ledger](#ledger)
- [Dependencies and batches](#dependencies-and-batches)
- [Taking a ticket](#taking-a-ticket)
- [The context ticket](#the-context-ticket)
- [Storage and commits](#storage-and-commits)
- [History](#history)
- [Human changes](#human-changes)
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
scripts/tickets   shim that runs the installed `tickets` CLI; see
                  references/commands.md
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
  <slug>.md                backlog tickets
  in-progress/             tickets a session is working on
  blocked/                 tickets waiting on something outside the agent's reach
  done/                    finished tickets
```

## Invocations

The skill is invoked explicitly, never ambiently:

- `/tickets init` — create `.tickets/`, `TODO.md` and the thin rule; the one
  place where the storage mode is chosen.
- `/tickets take <slug>` — claim a ticket and its batch, then bind this
  worktree to the ticket.
- A plain-language request such as "do ticket foo-bar" maps to `take`.
- The remaining operations — `new`, `block`, `done`, `release`, `lint`,
  `ledger` — are plain script calls.

## Ticket file

A ticket is one markdown file named by its slug: a plain, descriptive,
lowercase, hyphenated name. The slug never changes after creation, because the
ledger, dependency links and artifact links point at it.

Frontmatter fields:

- `title` — one line, always double-quoted, because titles commonly contain
  `: ` which is a parse error in an unquoted YAML scalar.
- `state` — see [States](#states).
- `session` — the sessions that worked on the ticket: absent until the first
  one takes it, then a single id or a list of ids; see
  [Sessions](#sessions).
- `taken-at` — short hash of the checkout's `HEAD` when the ticket was first
  taken. Written by `take`, never changed by later commits, kept across
  `block` and the take that unblocks, dropped by `release`. Absent outside a
  git repository.
- `done-at` — short hash of the commit that carries the work, written by
  `done`. A commit cannot name itself, so with in-project storage, where the
  `done` commit lands on the same branch, the hash is that of the nearest
  commit below it that is not an `ai(tickets):` commit. With nested storage
  it is the checkout's `HEAD`. Dropped by `release`.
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

## Sessions

`session` lets a reader trace a ticket back to the Claude Code sessions that
worked on it, so that the conversation behind a piece of work can be looked
up from the ticket. One session is a scalar, several are a list, oldest
first:

```yaml
session: 7f3a9c1e
session:
  - 4d2b80aa
  - manual
  - 7f3a9c1e
```

- An entry is a Claude Code session id, or `manual`: a human acting on the
  ticket through the CLI.
- Every state change appends the acting session. An id already in the list
  moves to the end, so each id appears once and its position is the time of
  its latest action. A human changing the state of `[s2, manual, s1]` leaves
  `[s2, s1, manual]`.
- The order is weak. The last entry is taken as the session that last worked
  on the ticket, and as the owner of an `inprogress` ticket. Parallel
  sessions can interleave, so nothing requires the order to be exact.
- The CLI reads the acting session from `--session`, else from
  `$CLAUDE_CODE_SESSION_ID`, which an agent's shell carries; with neither,
  the caller is a human and the session is `manual`. `manual` may finish,
  block or release an `inprogress` ticket owned by any session; every other
  session acts only on a ticket it owns.
- `release` keeps the list, so a ticket in `backlog` that was worked on
  before still names those sessions.

## States

| State | Meaning | `session` |
|---|---|---|
| `backlog` | Known work that nobody has started, or that was released. | absent until the ticket has been worked on |
| `inprogress` | A session is working on it now. | the sessions so far; the working session is last |
| `blocked` | Work cannot continue until something outside the agent's reach is resolved. | the sessions so far |
| `done` | Finished; deliverables are linked. | the sessions so far |

Transitions:

- `backlog` → `inprogress`: a session takes the ticket.
- `inprogress` → `blocked`: the session writes `## Blocked` and stops.
- `blocked` → `inprogress`: a session takes the ticket once every block is
  resolved; the taking commit removes the resolved blocks.
- `inprogress` → `done`: the work is finished.

`tickets done` on a `blocked` ticket performs `blocked` → `inprogress` and
then `inprogress` → `done`, each as a full transition with its own commit.
No direct `blocked` → `done` exists: the CLI's one state-changing function
accepts only the transitions listed here, so a hook on a transition would run
for every path to `done`. The unblocking step drops the `## Blocked` section
when a human runs it; any other session must have removed the resolved
sections already, as `take` requires.
- `inprogress` → `backlog`: a session gives the ticket up unfinished. It
  records in the body what is already done.

`done` is final. Follow-up work is a new ticket.

A ticket is never left `inprogress` when its session ends: the session
finishes, blocks or releases it first.

The ticket file's directory follows its state: backlog tickets
sit in the root, `blocked` in `blocked/`, `inprogress` in `in-progress/`,
`done` in `done/`. Every
transition that changes the state moves the file, and the script rewrites
the links that point at the file and the links the file carries itself.

## Ledger

`TODO.md` carries the version stamp in its frontmatter and one section.
`## Open` lists every ticket that is not done in priority order; the first
entry is the next ticket to take. A done ticket leaves the ledger and
persists solely as its file in `done/`. An entry is one line, the slug as
a link through the file's current directory:

```markdown
- [store-engine-seam](in-progress/store-engine-seam.md)
```

Position in `## Open` is the order, so reprioritizing is moving a line. The
state lives in the ticket file's frontmatter alone; `take` and `done`
update the ledger in the same commit as the ticket file, and `block` and
`release` touch only the ticket file.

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

The batch is a directed acyclic graph; how a session schedules work inside
it is the session's decision, not the format's.

## Taking a ticket

`scripts/tickets take` implements the procedure:

1. Read the ticket's frontmatter as it is on disk.
2. Proceed only if the state is `backlog`, or `blocked` with every block
   resolved. A ticket `inprogress` under another session stays with that
   session; if that session looks dead, ask the human.
3. Read the acting session as [Sessions](#sessions) describes.
4. Resolve `# dependencies`. A `done` dependency is satisfied. A dependency
   `inprogress` under another session is waited on. Every other dependency
   joins the batch, following their own dependencies transitively.
5. Commit the claim for the whole batch in one commit: each ticket gets
   `state: inprogress` and the session appended to `session`, and every
   ledger line changes. The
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

Every message is a short imperative naming the ticket by slug under an
`ai(tickets):` prefix, in both storage modes: `ai(tickets): take
store-engine-seam`, `ai(tickets): block store-engine-seam on human review`.
Ticket commits are separable from surrounding history by subject alone,
whether the repository holds only tickets or the project's own history too.

Ticket creation is a transition too, and gets the same treatment: a ticket
appears with its `new` commit, and the log covers its whole life from
creation through every state change to the `done` move.

## Human changes

A human works on tickets with an editor, `git` and the same CLI. The body is
free text for them. The frontmatter fields `state`, `session` and the ref
fields (`taken-at`, `done-at`) change only through CLI commands; a human who
edits them by hand is refused when the CLI next commits for them. An agent
is not held to this.

When a human runs `tickets done`, the CLI commits for them, as
`ai(tickets): manual done <slug>`, in the repository that holds `.tickets/`:
its own nested repository, or the project repository when it tracks the
ticket. A ticket tracked by neither is an error. The commit holds the
ticket's staged edits together with the state change the CLI applies on top
(`state`, `session` with `manual` last, `done-at`), the ledger line and the
link rewrites; other staged changes stay staged. On a blocked ticket the
unblocking transition comes first, as `ai(tickets): manual take <slug>`, and
carries the staged edits and `taken-at`; the `done` commit follows. Unstaged
changes in the ticket are an error that asks for staging. `--no-git` skips
the commits and every git check.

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
already carry. Binding is optional: by default `take` binds in a linked
worktree and not in the main checkout, which stays free for taking tickets
without being reoriented toward them; `--bind` and `--no-bind` override. A session can also work on a ticket without a worktree: the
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
- the ticket file sits in the directory its state maps to;
- `## Blocked` exists exactly while the state is `blocked`;
- `session` is present in `inprogress`, `blocked` and `done`, and lists no id
  twice;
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
- **Packaging.** A plain skill, or a plugin that bundles the skill, hooks and
  script.
- **In-project storage.** How ticket commits satisfy a rule that forbids
  commits on the protected branch.
