# ConvertHub verification

## Reproduce

```sh
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
docker compose up --build -d --wait
CONVERTHUB_URL=http://localhost:8080 python tests/compose_smoke.py
npm ci --prefix tests/browser
tests/browser/node_modules/.bin/playwright install chromium
CONVERTHUB_URL=http://localhost:8080 CONVERTHUB_ACCOUNT_TEST=1 npm test --prefix tests/browser
```

## Local verification

- 29 Python tests passed in 35.232 seconds with the API worker sandbox required and locally installed LibreOffice enabled for adapter tests. They covered cancellation, retry, cleanup, account authorization, password reset, private attachment and ZIP downloads, and real PDF encryption and unlock.
- The inventory test validated real artifacts from 69 core tools. Separate tests covered HEIC and HEIF decoding, RTF text conversion, and rejection of a DRM-marked eBook header. This uses one representative input/setting per tool.
- Local Playwright passed for batch conversion, individual and ZIP downloads, corrupt uploads, dedicated pages, browser previews, and account flows. Axe found no WCAG A/AA violations in desktop light, desktop dark, mobile light, and desktop queue states. Desktop, tablet and mobile screenshots were inspected.
- The local performance smoke inspected six concurrent 4,026-byte PNG uploads in 5.16 s and processed six 1024×768 JPEGs in 6.20 s on one worker. The median catalog latency was 14.1 ms across ten requests. These figures describe the local run.
- The Python dependency audit against OSV exited successfully and reported no known vulnerabilities for the resolved requirements, including the added format readers.

## Docker Compose verification

The API, sandboxed worker, Caddy, PostgreSQL and Redis images built and reached healthy status in an isolated project. The expanded HTTP smoke passed on the default profile with 70 catalog entries. It validated DOCX → PDF text reconstruction, PNG → JPEG, WAV → FLAC, English image OCR, scanned PDF → text, searchable PDF, and ZIP extraction. It also verified separate-session download rejection and source deletion. The catalog exposed English, Urdu, Arabic, and Hindi. Recognition accuracy was exercised in English. The opt-in LibreOffice profile also passed a separate Compose upload and download test after the Debian launcher fix. The output retained a two-page DOCX's explicit page break and second-page text. Native LibreOffice tests covered DOCX and PPTX layout and slide-image output.

Playwright passed through the Compose proxy on desktop, tablet, and mobile. It exercised batch conversion, individual and ZIP downloads, previews, search, theme, registration, sign-in and sign-out, admin authorization, and account deletion. Automated WCAG A/AA scans passed in the browser states above.

To reproduce the styled DOCX check, start Compose with `CONVERTHUB_LIBREOFFICE=1` and run `CONVERTHUB_URL=http://localhost:8080 VERIFY_OFFICE=only python tests/compose_smoke.py`.

## Coverage limits

Production mail delivery, public HTTPS, every codec combination, and sustained production load were outside the verification environment. OCR language availability and recognition accuracy are separate checks. See [SUPPORTED_FORMATS.md](SUPPORTED_FORMATS.md) for the scope of each tool.

## Additional format verification

All ten checks passed through the rebuilt Compose stack with the worker sandbox required and LibreOffice enabled. Each test uploaded a real file, checked the detected input type and offered output, waited for a conversion job, and parsed the downloaded artifact. It also checked that a separate session received HTTP 404 for the download and deleted the source afterward.

| Inputs | Download | Result |
| --- | --- | --- |
| HEIC, HEIF | PNG | Both images decoded at the original 48 × 32 dimensions. |
| RAR5, 7z | ZIP | The expected entries and their original bytes matched. |
| DOC, XLS, PPT | PDF | The PDF parser recovered the fixture text from each file. |
| RTF | TXT | The original visible text was present. |
| MOBI, AZW3 | EPUB | The ZIP packages passed CRC checks, contained the EPUB media type, and preserved the book text. |

Calibre initially failed because Debian's MIME database was outside the sandbox read allowlist. All ten checks passed after allowing read-only access to that single file.

### Reproduce the additional-format suite

Enable the LibreOffice profile when testing DOC, XLS, and PPT. Generate synthetic inputs with the Compose worker image, then upload them through the local proxy. The RAR5 fixture is from libarchive's own test suite. [Upstream RAR5 fixture](https://github.com/libarchive/libarchive/blob/v3.8.7/libarchive/test/test_read_format_rar5_stored.rar.uu)

