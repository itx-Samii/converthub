---
name: secure-file-handling
description: Use when changing ConvertHub upload limits, file ownership, storage paths, download authorization, retention, deletion, or worker isolation.
---

# Secure File Handling

## Implementation

Stream uploads with a hard byte limit. Store files with random server-generated names and keep display names as metadata. Validate actual bytes in a bounded child process before publishing the resource. Verify ownership and expiry at each API operation, including retries and ZIP creation. Keep file publication and job state consistent under cancellation and restart.

## Security

Use a private non-executable storage path, least-privilege worker identity, and restricted network. Serve user files as attachments with no sniffing. Strip query credentials, passwords, filenames, and content from operational logs where they are unnecessary. Coordinate immediate deletion with active work and make periodic cleanup safe to retry.

## Verification

Run two independent cookie sessions. Confirm cross-session reads and mutations fail. Verify the configured upload limit, expired references, delete while queued or active, and cleanup after interrupted processing. Check that temporary outputs are inaccessible until a job succeeds.
