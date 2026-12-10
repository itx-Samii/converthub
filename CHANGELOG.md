# Changelog

## Initial ConvertHub implementation

- Added first runnable conversion frontend, FastAPI API, and isolated worker.
- Added engine-backed capability discovery, dedicated tool routes, and asynchronous job lifecycle.
- Added guest file ownership, optional accounts, admin controls, and expiring file storage.
- Added Docker Compose configuration, real conversion fixtures, Playwright workflows, and reusable engineering skills.

## Compose verification follow-up

- Added a real-file HTTP smoke test for the Compose proxy and integrated it into CI.
- Added a representative artifact test that exercises every enabled tool in the selected engine profile.
- Moved worker scratch files onto a private tmpfs and rejected archive special files and case-insensitive duplicate paths.
- Recorded container and native engine results for OCR, Office, archives, and media.

## Additional input formats

- Added HEIC and HEIF image conversion, RAR and 7z extraction and repacking, legacy Office PDF export, RTF text conversion, and DRM-free MOBI and AZW3 conversion.
- Verified a real upload and parsed download for all ten inputs through Docker Compose and added the test to CI.

## Public release preparation

- Kept keyboard focus on the moved file when it reaches either end of the queue.
- Increased mobile file-action targets and configured static asset revalidation.
- Added Playwright checks for double-tap submission, keyboard navigation, touch targets, and HTTPS session behavior.
- Added a managed PostgreSQL connection override and documented domain, backup, and public cutover checks.
