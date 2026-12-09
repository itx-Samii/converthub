# ConvertHub implementation checklist

The supplied workspace held a development skill pack. It had no application, dependency manifests, runnable tests, or usable Git metadata. The attached ConvertHub brief is the available specification. The referenced earlier master prompt was unavailable.

- [x] Audit workspace, available runtimes, and production tooling access.
- [x] Build and exercise a durable upload, convert, download, cancel, retry, delete, and expire lifecycle.
- [x] Implement a compatibility registry sourced from real adapters. Verify generated files and hide unsupported combinations.
- [x] Build the converter, tool directory, tool pages, accounts, and administration.
- [ ] Verify defensive controls, accessibility, browser behavior, and deployment configuration.
- [x] Record verified formats, known limitations, and any blocked deployment checks.

The implementation uses FastAPI and a framework-light frontend. A separate worker owns file inspection and conversion. PostgreSQL backs shared production state and SQLite supports local development. Redis supplies distributed rate limits when configured. The frontend uses same-origin requests and obtains capabilities from the API. These choices keep local setup small while separating request handling from processing.

Pending work is itemized in [PROGRESS.md](PROGRESS.md), [TESTING.md](TESTING.md), and [SUPPORTED_FORMATS.md](SUPPORTED_FORMATS.md).
