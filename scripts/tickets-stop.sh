#!/usr/bin/env bash
# Stop hook: block the turn's end while this session holds inprogress tickets.
exec "${CLAUDE_SKILL_DIR:-$HOME/.claude/skills/tickets}/scripts/tickets" stop-check
