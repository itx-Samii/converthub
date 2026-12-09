---
name: spreadsheet-conversion
description: Use when changing spreadsheet and tabular imports, exports, sheet selection, delimiters, encodings, formulas, CSV, TSV, XLS, XLSX, ODS, JSON, or sheet-to-PDF behavior.
---

# Spreadsheet Conversion

## Implementation

Make selected sheet, delimiter, and encoding explicit when a source supports them. Use openpyxl's streaming modes where possible and define the difference between saved formula values and recalculated results. Preserve text identifiers and leading zeroes. Document which destinations discard formulas, multi-sheet structure, charts, or formatting.

## Security

Bound sheet count, rows, columns, and inflated package bytes. Open spreadsheets with external references disabled. Treat untrusted input values as strings when writing worksheets. Apply and document formula-injection protection for exports intended to be opened in spreadsheet software.

## Verification

Cover Unicode, cells with embedded delimiters and newlines, identifier strings, multiple sheets, dates, and simple formulas. Check the selected sheet and parsed cell values in the actual output. For formula-containing input, assert the documented preservation or loss behavior.
