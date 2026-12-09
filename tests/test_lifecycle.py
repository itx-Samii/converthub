from io import BytesIO
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.settings import Config
from backend.worker import Worker

from PIL import Image

fixture = BytesIO()
Image.new("RGB", (2, 2), "#172a35").save(fixture, format="PNG")
PNG = fixture.getvalue()


class LifecycleTest(unittest.TestCase):
    def setUp(self):
        self.sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(self.sandbox.cleanup)
        self.config = Config(storage=Path(self.sandbox.name), max_upload_bytes=100_000)
        self.app = create_app(self.config)
        self.client = self.enterContext(TestClient(self.app))
        self.worker = Worker(self.config, self.app.state.store)
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.worker.serve, args=(self.stop,), daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_worker)

    def stop_worker(self):
        self.stop.set()
        self.thread.join(5)

    def upload(self, data=PNG):
        return self.client.post("/api/files", files={"file": ("sample.png", data, "image/png")})

    def job(self, uploaded):
        return self.client.post("/api/jobs", json={
            "tool": "convert", "file_ids": [uploaded["id"]], "output": "jpg", "settings": {}
        })

    def test_real_conversion_and_private_download(self):
        from zipfile import ZipFile

        upload = self.upload()
        self.assertEqual(upload.status_code, 201, upload.text)
        source = upload.json()
        self.assertEqual(source["format"], "png")
        self.assertIn("jpg", source["outputs"])
        create = self.job(source)
        self.assertEqual(create.status_code, 202, create.text)
        job = create.json()
        stranger = self.enterContext(TestClient(self.app))
        self.assertEqual(stranger.get(f"/api/jobs/{job['id']}").status_code, 404)
        for _ in range(120):
            job = self.client.get(f"/api/jobs/{job['id']}").json()
            if job["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.05)
        self.assertEqual(job["status"], "succeeded", job)
        download = self.client.get(job["download_url"])
        self.assertEqual(download.status_code, 200)
        self.assertEqual(Image.open(BytesIO(download.content)).format, "JPEG")
        self.assertEqual(stranger.get(job["download_url"]).status_code, 404)
        archive = self.client.post("/api/downloads", json={"job_ids": [job["id"]]})
        self.assertEqual(archive.status_code, 200)
        with ZipFile(BytesIO(archive.content)) as zipped:
            self.assertEqual(zipped.read(zipped.namelist()[0]), download.content)
        self.assertEqual(self.client.delete(f"/api/files/{source['id']}").status_code, 204)
        self.assertEqual(self.client.get(job["download_url"]).status_code, 404)

    def test_invalid_upload_size_origin_and_combination(self):
        self.assertEqual(self.upload(b"not a PNG").status_code, 422)
        self.assertEqual(self.upload(b"x" * 100_001).status_code, 413)
        self.assertEqual(self.client.post("/api/jobs", headers={"Origin": "https://example.net"}).status_code, 403)
        source = self.upload().json()
        response = self.client.post("/api/jobs", json={
            "tool": "convert", "file_ids": [source["id"]], "output": "docx", "settings": {}
        })
        self.assertEqual(response.status_code, 422)

    def test_cancel_retry_expiration_and_cleanup(self):
        source = self.upload().json()
        self.stop_worker()
        create = self.job(source)
        self.assertEqual(create.status_code, 202, create.text)
        job_id = create.json()["id"]
        self.assertEqual(self.client.post(f"/api/jobs/{job_id}/cancel").json()["status"], "cancelled")
        self.assertEqual(self.client.post(f"/api/jobs/{job_id}/retry").json()["status"], "queued")
        self.assertEqual(self.client.post(f"/api/jobs/{job_id}/retry").status_code, 409)
        self.assertTrue((self.config.assets / source["id"]).exists())
        with self.app.state.store.tx(write=True) as sql:
            sql("UPDATE files SET expires=? WHERE id=?", (time.time() - 1, source["id"]))
            sql("UPDATE jobs SET expires=? WHERE id=?", (time.time() - 1, job_id))
        self.assertEqual(self.client.get(f"/api/jobs/{job_id}/download").status_code, 404)
        self.worker.last_cleanup = 0
        self.worker.claim()
        self.assertFalse((self.config.assets / source["id"]).exists())
        with self.app.state.store.tx() as sql:
            self.assertIsNone(sql("SELECT id FROM jobs WHERE id=?", (job_id,)).fetchone())

    def test_disabled_tool_filters_universal_options(self):
        source = self.upload().json()
        self.assertIn("jpg", source["outputs"])
        with self.app.state.store.tx(write=True) as sql:
            sql("INSERT INTO settings VALUES (?,?)", ("disabled_tools", json.dumps(["convert-image"])))
        self.assertEqual(self.job(source).status_code, 422)
        self.assertNotIn("jpg", self.upload().json()["outputs"])
        tools = self.client.get("/api/catalog").json()["tools"]
        self.assertNotIn("convert-image", {tool["id"] for tool in tools})

    def test_public_metadata_and_private_robots_headers(self):
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertIn("workers", health.json())
        self.assertIn("openapi.json", self.client.get("/api/docs").text)
        sitemap = self.client.get("/sitemap.xml")
        self.assertIn("/tools/merge-pdf", sitemap.text)
        self.assertNotIn("/api/jobs", sitemap.text)
        account = self.client.get("/account")
        self.assertEqual(account.headers["X-Robots-Tag"], "noindex, nofollow")
        self.assertIn("frame-ancestors 'none'", account.headers["Content-Security-Policy"])

    def test_password_protected_pdf_uses_real_encryption(self):
        from pypdf import PdfReader, PdfWriter

        clear = BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=144, height=144)
        writer.write(clear)
        source_response = self.client.post("/api/files", files={
            "file": ("fixture.pdf", clear.getvalue(), "application/pdf")
        })
        self.assertEqual(source_response.status_code, 201, source_response.text)
        source = source_response.json()["id"]
        password = "Fixture-password-2026"

        def start(tool, file_id, secret):
            result = self.client.post("/api/jobs", json={
                "tool": tool, "file_ids": [file_id], "output": "pdf", "settings": {"password": secret}
            })
            self.assertEqual(result.status_code, 202, result.text)
            self.assertNotIn(secret, result.text)
            job = result.json()
            for _ in range(120):
                job = self.client.get(f"/api/jobs/{job['id']}").json()
                if job["status"] in {"succeeded", "failed"}:
                    return job
                time.sleep(0.05)
            self.fail("The PDF job did not complete before the test deadline")

        protected = start("protect-pdf", source, password)
        self.assertEqual(protected["status"], "succeeded", protected)
        with self.app.state.store.tx() as sql:
            job = sql("SELECT settings FROM jobs WHERE id=?", (protected["id"],)).fetchone()
            self.assertNotIn(password, job["settings"])
        protected_bytes = self.client.get(protected["download_url"]).content
        encrypted_reader = PdfReader(BytesIO(protected_bytes))
        self.assertTrue(encrypted_reader.is_encrypted)
        self.assertTrue(encrypted_reader.decrypt(password))
        response = self.client.post("/api/files", files={
            "file": ("locked.pdf", protected_bytes, "application/pdf")
        })
        self.assertEqual(response.status_code, 201, response.text)
        locked = response.json()["id"]
        wrong_password = start("unlock-pdf", locked, "wrong-password")
        self.assertEqual(wrong_password["status"], "failed")
        self.assertNotIn("download_url", wrong_password)
        unlocked = start("unlock-pdf", locked, password)
        self.assertEqual(unlocked["status"], "succeeded", unlocked)
        result = PdfReader(BytesIO(self.client.get(unlocked["download_url"]).content))
        self.assertFalse(result.is_encrypted)
        self.assertEqual(len(result.pages), 1)
