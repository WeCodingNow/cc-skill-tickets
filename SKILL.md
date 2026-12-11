---
name: tickets
description: Local ticket system for long-running, ordered work in this repository — one markdown file per ticket in .tickets/, TODO.md as the ledger. Use when the user mentions tickets, asks to take, create, block, release or finish a ticket, to initialize or check the ticket system, or invokes /tickets.
allowed-tools:
  - Bash(*/.claude/skills/tickets/scripts/tickets *)
hooks:
  Stop:
    - hooks:
        - type: command
          command: "${HOME}/.claude/skills/tickets/scripts/tickets-stop.sh"
---

# Tickets

This repository tracks long-running, ordered work as tickets: one markdown
file per ticket under `.tickets/`, `TODO.md` as the ordered ledger. The
ticket file's directory follows its state: backlog tickets sit in the root,
blocked tickets in `.tickets/blocked/`, in-progress tickets in
`.tickets/in-progress/`, done tickets in `.tickets/done/`. The script owns
every mechanical step — state changes,
the file moves, the ledger, the claim commits — so run it rather than
editing ticket files for state. Edit ticket bodies by hand for prose only.
The full specification lives in
`${CLAUDE_SKILL_DIR}/ARCHITECTURE.md`; the CLI in
`${CLAUDE_SKILL_DIR}/references/commands.md`.

**Version: `!`${CLAUDE_SKILL_DIR}/scripts/tickets version`.**

## Invocations

- `/tickets init` or "set up tickets here" — run
  `tickets init --nested` (`.tickets/` as its own repository, excluded from
  the project) or `tickets init --in-project` (`.tickets/` tracked by the
  project). Nested suits a project repository the human does not administer.
  The choice is permanent; the script has no re-init.
- `/tickets take <slug>` or "do ticket X" — unless the user has already said
  where the work happens (for example "no worktree" or "stay in this
  checkout"), ask whether to create a worktree for the ticket before
  claiming it. Then run `tickets take <slug>` in the checkout the work will
  happen in. Without a flag, `take` writes the context rule
  `.claude/rules/ticket.md` only in a worktree and leaves the main checkout
  unbound; do not ask about it. Pass `--bind` or `--no-bind` only when the
  user says whether the checkout should be oriented to the ticket, or when
  the worktree was not created for the ticket (`--no-bind`). This claims the ticket, its whole dependency batch, commits the
  claim, and binds that worktree. Then work on what the user actually
  asked for (see [The context ticket](#the-context-ticket)).
- `tickets new <slug> "<title>" [--depends a,b]` — create a ticket in
  `backlog`; fill in the body: what it is for, what counts as finished, and
  context a later session needs.
- `tickets done|block|release <slug>` — finish, block, or give up the
  ticket. `block` takes a short summary and writes a `## Blocked` skeleton;
  flesh out the prose before the commit if the summary alone is not
  specific enough, or amend right after.
- `tickets lint` — check the mechanical invariants; run it when something
  looks off.
- `tickets where <slug>` — find the worktree a claimed ticket is worked in.

## The claim

`take` commits the whole batch at once, so the claim is visible to every
other session before any work starts. Never take a ticket that is
`inprogress` under another session — the script refuses; if that session
looks dead, ask the human. One transition is one commit; the script does
this itself. The ticket's `session` frontmatter lists the sessions that
worked on it, oldest first (a scalar for one, a list for several), with
`manual` standing for the human acting through the CLI; the last entry owns
an `inprogress` ticket. The script maintains it, never edit it by hand. In-project storage refuses to commit on `main`/`master`,
because the human's rules forbid it; ask the human where ticket commits
should go in such a project.

Claim and commitment are separate: taking reserves the ticket, it does not
oblige finishing it in this session. The Stop hook warns if a session ends
with its tickets `inprogress` — finish, block or release each one first;
`release` returns a ticket to `backlog` and records in the body what is
already done.

## The context ticket

A session often works in the context of a ticket without being asked to
finish it. When a worktree was created for tickets, its
`.claude/rules/ticket.md` names them; treat that ticket as background and
the user's request as the goal. Completing one of the ticket's tasks, or
producing work that satisfies one of its requirements, means ticking the
task and linking the artifact — it does not change the ticket's state. The
state moves only through `done`, `block` or `release`.

## Working a ticket

- Keep the ticket current: tick tasks, add artifact links under
  `## Artifacts` as soon as an artifact exists, record findings in the body.
- A dependency that is `done` is satisfied; anything else joins the batch
  `take` computes. The batch lives in one session, but each ticket keeps its
  own lifecycle — finish, block or release batch mates separately, and
  record any wait on one in its ticket body.
- `## Blocked` exists exactly while the state is `blocked`; each `###`
  subsection says what is needed, from whom, and how to tell it is
  resolved. To unblock, remove the resolved sections from the body first,
  then `take`.
- Every ticket mentioned in a body appears in that ticket's `depends`
  frontmatter list.
