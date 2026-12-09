from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.auth import create_token
from backend.settings import Config

ACCOUNT = {"email": "owner@example.org", "password": "correct-horse-example"}


class AccountTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = create_app(Config(storage=Path(temp.name), admin_email=ACCOUNT["email"]))
        self.client = self.enterContext(TestClient(self.app))
        self.db = self.app.state.store

    def test_session_preferences_admin_permissions_and_delete(self):
        self.assertEqual(self.client.get("/api/admin").status_code, 403)
        self.assertEqual(self.client.get("/api/session").status_code, 200)
        guest_token = self.client.cookies["converthub_session"]
        register = self.client.post("/api/account/register", json=ACCOUNT)
        self.assertEqual(register.status_code, 201, register.text)
        self.assertNotEqual(guest_token, self.client.cookies["converthub_session"])
        self.assertFalse(register.json()["user"]["verified"])
        self.assertEqual(self.client.get("/api/admin").status_code, 403)
        with self.db.tx(write=True) as sql:
            row = sql("SELECT * FROM accounts").fetchone()
            self.assertNotIn(ACCOUNT["password"], row["password"])
            token = create_token(sql, row["id"], "verify")
        self.assertEqual(self.client.post("/api/account/verify", json={"token": token}).status_code, 200)
        self.assertEqual(self.client.post("/api/account/verify", json={"token": token}).status_code, 422)
        self.assertEqual(self.client.get("/api/admin").status_code, 200)
        prefs = self.client.patch("/api/account/preferences", json={"theme": "dark", "favorites": ["convert"]})
        self.assertEqual(prefs.json()["user"]["preferences"]["theme"], "dark")
        updated = self.client.patch("/api/admin/settings", json={"retention_seconds": 1200})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(self.client.get("/api/catalog").json()["retention_seconds"], 1200)
        self.assertEqual(self.client.post("/api/account/logout").status_code, 200)
        self.assertEqual(self.client.get("/api/admin").status_code, 403)
        self.assertEqual(self.client.post("/api/account/login", json=ACCOUNT).status_code, 200)
        self.assertEqual(self.client.request("DELETE", "/api/account", json={"password": ACCOUNT["password"]}).status_code, 200)
        self.assertIsNone(self.client.get("/api/account").json()["user"])

    def test_password_reset_revokes_sessions_and_token(self):
        self.assertEqual(self.client.post("/api/account/register", json=ACCOUNT).status_code, 201)
        with self.db.tx(write=True) as sql:
            token = create_token(sql, sql("SELECT id FROM accounts").fetchone()["id"], "reset")
        password = "a-longer-reset-password"
        stranger = self.enterContext(TestClient(self.app))
        self.assertEqual(stranger.post("/api/account/reset", json={"token": token, "password": password}).status_code, 200)
        self.assertIsNone(self.client.get("/api/account").json()["user"])
        self.assertEqual(stranger.post("/api/account/reset", json={"token": token, "password": password}).status_code, 422)
        self.assertEqual(stranger.post("/api/account/login", json=ACCOUNT).status_code, 401)
        self.assertEqual(stranger.post("/api/account/login", json={**ACCOUNT, "password": password}).status_code, 200)
