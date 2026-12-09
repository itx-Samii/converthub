---
name: file-processing
description: Implement uploads, downloads and conversions. Use for new or existing
  web projects when this responsibility is relevant to the requested change.
---
# File Processing

## Procedure
1. Validate content and size independently of extension.
2. isolate converters with resource limits.
3. prevent path traversal and archive bombs.
4. clean temporary files.
5. test actual output formats.

## Completion gate
Produce verified conversion matrix and failure handling. Record actual commands, results or review evidence as applicable. Do not claim checks ran if unavailable. Preserve existing project conventions and follow root AGENTS.md approval boundaries.
