---
name: pdf-toolkit
description: Use when implementing PDF extraction, merging, page edits, redaction, rasterization, reconstruction, encryption, form handling, or annotations in ConvertHub.
---

# PDF Toolkit

## Implementation

Use a parser, such as pypdf or PyMuPDF, to establish encryption, page count, and page boxes before mutation. Normalize the relationship between visible coordinates and the page coordinate space, including crop boxes and rotation. For page selections, define the order and what happens to duplicated pages. Distinguish editable document reconstruction from page-image exports and disclose likely loss of layout or structure.

## Security

Require the supplied password when unlocking encrypted files. Keep passwords out of job logs and child command lines. A redaction must apply the content-removal operation and write a fresh sanitized PDF. Inspect text, images, annotations, metadata, and embedded content that could retain the redacted information.

## Verification

Reopen the result with an independent parser. Assert page order and orientation with distinct fixtures. For form and protection changes, verify field appearance and password enforcement. For redaction, check both extraction and rendered pixels from the final artifact.
