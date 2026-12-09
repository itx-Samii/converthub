# Supported formats

The server catalog at `GET /api/catalog` lists enabled tools, inputs, outputs, and settings. For the universal converter, each upload returns its own compatible output choices. The input and output columns below describe each tool's potential formats. They do not imply that every input can produce every output or that every setting works with every file.

The inventory includes optional LibreOffice and OCR tools. The additional formats below are accepted as inputs on installations with their required engines. Codec choices depend on the encoders in the installed FFmpeg build. SVG rasterization uses FFmpeg with librsvg and accepts a restricted static subset.

| Tool | Engine | Accepted inputs | Outputs | Verification | Limitation or condition |
| --- | --- | --- | --- | --- | --- |
| Universal file converter (`convert`) | Engine registry | See registered source formats below | Per-upload targets | Local and Compose API/browser passed | Per-file compatibility comes from content detection. |
| Merge PDF (`merge-pdf`) | pypdf/PDFium/ReportLab | pdf | pdf | Page and text test | Interactive annotations and attachments are discarded. |
| Split PDF (`split-pdf`) | pypdf/PDFium/ReportLab | pdf | zip | Representative tool fixture | — |
| Compress PDF (`compress-pdf`) | pypdf/PDFium/ReportLab | pdf | pdf | Representative tool fixture | Already optimized PDFs may not become smaller. Interactive annotations are discarded. |
| Rotate PDF (`rotate-pdf`) | pypdf/PDFium/ReportLab | pdf | pdf | Representative tool fixture | — |
| Organize PDF (`organize-pdf`) | pypdf/PDFium/ReportLab | pdf | pdf | Representative tool fixture | — |
| Remove PDF pages (`remove-pdf-pages`) | pypdf/PDFium/ReportLab | pdf | pdf | Representative tool fixture | — |
| Extract PDF pages (`extract-pdf-pages`) | pypdf/PDFium/ReportLab | pdf | pdf | Representative tool fixture | — |
| Crop PDF (`crop-pdf`) | pypdf/PDFium/ReportLab | pdf | pdf | Representative tool fixture | Cropping changes visibility and leaves underlying content intact. |
| Repair PDF (`repair-pdf`) | pypdf/PDFium/ReportLab | pdf | pdf | Representative tool fixture | Recoverable page structure only. Interactive annotations and attachments are discarded. |
| Add PDF page numbers (`number-pdf-pages`) | pypdf/PDFium/ReportLab | pdf | pdf | Representative tool fixture | — |
| Add PDF watermark (`watermark-pdf`) | pypdf/PDFium/ReportLab | pdf | pdf | Representative tool fixture | Text is added as an overlay using a Latin-script font. Existing text remains in place. |
| Edit PDF (`edit-pdf`) | pypdf/PDFium/ReportLab | pdf | pdf | Representative tool fixture | Text is added as an overlay using a Latin-script font. Existing text remains in place. |
| Annotate PDF (`annotate-pdf`) | pypdf/PDFium/ReportLab | pdf | pdf | Representative tool fixture | — |
| Add a PDF signature (`sign-pdf`) | pypdf/PDFium/ReportLab | pdf | pdf | Representative tool fixture | Adds a visible typed signature. Certificate-based signing is unavailable. |
| Fill PDF form (`fill-pdf-form`) | pypdf/PDFium/ReportLab | pdf | pdf | Representative tool fixture | Standard AcroForm text values only. XFA forms are unsupported. |
| Protect PDF (`protect-pdf`) | pypdf/PDFium/ReportLab | pdf | pdf | API encryption test | Interactive annotations and attachments are discarded. |
| Unlock PDF (`unlock-pdf`) | pypdf/PDFium/ReportLab | pdf | pdf | API password test | Interactive annotations and attachments are discarded. |
| Redact PDF (`redact-pdf`) | pypdf/PDFium/ReportLab | pdf | pdf | Rendered output and content test | Creates a raster PDF. Selectable text, form fields and links are discarded. |
| Flatten PDF (`flatten-pdf`) | pypdf/PDFium/ReportLab | pdf | pdf | Representative tool fixture | Creates a raster PDF. Selectable text, form fields and links are discarded. |
| PDF to JPG (`pdf-to-jpg`) | pypdf/PDFium/ReportLab | pdf | zip, jpg | Rendered output smoke | A single-image download requires a single-page PDF. Use the page export tools for multi-page documents. |
| PDF to PNG (`pdf-to-png`) | pypdf/PDFium/ReportLab | pdf | zip, png | Rendered output smoke | A single-image download requires a single-page PDF. Use the page export tools for multi-page documents. |
| Preview PDF (`preview-pdf`) | pypdf/PDFium/ReportLab | pdf | png | Rendered output test | — |
| PDF to TXT (`pdf-to-text`) | pypdf/PDFium/ReportLab | pdf | txt | Text test | Scans without a text layer require OCR. Layout and formatting are discarded. |
| Convert HEIC or HEIF (`convert-heif`) | pillow-heif / Pillow | heic, heif | png, jpg, webp | Compose HEIC and HEIF → PNG passed | Exports the primary image and strips metadata. |
| Convert image (`convert-image`) | Pillow / FFmpeg for SVG | jpg, png, webp, gif, tiff, bmp, ico, avif, svg | jpg, png, webp, gif, tiff, bmp, ico, avif | Real output matrix | The first frame is used for animated and multi-page images. Original metadata is removed. |
| Compress image (`compress-image`) | Pillow / FFmpeg for SVG | jpg, png, webp, gif, tiff, bmp, ico, avif, svg | jpg, webp, avif | Representative tool fixture | The first frame is used for animated and multi-page images. Original metadata is removed. Output size varies with the source and target format. |
| Resize image (`resize-image`) | Pillow / FFmpeg for SVG | jpg, png, webp, gif, tiff, bmp, ico, avif, svg | jpg, png, webp, gif, tiff, bmp, ico, avif | Pixel test | The first frame is used for animated and multi-page images. Original metadata is removed. Images smaller than the selected dimensions keep their original size. |
| Crop image (`crop-image`) | Pillow / FFmpeg for SVG | jpg, png, webp, gif, tiff, bmp, ico, avif, svg | jpg, png, webp, gif, tiff, bmp, ico, avif | Representative tool fixture | The first frame is used for animated and multi-page images. Original metadata is removed. |
| Rotate image (`rotate-image`) | Pillow / FFmpeg for SVG | jpg, png, webp, gif, tiff, bmp, ico, avif, svg | jpg, png, webp, gif, tiff, bmp, ico, avif | Representative tool fixture | The first frame is used for animated and multi-page images. Original metadata is removed. |
| Remove image metadata (`remove-image-metadata`) | Pillow / FFmpeg for SVG | jpg, png, webp, gif, tiff, bmp, ico, avif, svg | jpg, png, webp, gif, tiff, bmp, ico, avif | Representative tool fixture | The first frame is used for animated and multi-page images. Original metadata is removed. |
| Remove solid background (`remove-image-background`) | Pillow / FFmpeg for SVG | jpg, png, webp, gif, tiff, bmp, ico, avif, svg | png | Pixel test | Best for solid backgrounds. Matching colors inside the subject also become transparent. |
| Images to PDF (`images-to-pdf`) | pypdf/PDFium/ReportLab | jpg, png, webp, gif, tiff, bmp, ico, avif, svg | pdf | Representative tool fixture | The first frame is used for animated and multi-page images. Original metadata is removed. |
| Convert audio (`convert-audio`) | FFmpeg | mp3, wav, aac, flac, ogg, m4a, wma, opus, aiff | mp3, wav, aac, flac, ogg, m4a, wma, opus, aiff | Native output matrix and Compose WAV → FLAC | — |
| Compress audio (`compress-audio`) | FFmpeg | mp3, wav, aac, flac, ogg, m4a, wma, opus, aiff | mp3, aac, ogg, m4a, wma, opus | Representative tool fixture | — |
| Trim audio (`trim-audio`) | FFmpeg | mp3, wav, aac, flac, ogg, m4a, wma, opus, aiff | mp3, wav, aac, flac, ogg, m4a, wma, opus, aiff | Representative tool fixture | — |
| Merge audio (`merge-audio`) | FFmpeg | mp3, wav, aac, flac, ogg, m4a, wma, opus, aiff | mp3, wav, aac, flac, ogg, m4a, wma, opus, aiff | Representative tool fixture | — |
| Adjust audio volume (`adjust-volume`) | FFmpeg | mp3, wav, aac, flac, ogg, m4a, wma, opus, aiff | mp3, wav, aac, flac, ogg, m4a, wma, opus, aiff | Representative tool fixture | — |
| Video to audio (`video-to-audio`) | FFmpeg | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | mp3, wav, aac, flac, ogg, m4a, wma, opus, aiff | Representative tool fixture | — |
| Convert video (`convert-video`) | FFmpeg | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | Real output matrix | — |
| Compress video (`compress-video`) | FFmpeg | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | Representative tool fixture | Output size varies with source and encoding settings. |
| Resize video (`resize-video`) | FFmpeg | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | Representative tool fixture | — |
| Trim video (`trim-video`) | FFmpeg | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | Representative tool fixture | — |
| Merge video (`merge-video`) | FFmpeg | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | Representative tool fixture | Clips are fitted to 1280×720 at 30 fps. Every clip needs audio for the merged result to contain sound. |
| Rotate video (`rotate-video`) | FFmpeg | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | Representative tool fixture | — |
| Remove video audio (`remove-video-audio`) | FFmpeg | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | Representative tool fixture | — |
| Video to GIF (`video-to-gif`) | FFmpeg | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | gif | Representative tool fixture | — |
| Extract video thumbnail (`video-thumbnail`) | FFmpeg | mp4, mov, avi, mkv, webm, flv, wmv, mpeg, m4v, 3gp | jpg, png | Representative tool fixture | — |
| Convert data (`convert-data`) | Python/PyYAML | json, xml, csv, tsv, yaml, base64 | json, xml, csv, tsv, yaml, base64 | Round trip and browser | CSV and TSV require tabular objects. XML is mapped to a generic data schema. Base64 stores UTF-8 JSON. Formula-like CSV cells are escaped. |
| Format data (`format-data`) | Python/PyYAML | json, xml, csv, tsv, yaml | json, xml, csv, tsv, yaml | Representative tool fixture | — |
| Validate data (`validate-data`) | Python/PyYAML | json, xml, csv, tsv, yaml, base64 | json | Representative tool fixture | — |
| Convert document (`convert-document`) | python-docx/ReportLab | docx, odt, txt, md, html, rtf | docx, txt, md, html, pdf | Core fixture and Compose RTF → TXT passed | Text is reconstructed in reading order. Images, advanced layout and interactive content are discarded. |
| Word to PDF (`word-to-pdf`) | LibreOffice or text fallback | docx, odt | pdf | Compose text and styled layout passed. | Preserves layout where supported by LibreOffice. Font substitutions and layout changes can occur. Documents with macros, linked external resources, embedded objects or dynamic features are rejected. |
| HTML to PDF (`html-to-pdf`) | pypdf/PDFium/ReportLab | html | pdf | Representative tool fixture | Scripts, CSS, images and remote resources are ignored. |
| PDF to Word (`pdf-to-word`) | pypdf/python-docx | pdf | docx | Representative tool fixture | Text is reconstructed in reading order. Images, advanced layout and interactive content are discarded. |
| PDF to Excel (`pdf-to-excel`) | pdfplumber/openpyxl | pdf | xlsx | Representative tool fixture | Table detection works best with visible cell boundaries. Up to 75 pages. |
| PDF to PowerPoint (`pdf-to-powerpoint`) | PDFium/python-pptx | pdf | pptx | Representative tool fixture | Slide images preserve visible layout. Their contents are not editable. |
| Convert spreadsheet (`convert-spreadsheet`) | openpyxl/Python | xlsx, ods, csv, tsv, json | xlsx, csv, tsv, json, pdf | Workbook test | Exports only the selected sheet. Formatting and formulas are discarded; cached formula values are used when available. |
| Preview spreadsheet (`preview-sheet`) | openpyxl/Python | xlsx, ods, csv, tsv, json | json | Bounded JSON test | Exports only the selected sheet. Formatting and formulas are discarded; cached formula values are used when available. |
| Excel to PDF (`excel-to-pdf`) | pypdf/PDFium/ReportLab | xlsx, ods | pdf | Representative tool fixture | Exports only the selected sheet. Formatting and formulas are discarded; cached formula values are used when available. |
| Preview slides (`preview-slides`) | python-pptx/Python | pptx, odp | json | Bounded JSON test | Only visible shape text is recovered. Layout, images and animations are discarded. |
| Extract slide text (`extract-slides`) | python-pptx/Python | pptx, odp | txt, zip | Representative tool fixture | Only visible shape text is recovered. Layout, images and animations are discarded. |
| PowerPoint to PDF (`powerpoint-to-pdf`) | LibreOffice or text fallback | pptx, odp | pdf | Native LibreOffice layout passed | Preserves layout where supported by LibreOffice. Font substitutions and layout changes can occur. Documents with macros, linked external resources, embedded objects or dynamic features are rejected. |
| Convert Kindle eBook (`convert-kindle-ebook`) | Calibre | mobi, azw3 | epub, txt | Compose MOBI and AZW3 → EPUB passed. DRM header rejection passed locally. | DRM-free input only. TXT discards layout. |
| Convert eBook (`convert-ebook`) | Python/pypdf | epub, fb2, txt, html, pdf | epub, fb2, txt, html, pdf | EPUB package contents test | Only readable text is rebuilt. Layout and images are discarded. Protected files are rejected. |
| Legacy Office to PDF (`legacy-office-to-pdf`) | olefile / LibreOffice | doc, xls, ppt | pdf | Compose DOC, XLS, and PPT → PDF passed | Requires opt-in LibreOffice. Files with detected macros or embedded objects are rejected. |
| Office document to PDF (`office-layout-to-pdf`) | LibreOffice | docx, odt, xlsx, ods, pptx, odp | pdf | Native DOCX/XLSX/PPTX and Compose styled Word export passed. | Requires the opt-in LibreOffice profile. Preserves layout where supported by LibreOffice. Font substitutions and layout changes can occur. Documents with macros, linked external resources, embedded objects or dynamic features are rejected. |
| Slides to images (`presentation-to-images`) | LibreOffice | pptx, odp | zip | Native LibreOffice and Compose browser ZIP/PNG passed | Requires the opt-in LibreOffice profile. Preserves layout where supported by LibreOffice. Font substitutions and layout changes can occur. Documents with macros, linked external resources, embedded objects or dynamic features are rejected. |
| Create archive (`create-archive`) | Python archive libraries | 3gp, aac, aiff, avi, avif, base64, bmp, bz2, csv, docx, epub, fb2, flac, flv, gif, gz, html, ico, jpg, json, m4a, m4v, md, mkv, mov, mp3, mp4, mpeg, odp, ods, odt, ogg, opus, pdf, png, pptx, svg, tar, tiff, tsv, txt, wav, webm, webp, wma, wmv, xlsx, xml, xz, yaml, zip | zip, tar, gz, bz2, xz | Representative tool fixture | Entries use numbered names. GZ, BZ2 and XZ wrap a TAR archive. |
| Extract archive (`extract-archive`) | Python archive libraries / libarchive | zip, tar, gz, bz2, xz, rar, 7z | zip | Compose ZIP, RAR5, and 7z extraction passed | Standard ZipCrypto passwords apply to ZIP. RAR/7z are read-only inputs and encrypted variants were not verified. Links, duplicate paths and special files are rejected. |
| List archive contents (`archive-contents`) | Python archive libraries / libarchive | zip, tar, gz, bz2, xz, rar, 7z | json | Representative tool fixture | — |
| Convert archive (`convert-archive`) | Python archive libraries / libarchive | zip, tar, gz, bz2, xz, rar, 7z | zip, tar, gz, bz2, xz | Content round trip | GZ, BZ2 and XZ wrap a TAR archive. A single compressed stream uses the entry name contents. |
| Image OCR (`image-ocr`) | Tesseract | jpg, png, webp, gif, tiff, bmp, ico, avif, svg | txt | Compose English OCR passed | Installed language pack required. |
| Scanned PDF to text (`pdf-ocr-text`) | Tesseract/PDFium | pdf | txt | Compose English OCR passed | Up to 25 pages. |
| Make PDF searchable (`ocr-pdf`) | Tesseract/PDFium/pypdf | pdf | pdf | Compose searchable PDF passed | Up to 25 pages. Original interactive elements are discarded. |

## Unsupported formats and scope

- HEIC/HEIF, RAR/7z, DOC/XLS/PPT, RTF, MOBI, and AZW3 are input formats. Output targets are listed by tool above.
- DRM-protected eBooks are rejected. Archive passwords support the implemented ZipCrypto path. AES ZIP extraction is unavailable.
- Editable PDF reconstruction is limited to extracted text or detected tables. PDF-to-PowerPoint produces rendered slide images.
- Typed PDF signatures are visual overlays. Form filling supports standard AcroForm text fields. Office layouts can vary with fonts and conversion options.
- A small fixture and a format-level parser check do not cover all codecs, source variants, or settings. See [TESTING.md](TESTING.md) for the executed coverage.
