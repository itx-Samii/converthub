---
name: universal-file-conversion
description: Use when adding or debugging ConvertHub format detection, input to output compatibility, the runtime tool catalog, or batch conversion.
---

# Universal File Conversion

## Implementation

- Start with `backend/engines.py`. Keep canonical format identifiers, aliases, capability checks, and setting schemas in the backend registry. The UI gets available tools from `GET /api/catalog` and per-file targets from the upload response.
- Treat a conversion as a directed edge. Establish that the installed decoder accepts the source and the installed encoder produces the destination. Extensions are hints for ambiguous families such as UTF-8 text or ZIP containers.
- Run single-file batch jobs independently. Use a multi-input tool for ordered operations such as merging. Publish an artifact only after the engine succeeds and the output validates.

## Security

Use detected formats and typed, bounded options to select an adapter. Uploads and generated files should stay in session-owned private storage with expiry. Reserve network access for application infrastructure.

## Verification

Exercise a real compatibility edge through upload, queue, processing, and download. Parse the resulting bytes independently and assert an unsupported destination is rejected before processing. Check unavailable engines remove their catalog entries.
