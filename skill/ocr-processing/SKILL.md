---
name: ocr-processing
description: Use when adding Tesseract OCR, scanned-PDF text extraction, searchable PDFs, or OCR language options in ConvertHub.
---

# OCR Processing

## Implementation

Read installed Tesseract language packs with `tesseract --list-langs`. Treat English, Urdu, Arabic, and Hindi as distinct packs. Rasterize scanned pages at bounded resolution, track rotation, and preserve page size and order. For searchable-PDF output, check that the OCR text layer aligns with the rendered page.

## Security

Allow only language identifiers reported by the installed engine and approved by the adapter. OCR locally with a ceiling on pages, cumulative pixels, runtime, and output bytes. Keep extracted text out of logs and apply the same expiry as the source.

## Verification

Use known printed phrases for every enabled pack under test, including right-to-left text and rotated scans. Check extracted text against agreed normalization and layout tolerances. For searchable PDF, compare rendered pages and independently extract or search the text layer.
