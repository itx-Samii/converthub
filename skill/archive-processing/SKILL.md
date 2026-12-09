---
name: archive-processing
description: Use when implementing archive inspection, packaging, extraction, conversion, or authorized password handling in ConvertHub.
---

# Archive Processing

## Implementation

List archive members before extracting. Stream approved regular entries into a fresh workspace and write output incrementally. Distinguish single-stream compression, such as GZ, from container formats, such as ZIP and TAR. Treat nested archives as ordinary files unless recursive extraction is an explicit, bounded operation.

## Security

Resolve every destination within the extraction root. Reject absolute or escaping paths, duplicate normalized names, links, special files, and unexpected encryption. Enforce per-member, aggregate, file-count, and expansion-ratio limits while streaming. Provide password arguments by a mechanism that avoids normal process output and logs.

## Verification

Create and reopen a legitimate archive with nested directories and Unicode paths. Verify the extracted contents byte for byte. Check defensive fixtures that represent forbidden member types and metadata limits. Confirm rejection produces no files outside the scratch directory and no final download.
