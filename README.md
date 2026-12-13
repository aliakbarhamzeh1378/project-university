# Smart Surveillance System for Automated Event Detection and Real-Time Web Monitoring

Event-driven edge surveillance system using YOLO + ByteTrack on the edge node, a FastAPI + SQLite + WebSocket backend, and a Persian RTL React monitoring dashboard.

## Architecture

```text
[Video / Camera / RTSP]
        |
        v
  edge-node/
    - YOLO (best5.pt / yolo11n.pt / ONNX) + ByteTrack
    - Shapely polygon ROI + Intrusion / Loitering / Cooldown
    - Iranian plate parser (2 digits + 1 letter + 3 digits + static ایران + 2 digits)
    - Privacy blur + local JSON fallback queue (idempotent retry via event_uid)
        |
        |  POST /api/events, POST /api/heartbeat, POST /api/nodes/{id}/preview
        |  GET  /api/config/roi          (X-API-Key header auth)
        v
  backend/
    - FastAPI + SQLite (WAL mode) + WebSocket (/ws/dashboard?api_key=...)
    - API-key authentication (X-API-Key / ?api_key=), input validation
    - Static snapshot & preview serving (/uploads, key-protected)
        |
        v
  frontend/
    - React + Vite + Tailwind (Persian RTL dashboard)
    - Live camera preview, event feed, interactive ROI canvas, Recharts analytics
    - Multi-node selector, real online/offline status
```

## Project Structure

- `edge-node/` - Python inference loop, ROI geometry, plate reader, privacy blur, fallback queue, ONNX export & benchmark
- `backend/` - FastAPI server, SQLite database, WebSocket broadcaster, API-key auth, integration tests
- `frontend/` - React + Vite + Tailwind monitoring dashboard
- `start.sh` - Single-command launcher (auto-creates venvs, installs deps, generates API token)

## Setup

`start.sh` handles first-run setup automatically (virtualenvs, pip/npm installs, token generation). For manual setup:

### Backend
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Edge Node
```bash
cd edge-node
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Frontend
```bash
cd frontend
npm install
cp .env.example .env.local   # fill VITE_API_KEY to match backend API_TOKEN
```

## Running

Quick start (all services together):
```bash
./start.sh --source 0
```

Or with a video file / simulated mode:
```bash
./start.sh --source /path/to/video.mp4
./start.sh --simulate --sim-duration 120
```

Dashboard URL: `http://127.0.0.1:5173`

On first run, `start.sh` generates a `.env` file containing a random `API_TOKEN` and writes the same token to `frontend/.env.local` so all three services share it.

## Security

- **API-key auth**: when the `API_TOKEN` env var is set, every `/api/*` route (except `/api/health`), the `/uploads` static mount, and the dashboard WebSocket require the key via the `X-API-Key` header or an `api_key` query parameter (query form is used for `<img>` and WebSocket, which cannot set headers). With `API_TOKEN` unset the server logs a warning and runs in open dev mode.
- **CORS** is restricted to the dashboard origin(s) via `CORS_ORIGINS` (default: `http://127.0.0.1:5173,http://localhost:5173`).
- **Input validation**: `event_type` is whitelisted (`INTRUSION`/`LOITERING`); uploaded snapshots/previews must have real JPEG/PNG magic bytes.
- **Idempotency**: the edge node attaches a unique `event_uid` (UUID) to every event; retried deliveries (e.g. from the fallback queue) never create duplicate rows.
- **Path safety**: node ids are sanitized for filenames; snapshot files use random UUID names.

## Environment Variables

### Backend

| Variable | Default | Description |
|---|---|---|
| `API_TOKEN` | *(unset)* | Shared secret for API-key auth. Unset = open dev mode (warns at startup) |
| `CORS_ORIGINS` | `http://127.0.0.1:5173,http://localhost:5173` | Comma-separated allowed dashboard origins |
| `DB_PATH` | `surveillance.db` | SQLite database file path |

### Edge Node

| Variable | Default | Description |
|---|---|---|
| `BACKEND_URL` | `http://127.0.0.1:8000` | Backend base URL |
| `NODE_ID` | `edge-node-01` | Edge node identifier |
| `API_TOKEN` | *(unset)* | Must match backend `API_TOKEN` |
| `MODEL_NAME` | `best5.pt` | Primary model (falls back to `yolo11n.pt`) |
| `LOITERING_THRESHOLD_SEC` | `10` | Loitering threshold in seconds |
| `COOLDOWN_SEC` | `15` | Debounce window per track ID and event type |
| `DETECTION_CONFIDENCE` | `0.4` | Minimum detection confidence |
| `PREVIEW_INTERVAL` | `1.0` | Live preview upload interval in seconds (0 to disable) |
| `PRIVACY_MODE` | `false` | Blur detected regions before snapshot upload |

### Frontend (`frontend/.env.local`)

| Variable | Default | Description |
|---|---|---|
| `VITE_API_URL` | *(empty)* | Backend URL; leave empty in dev (Vite proxy handles `/api`, `/uploads`, `/ws`) |
| `VITE_API_KEY` | *(empty)* | Must match backend `API_TOKEN`; `start.sh` writes this automatically |

## Tests

```bash
cd backend && .venv/bin/python -m pytest tests/ -v
cd edge-node && .venv/bin/python -m pytest tests/ -v
cd frontend && npm run build
```

Backend tests cover heartbeats, events, filters, pagination, stats, ROI config, previews, API-key auth, input validation and event idempotency.

## Model Export & Benchmarking

```bash
cd edge-node
.venv/bin/python export_and_benchmark.py --model best5.pt --frames 100
```

> **Note:** `bandwidth_saved_mb` is an *estimate*: it compares bytes actually uploaded (snapshots + previews) against a fixed 720p H.264 baseline (~1 Mbps). It demonstrates the architectural saving of edge processing, not a measured stream comparison.

## Known Limitations / Future Work

- `/api/stats` loads all of today's events into memory — switch to SQL aggregates at scale.
- No snapshot retention/cleanup policy yet (uploads grow unbounded).
- Single global ROI config (not per-node).
- Fallback queue stores base64 images in one JSON file — fine for hundreds of events, not for heavy outage replay.# project-university
