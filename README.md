# ConvertHub

ConvertHub converts and processes files using self-hosted engines. The converter and searchable tool directory use the live server catalog to show the operations available on a given installation.

## Run with Docker

```bash
docker compose up --build
```

Open [ConvertHub locally](http://localhost:8080). See [DEPLOYMENT.md](DEPLOYMENT.md) for HTTPS, passwords, engine packages, and production configuration.

## Run from source

Use Python 3.12, FFmpeg and FFprobe. The format matrix identifies operations that need additional system packages.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m backend.worker
```

Open a second terminal in the same directory and activate the same environment.

```bash
source .venv/bin/activate
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open [the app](http://127.0.0.1:8000) or [the API documentation](http://127.0.0.1:8000/api/docs). Guest tools work without an account. The live catalog reflects the available codecs and system engines. LibreOffice layout conversion and legacy DOC, XLS, and PPT require `CONVERTHUB_LIBREOFFICE=1`. Calibre provides MOBI and AZW3 input, and libarchive provides RAR and 7z input. Files and results expire after one hour by default.

- [Architecture and request lifecycle](ARCHITECTURE.md)
- [Supported formats and feature matrix](SUPPORTED_FORMATS.md)
- [Security and privacy controls](SECURITY.md)
- [Tests and verification](TESTING.md)
- [Development skills](SKILLS.md)
- [Implementation progress](PROGRESS.md)
