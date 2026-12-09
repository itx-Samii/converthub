---
name: authorization
description: Enforce permissions and tenant isolation. Use for new or existing web
  projects when this responsibility is relevant to the requested change.
---
# Authorization

## Procedure
1. Define actor-resource-action matrix.
2. deny by default on server.
3. check object ownership.
4. test cross-tenant and privilege escalation attempts.

## Completion gate
Produce permission matrix and negative tests. Record actual commands, results or review evidence as applicable. Do not claim checks ran if unavailable. Preserve existing project conventions and follow root AGENTS.md approval boundaries.
