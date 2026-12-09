---
name: presentation-conversion
description: Use when adding slide conversion, presentation export, slide extraction, or previews for PPT, PPTX, ODP, PDF, and slide images in ConvertHub.
---

# Presentation Conversion

## Implementation

For presentation-to-images, export to PDF with LibreOffice Headless, then rasterize at bounded DPI. Retain slide order and aspect ratio and use deterministic sort-friendly output names. Decide whether hidden slides and speaker notes are included. Disclose differences in embedded fonts, transitions, animation, and multimedia.

## Security

Process the presentation using a temporary macro-disabled profile and blocked external references. Budget package expansion before parsing, and limit slide count and cumulative raster pixels. Expose only validated rendered output for previews.

## Verification

Use a deck with distinct slides, speaker notes, vector elements, non-Latin text, and a widescreen canvas. Check output count and order, render the slides, and inspect for cropping or unintended notes. Compare semantic and visual properties appropriate to the destination.
