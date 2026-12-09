---
name: document-conversion
description: Use when implementing DOC, DOCX, ODT, RTF, HTML, Markdown, or text conversion or exporting editable documents to PDF in ConvertHub.
---

# Document Conversion

## Implementation

Use LibreOffice Headless for supported office exports and a document parser for validated text-oriented extraction. Assign each conversion a fresh LibreOffice user installation and temporary output directory. Install fonts that cover the supported scripts. Specify which operations preserve layout and which extract only text.

## Security

Enforce a locked macro policy before enabling LibreOffice handling of user documents. Disable active content, external references, and link updates. Validate compound or ZIP package structure and budget expanded content before parsing. Treat converted HTML as an attachment and sanitize it separately if a browser preview is required.

## Verification

Convert a synthetic document containing Unicode, styled headings, links, tables, pagination, and images. Parse the destination and render representative pages. Compare the properties promised by the tool, including what the application says about layout, linked objects, and fonts.
