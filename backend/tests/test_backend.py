import base64
import io
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from database import init_db
from main import app

init_db()
client = TestClient(app)


class TestHeartbeat:
    def test_post_heartbeat_creates_node(self):
        r = client.post("/api/heartbeat", json={
            "node_id": "test-node",
            "cpu_percent": 25.0,
            "ram_percent": 50.0,
            "fps": 24.0,
            "model_format": "pt",
            "bandwidth_saved_mb": 1.5,
        })
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_nodes_list_returns_node(self):
        client.post("/api/heartbeat", json={
            "node_id": "test-node-2",
            "cpu_percent": 10.0,
            "ram_percent": 30.0,
            "fps": 30.0,
            "model_format": "onnx",
            "bandwidth_saved_mb": 2.0,
        })
        r = client.get("/api/nodes")
        assert r.status_code == 200
        node_ids = [n["node_id"] for n in r.json()]
        assert "test-node-2" in node_ids


class TestEvents:
    def _post_event(self, event_type="INTRUSION", node_id="node-a", track_id="1"):
        fake_jpg = io.BytesIO(b"\xff\xd8\xff\xe0" + b"\x00" * 100)
        return client.post(
            "/api/events",
            data={
                "node_id": node_id,
                "event_type": event_type,
                "track_id": track_id,
                "confidence": "0.92",
                "timestamp": "2026-11-28T10:00:00",
                "duration_sec": "0.0",
                "bbox": "[10,10,50,50]",
            },
            files={"snapshot": ("snap.jpg", fake_jpg, "image/jpeg")},
        )

    def test_post_intrusion_event(self):
        r = self._post_event("INTRUSION")
        assert r.status_code == 200
        data = r.json()
        assert data["event_type"] == "INTRUSION"
        assert data["node_id"] == "node-a"
        assert data["snapshot_url"].startswith("/uploads/snapshots/")

    def test_post_json_base64_event(self):
        b64 = base64.b64encode(b"\xff\xd8\xff\xe0" + b"\x00" * 64).decode()
        r = client.post(
            "/api/events",
            json={
                "node_id": "node-json",
                "event_type": "LOITERING",
                "track_id": "77",
                "confidence": 0.88,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "duration_sec": 12.5,
                "bbox": [10, 20, 60, 120],
                "detected_class": "کل ناحیه پلاک",
                "plate_text": "12 ب 345 ایران 67",
                "snapshot_base64": b64,
            },
        )
        assert r.status_code == 200
        data = r.json()
        assert data["event_type"] == "LOITERING"
        assert data["node_id"] == "node-json"
        assert data["detected_class"] == "کل ناحیه پلاک"
        assert data["plate_text"] == "12 ب 345 ایران 67"
        assert data["snapshot_url"].startswith("/uploads/snapshots/")

    def test_post_loitering_event(self):
        r = self._post_event("LOITERING", track_id="2")
        assert r.status_code == 200
        assert r.json()["event_type"] == "LOITERING"

    def test_get_events_returns_list(self):
        self._post_event()
        r = client.get("/api/events")
        assert r.status_code == 200
        assert isinstance(r.json(), list)
        assert len(r.json()) >= 1

    def test_filter_by_event_type(self):
        self._post_event("INTRUSION", track_id="10")
        r = client.get("/api/events?event_type=INTRUSION")
        assert r.status_code == 200
        for ev in r.json():
            assert ev["event_type"] == "INTRUSION"

    def test_pagination(self):
        for i in range(5):
            self._post_event(track_id=str(100 + i))
        r = client.get("/api/events?limit=2&offset=0")
        assert r.status_code == 200
        assert len(r.json()) <= 2


class TestStats:
    def test_stats_endpoint(self):
        r = client.get("/api/stats")
        assert r.status_code == 200
        data = r.json()
        assert "total_today" in data
        assert "intrusion_count" in data
        assert "loitering_count" in data
        assert "bandwidth_saved_mb" in data
        assert "hourly" in data

    def test_stats_counts_increase(self):
        r_before = client.get("/api/stats").json()["total_today"]
        fake_jpg = io.BytesIO(b"\xff\xd8\xff\xe0" + b"\x00" * 100)
        client.post(
            "/api/events",
            data={
                "node_id": "stats-node",
                "event_type": "INTRUSION",
                "track_id": "99",
                "confidence": "0.8",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "duration_sec": "0.0",
                "bbox": "[]",
            },
            files={"snapshot": ("s.jpg", fake_jpg, "image/jpeg")},
        )
        r_after = client.get("/api/stats").json()["total_today"]
        assert r_after == r_before + 1


class TestROIConfig:
    def test_get_roi(self):
        r = client.get("/api/config/roi")
        assert r.status_code == 200
        data = r.json()
        assert "polygon" in data
        assert "loitering_threshold_sec" in data

    def test_update_roi(self):
        new_poly = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]
        r = client.put("/api/config/roi", json={
            "polygon": new_poly,
            "loitering_threshold_sec": 20.0,
        })
        assert r.status_code == 200
        data = r.json()
        assert data["polygon"] == new_poly
        assert data["loitering_threshold_sec"] == 20.0

    def test_invalid_roi_rejected(self):
        r = client.put("/api/config/roi", json={
            "polygon": [[0.5, 0.5]],
            "loitering_threshold_sec": 10.0,
        })
        assert r.status_code == 422

    def test_empty_roi_allowed(self):
        r = client.put("/api/config/roi", json={
            "polygon": [],
            "loitering_threshold_sec": 10.0,
        })
        assert r.status_code == 200


class TestPreview:
    def test_upload_and_get_preview_image(self):
        fake_jpg = io.BytesIO(b"\xff\xd8\xff\xe0" + b"\x00" * 64)
        r_up = client.post(
            "/api/nodes/preview-test-node/preview",
            files={"image": ("preview.jpg", fake_jpg, "image/jpeg")},
        )
        assert r_up.status_code == 200
        assert r_up.json()["status"] == "ok"

        r_get = client.get("/api/nodes/preview-test-node/preview")
        assert r_get.status_code == 200
        assert r_get.headers["content-type"].startswith("image/jpeg")
        assert r_get.content[:2] == b"\xff\xd8"

    def test_missing_preview_returns_404(self):
        r = client.get("/api/nodes/nonexistent-node-xyz/preview")
        assert r.status_code == 404


class TestHealthAndSearch:
    def test_health_endpoint(self):
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_events_search_filter(self):
        r = client.get("/api/events?search=12")
        assert r.status_code == 200
        assert isinstance(r.json(), list)
