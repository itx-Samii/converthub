---
name: security-audit
description: Review application security. Use for new or existing web projects when
  this responsibility is relevant to the requested change.
---
# Security Audit

## Procedure
1. Map trust boundaries.
2. inspect auth, injection, SSRF, XSS and CSRF risks.
3. run available scanners.
4. prioritize exploitable findings.
5. retest fixes.

## Completion gate
Produce severity-ranked findings. Record actual commands, results or review evidence as applicable. Do not claim checks ran if unavailable. Preserve existing project conventions and follow root AGENTS.md approval boundaries.
