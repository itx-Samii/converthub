---
name: ebook-conversion
description: Use when adding DRM-free ebook import, packaging, reflow, conversion, or metadata preservation for EPUB, MOBI, AZW3, FB2, HTML, and related formats.
---

# eBook Conversion

## Implementation

Detect ebook containers from their real structure. For EPUB, verify the container manifest and derive reading order from the spine. Choose whether the destination should preserve fixed layout or reflow prose. Register a format pair only when the chosen local engine supports both endpoints and valid EPUB or other container output is confirmed.

## Security

Accept DRM-free inputs. Return an unsupported or encrypted-file error for protected titles. Block remote references and scripting during rendering. Bound internal archive expansion and cover image size. Deliver generated HTML as a download unless a separate sanitized viewer exists.

## Verification

Use an original public-domain or synthetic book with multiple chapters, Unicode, a cover, and an internal link. Check chapter order, language metadata, and resource references. Check the encrypted-input error without attempting to remove protection.
