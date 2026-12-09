---
name: state-management
description: Manage local, server and shared state. Use for new or existing web projects
  when this responsibility is relevant to the requested change.
---
# State Management

## Procedure
1. Identify source of truth.
2. derive rather than duplicate state.
3. handle stale requests and optimistic rollback.
4. avoid global state without need.

## Completion gate
Produce predictable state transitions. Record actual commands, results or review evidence as applicable. Do not claim checks ran if unavailable. Preserve existing project conventions and follow root AGENTS.md approval boundaries.