```sh
CONVERTHUB_LIBREOFFICE=1 docker compose up --build -d --wait
fixtures="$(mktemp -d)"
curl -fLsS https://raw.githubusercontent.com/libarchive/libarchive/v3.8.7/libarchive/test/test_read_format_rar5_stored.rar.uu -o "$fixtures/rar.uu"
worker_image="$(docker compose images -q worker)"
docker run --rm --network none --user "$(id -u):$(id -g)" \
  --volume "$fixtures:/fixtures" \
  --volume "$PWD/tests/extra_formats_fixtures.py:/generate.py:ro" \
  --env PYTHONPATH=/app --entrypoint python "$worker_image" \
  /generate.py /fixtures /fixtures/rar.uu
CONVERTHUB_URL=http://localhost:8080 python tests/compose_extra_formats.py "$fixtures"
```

## Full browser tool sweep

All 75 enabled tools passed in Chromium through the local Compose proxy after the slide export retest. All 75 downloaded artifacts passed format checks, and seven additional format cases passed the same browser and parser checks. Assertions included PDF page structure and form values, actual slide PNGs inside the download ZIP, image dimensions, OCR text, and video trim duration and audio stream removal.

The browser sweep exposed a LibreOffice failure in **Slides to images** under the running worker's restrictions. Regular PDF export worked with the same presentation. The fix keeps the intermediate PDF in the existing worker staging directory, shortening the IPC path. The rebuilt stack passed the browser retest, and all 17 focused engine tests passed.

Use the fixture directory from the additional-format suite above. The browser runner reads the live catalog, opens every enabled tool's UI, clicks the file chooser, applies the selected settings, converts, downloads the result, and clears the queue. The validator opens the saved artifacts independently with file-format parsers. Each tool uses a representative fixture rather than every combination of settings and formats.

```sh
export CONVERTHUB_URL=http://localhost:8080
export PYTHONPATH=.
npm ci --prefix tests/browser
tests/browser/node_modules/.bin/playwright install chromium
browser_run="$(mktemp -d)"
python tests/browser_inventory.py prepare "$browser_run" "$CONVERTHUB_URL" "$fixtures"
node tests/browser/tool-inventory.cjs "$browser_run"
python tests/browser_inventory.py verify "$browser_run"
variants_run="$(mktemp -d)"
python tests/browser_inventory.py variants "$variants_run" "$fixtures"
node tests/browser/tool-inventory.cjs "$variants_run"
python tests/browser_inventory.py verify "$variants_run"
```

## Pre-deployment browser and HTTPS checks

- A fresh Compose staging stack ran Caddy, PostgreSQL, Redis, FastAPI, and isolated workers. The TLS check explicitly trusted the temporary staging CA and verified the local HTTPS endpoint and HSTS. Caddy returned an HTTP 308 redirect. Public certificate issuance and the eventual domain are separate launch checks.
- Playwright emulated a Pixel 7 touch screen, tapped the conversion button twice, and observed exactly one job request and one stored job. It downloaded a real flattened PDF, checked the secure session cookie and mobile control sizes, and cleared the queue. Desktop checks covered drag and drop, keyboard submission, file reordering, and automated WCAG A/AA scans of representative tool, account, and anonymous admin pages.
- The keyboard test initially found that moving a file to the top dropped focus onto the page. The corrected UI moves focus to the enabled direction button on the same file.
- All 29 Python tests passed. PostgreSQL's application role had neither superuser nor database creation privileges. A custom-format dump restored into a separate disposable database with both migration records present. An OSV audit of the Python requirements reported no known vulnerabilities at the time of the run.
- Static asset requests now revalidate, and tests assert the release cache header. The default and split-worker Compose configurations validated. The managed PostgreSQL connection string was checked for propagation to the API and both worker profiles without contacting an external database.

```sh
CONVERTHUB_URL=http://localhost:8080 node tests/browser/release-flows.cjs
```

See [DEPLOYMENT.md](DEPLOYMENT.md) for the public launch checklist, including the real domain, DNS, public TLS, and SMTP verification.

The final HTTPS browser regression also passed at desktop, tablet, and mobile sizes, including real previews, account lifecycle checks, responsive layout, theme, and individual and ZIP downloads. Both the core HTTPS API smoke and all ten additional-format download cases passed with an explicitly trusted staging CA.

All 75 enabled tools were exercised again on HTTPS staging. Three early browser cases reached the original 30-second wait during concurrent startup. All three passed on retry with the extended staging wait. The final parser run confirmed 75 of 75 downloads. This was a functional sweep with representative files. Production load capacity remains unmeasured.

## Public Quick Tunnel smoke test

An isolated Compose demo with PostgreSQL and a sandboxed worker was exposed through a temporary Cloudflare Quick Tunnel. Chromium used the public HTTPS hostname with normal certificate validation. Playwright uploaded a real PNG through the file chooser, converted it to JPEG, downloaded it, and decoded its 2 × 2 dimensions. A separate unsigned-in browser context received HTTP 404 for that download. It also uploaded a PDF through the Flatten PDF page and downloaded the result. pypdf confirmed that the output contained one page and no extractable text. Both test uploads were deleted through the UI.
