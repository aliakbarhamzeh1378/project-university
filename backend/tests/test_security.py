"""Tests for security hardening: API-key auth, input validation, idempotency."""

import base64
import io
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from database import init_db
from main import app

init_db()
client = TestClient(app)

VALID_JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 100
FAKE_IMAGE = b"not-an-image-at-all"


def _event_payload(**overrides):
    data = {
        "node_id": "sec-node",
        "event_type": "INTRUSION",
        "track_id": "1",
        "confidence": "0.9",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "duration_sec": "0.0",
        "bbox": "[]",
    }
    data.update(overrides)
    return data


class TestApiKeyAuth:
    def test_all_routes_open_when_token_unset(self, monkeypatch):
        monkeypatch.delenv("API_TOKEN", raising=False)
        assert client.get("/api/stats").status_code == 200
        assert client.get("/api/events").status_code == 200
        assert client.get("/api/config/roi").status_code == 200

    def test_protected_routes_reject_missing_key(self, monkeypatch):
        monkeypatch.setenv("API_TOKEN", "secret-token-123")
        try:
            for path in ("/api/stats", "/api/events", "/api/nodes", "/api/config/roi"):
                r = client.get(path)
                assert r.status_code == 401, path
        finally:
            monkeypatch.delenv("API_TOKEN")

    def test_protected_routes_accept_header_key(self, monkeypatch):
        monkeypatch.setenv("API_TOKEN", "secret-token-123")
        try:
            r = client.get("/api/stats", headers={"X-API-Key": "secret-token-123"})
            assert r.status_code == 200
        finally:
            monkeypatch.delenv("API_TOKEN")

    def test_protected_routes_accept_query_key(self, monkeypatch):
        monkeypatch.setenv("API_TOKEN", "secret-token-123")
        try:
            r = client.get("/api/stats", params={"api_key": "secret-token-123"})
            assert r.status_code == 200
        finally:
            monkeypatch.delenv("API_TOKEN")

    def test_wrong_key_rejected(self, monkeypatch):
        monkeypatch.setenv("API_TOKEN", "secret-token-123")
        try:
            r = client.get("/api/stats", headers={"X-API-Key": "wrong"})
            assert r.status_code == 401
        finally:
            monkeypatch.delenv("API_TOKEN")

    def test_health_stays_open(self, monkeypatch):
        monkeypatch.setenv("API_TOKEN", "secret-token-123")
        try:
            assert client.get("/api/health").status_code == 200
        finally:
            monkeypatch.delenv("API_TOKEN")

    def test_event_post_requires_key(self, monkeypatch):
        monkeypatch.setenv("API_TOKEN", "secret-token-123")
        try:
            r = client.post("/api/events", data=_event_payload())
            assert r.status_code == 401
            r = client.post(
                "/api/events",
                data=_event_payload(),
                headers={"X-API-Key": "secret-token-123"},
            )
            assert r.status_code == 200
        finally:
            monkeypatch.delenv("API_TOKEN")

    def test_uploads_static_requires_key(self, monkeypatch):
        monkeypatch.setenv("API_TOKEN", "secret-token-123")
        try:
            # Existing snapshot files live under /uploads/snapshots
            r = client.get("/uploads/snapshots/nonexistent.jpg")
            assert r.status_code == 401  # middleware runs before static 404
        finally:
            monkeypatch.delenv("API_TOKEN")

    def test_ws_dashboard_rejects_bad_key(self, monkeypatch):
        monkeypatch.setenv("API_TOKEN", "secret-token-123")
        try:
            with pytest.raises(Exception):
                with client.websocket_connect("/ws/dashboard?api_key=wrong"):
                    pass
        finally:
            monkeypatch.delenv("API_TOKEN")


class TestEventValidation:
    def test_invalid_event_type_rejected(self):
        r = client.post(
            "/api/events",
            data=_event_payload(event_type="HACKED"),
        )
        assert r.status_code == 422
        assert "Invalid event_type" in r.json()["detail"]

    def test_non_image_snapshot_rejected(self):
        r = client.post(
            "/api/events",
            data=_event_payload(),
            files={"snapshot": ("snap.jpg", io.BytesIO(FAKE_IMAGE), "image/jpeg")},
        )
        assert r.status_code == 422
        assert "JPEG or PNG" in r.json()["detail"]

    def test_valid_jpeg_snapshot_accepted(self):
        r = client.post(
            "/api/events",
            data=_event_payload(track_id="42"),
            files={"snapshot": ("snap.jpg", io.BytesIO(VALID_JPEG), "image/jpeg")},
        )
        assert r.status_code == 200

    def test_invalid_preview_image_rejected(self):
        r = client.post(
            "/api/nodes/validation-node/preview",
            files={"image": ("preview.jpg", io.BytesIO(FAKE_IMAGE), "image/jpeg")},
        )
        assert r.status_code == 422


class TestEventIdempotency:
    def test_duplicate_event_uid_returns_same_event(self):
        uid = "unique-uid-test-001"
        r1 = client.post(
            "/api/events",
            data=_event_payload(track_id="7", event_uid=uid),
            files={"snapshot": ("snap.jpg", io.BytesIO(VALID_JPEG), "image/jpeg")},
        )
        assert r1.status_code == 200
        r2 = client.post(
            "/api/events",
            data=_event_payload(track_id="7", event_uid=uid),
            files={"snapshot": ("snap.jpg", io.BytesIO(VALID_JPEG), "image/jpeg")},
        )
        assert r2.status_code == 200
        assert r1.json()["id"] == r2.json()["id"]
        # No duplicate row created
        r3 = client.get("/api/events", params={"search": "7"})
        ids = [e["id"] for e in r3.json() if e.get("event_uid") == uid]
        assert len(ids) == 1

    def test_event_without_uid_still_works(self):
        r = client.post("/api/events", data=_event_payload(track_id="8"))
        assert r.status_code == 200
        assert r.json()["event_uid"] is None

    def test_json_payload_with_uid(self):
        uid = "unique-uid-json-002"
        body = {
            "node_id": "sec-json",
            "event_type": "LOITERING",
            "track_id": "9",
            "confidence": 0.7,
            "duration_sec": 15.0,
            "event_uid": uid,
        }
        r1 = client.post("/api/events", json=body)
        r2 = client.post("/api/events", json=body)
        assert r1.status_code == 200
        assert r1.json()["id"] == r2.json()["id"]