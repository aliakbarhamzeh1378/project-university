import base64
import json
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

import aiofiles
from fastapi import (
    Depends,
    FastAPI,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from auth import (
    authorize_websocket,
    check_request,
    log_startup_mode,
    require_api_key,
)
from database import Event, EdgeNode, ROIConfig, get_db, init_db
from schemas import (
    EventOut,
    HeartbeatIn,
    NodeOut,
    ROIConfigIn,
    ROIConfigOut,
    StatsOut,
)
from ws_manager import manager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("backend")

UPLOAD_DIR = Path("uploads/snapshots")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
PREVIEW_DIR = Path("uploads/previews")
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

NODE_OFFLINE_SEC = 15
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_EVENT_TYPES = {"INTRUSION", "LOITERING"}
JPEG_MAGIC = b"\xff\xd8\xff"
PNG_MAGIC = b"\x89PNG"

DEFAULT_CORS_ORIGINS = "http://127.0.0.1:5173,http://localhost:5173"


def _safe_node_filename(node_id: str) -> str:
    safe = "".join(c for c in node_id if c.isalnum() or c in ("-", "_"))
    if not safe:
        raise HTTPException(status_code=400, detail="Invalid node_id")
    return f"{safe}.jpg"


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _snapshot_url_for(snapshot_path: Optional[str]) -> Optional[str]:
    # NOTE: the API key is appended client-side (frontend adds ?api_key=),
    # so secrets never leak into API/WS payloads or logs.
    if not snapshot_path:
        return None
    return f"/uploads/snapshots/{Path(snapshot_path).name}"


def _validate_event_type(event_type: str) -> str:
    if event_type not in ALLOWED_EVENT_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid event_type '{event_type}'. Allowed: {sorted(ALLOWED_EVENT_TYPES)}",
        )
    return event_type


def _validate_image_bytes(data: bytes) -> None:
    """Ensure uploaded snapshots are real JPEG/PNG images (magic bytes)."""
    if not (data.startswith(JPEG_MAGIC) or data.startswith(PNG_MAGIC)):
        raise HTTPException(
            status_code=422,
            detail="Snapshot must be a JPEG or PNG image",
        )


def _event_to_out(event: Event) -> EventOut:
    return EventOut(
        id=event.id,
        node_id=event.node_id,
        event_type=event.event_type,
        track_id=event.track_id,
        confidence=event.confidence,
        timestamp=event.timestamp,
        duration_sec=event.duration_sec,
        bbox=event.bbox,
        snapshot_path=event.snapshot_path,
        snapshot_url=_snapshot_url_for(event.snapshot_path),
        detected_class=event.detected_class,
        plate_text=event.plate_text,
        event_uid=event.event_uid,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger.info("Database initialised.")
    log_startup_mode()
    yield


app = FastAPI(title="Smart Surveillance Backend", version="1.1.0", lifespan=lifespan)

_cors_origins = [
    o.strip() for o in os.getenv("CORS_ORIGINS", DEFAULT_CORS_ORIGINS).split(",") if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")


@app.middleware("http")
async def protect_uploads(request: Request, call_next):
    """Guard static snapshot/preview files when API-key auth is enabled."""
    if request.url.path.startswith("/uploads/") and not check_request(request):
        return JSONResponse(status_code=401, content={"detail": "Invalid or missing API key"})
    return await call_next(request)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "timestamp": _utc_now_naive().isoformat()}


def _refresh_node_statuses(db: Session):
    cutoff = _utc_now_naive() - timedelta(seconds=NODE_OFFLINE_SEC)
    db.query(EdgeNode).filter(
        EdgeNode.last_seen < cutoff, EdgeNode.status == "online"
    ).update({"status": "offline"})
    db.commit()


@app.post("/api/events", response_model=EventOut, dependencies=[Depends(require_api_key)])
async def create_event(request: Request, db: Session = Depends(get_db)):
    content_type = request.headers.get("content-type", "")
    snapshot_bytes: Optional[bytes] = None
    event_uid: Optional[str] = None

    if "application/json" in content_type:
        body = await request.json()
        node_id = str(body["node_id"])
        event_type = str(body["event_type"])
        track_id = str(body["track_id"])
        confidence = float(body["confidence"])
        timestamp_str = str(body.get("timestamp", _utc_now_naive().isoformat()))
        duration_sec = float(body.get("duration_sec", 0.0))
        raw_bbox = body.get("bbox", "[]")
        bbox = raw_bbox if isinstance(raw_bbox, str) else json.dumps(raw_bbox)
        detected_class = body.get("detected_class")
        plate_text = body.get("plate_text")
        raw_uid = body.get("event_uid")
        event_uid = str(raw_uid) if raw_uid else None
        b64_img = body.get("snapshot_base64") or body.get("snapshot_b64")
        if b64_img:
            if "," in b64_img:
                b64_img = b64_img.split(",", 1)[1]
            snapshot_bytes = base64.b64decode(b64_img)
    else:
        form = await request.form()
        try:
            node_id = str(form["node_id"])
            event_type = str(form["event_type"])
            track_id = str(form["track_id"])
            confidence = float(form["confidence"])
            timestamp_str = str(form.get("timestamp", _utc_now_naive().isoformat()))
            duration_sec = float(form.get("duration_sec", 0.0))
            bbox = str(form.get("bbox", "[]"))
            detected_class = str(form["detected_class"]) if form.get("detected_class") else None
            plate_text = str(form["plate_text"]) if form.get("plate_text") else None
            raw_uid = form.get("event_uid")
            event_uid = str(raw_uid) if raw_uid else None
        except KeyError as exc:
            raise HTTPException(status_code=422, detail=f"Missing required field: {exc}")

        snapshot = form.get("snapshot")
        if snapshot is not None and hasattr(snapshot, "read"):
            snapshot_bytes = await snapshot.read()

    event_type = _validate_event_type(event_type)
    if snapshot_bytes:
        _validate_image_bytes(snapshot_bytes)

    # Idempotency: a retried delivery with the same event_uid returns the
    # already-stored event instead of creating a duplicate.
    if event_uid:
        existing = db.query(Event).filter(Event.event_uid == event_uid).first()
        if existing is not None:
            return _event_to_out(existing)

    try:
        ts = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00"))
        if ts.tzinfo is not None:
            ts = ts.astimezone(timezone.utc).replace(tzinfo=None)
    except Exception:
        ts = _utc_now_naive()

    snapshot_path: Optional[str] = None
    if snapshot_bytes:
        if len(snapshot_bytes) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Snapshot exceeds 10 MB limit")
        filename = f"{uuid.uuid4().hex}.jpg"
        file_path = UPLOAD_DIR / filename
        async with aiofiles.open(file_path, "wb") as f:
            await f.write(snapshot_bytes)
        snapshot_path = str(file_path)

    event = Event(
        node_id=node_id,
        event_type=event_type,
        track_id=track_id,
        confidence=confidence,
        timestamp=ts,
        duration_sec=duration_sec,
        bbox=bbox,
        snapshot_path=snapshot_path,
        detected_class=detected_class,
        plate_text=plate_text,
        event_uid=event_uid,
    )
    db.add(event)
    try:
        db.commit()
    except IntegrityError:
        # Race on concurrent duplicate event_uid: return the stored event.
        db.rollback()
        existing = db.query(Event).filter(Event.event_uid == event_uid).first()
        if existing is not None:
            return _event_to_out(existing)
        raise
    db.refresh(event)

    snapshot_url = _snapshot_url_for(snapshot_path)

    await manager.broadcast(
        {
            "type": "new_event",
            "data": {
                "id": event.id,
                "node_id": event.node_id,
                "event_type": event.event_type,
                "track_id": event.track_id,
                "confidence": event.confidence,
                "timestamp": event.timestamp.isoformat(),
                "duration_sec": event.duration_sec,
                "bbox": event.bbox,
                "snapshot_path": event.snapshot_path,
                "snapshot_url": snapshot_url,
                "detected_class": event.detected_class,
                "plate_text": event.plate_text,
                "event_uid": event.event_uid,
            },
        }
    )

    return _event_to_out(event)


@app.get("/api/events", response_model=List[EventOut], dependencies=[Depends(require_api_key)])
def list_events(
    event_type: Optional[str] = Query(None),
    node_id: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    q = db.query(Event)
    if event_type:
        q = q.filter(Event.event_type == event_type)
    if node_id:
        q = q.filter(Event.node_id == node_id)
    if search:
        like = f"%{search}%"
        q = q.filter(
            or_(
                Event.plate_text.ilike(like),
                Event.detected_class.ilike(like),
                Event.node_id.ilike(like),
                Event.track_id.ilike(like),
            )
        )
    if start_date:
        try:
            q = q.filter(Event.timestamp >= datetime.fromisoformat(start_date))
        except Exception:
            pass
    if end_date:
        try:
            q = q.filter(Event.timestamp <= datetime.fromisoformat(end_date))
        except Exception:
            pass
    rows = q.order_by(Event.timestamp.desc(), Event.id.desc()).offset(offset).limit(limit).all()
    return [_event_to_out(ev) for ev in rows]


@app.get("/api/stats", response_model=StatsOut, dependencies=[Depends(require_api_key)])
def get_stats(db: Session = Depends(get_db)):
    today_start = _utc_now_naive().replace(hour=0, minute=0, second=0, microsecond=0)
    all_today = db.query(Event).filter(Event.timestamp >= today_start).all()

    total_today = len(all_today)
    intrusion_count = sum(1 for e in all_today if e.event_type == "INTRUSION")
    loitering_count = sum(1 for e in all_today if e.event_type == "LOITERING")

    nodes = db.query(EdgeNode).all()
    bw_saved = sum(n.bandwidth_saved_mb for n in nodes)

    hourly: dict = {}
    for e in all_today:
        h = e.timestamp.hour
        if h not in hourly:
            hourly[h] = {"hour": h, "intrusion": 0, "loitering": 0}
        key = e.event_type.lower()
        if key in hourly[h]:
            hourly[h][key] += 1

    return StatsOut(
        total_today=total_today,
        intrusion_count=intrusion_count,
        loitering_count=loitering_count,
        bandwidth_saved_mb=round(bw_saved, 3),
        hourly=[hourly[h] for h in sorted(hourly.keys())],
    )


@app.post("/api/heartbeat", dependencies=[Depends(require_api_key)])
async def post_heartbeat(payload: HeartbeatIn, db: Session = Depends(get_db)):
    node = db.query(EdgeNode).filter(EdgeNode.node_id == payload.node_id).first()
    now = _utc_now_naive()
    if node is None:
        node = EdgeNode(node_id=payload.node_id)
        db.add(node)

    node.last_seen = now
    node.cpu_percent = payload.cpu_percent
    node.ram_percent = payload.ram_percent
    node.fps = payload.fps
    node.model_format = payload.model_format
    node.bandwidth_saved_mb = payload.bandwidth_saved_mb
    node.status = "online"
    db.commit()

    await manager.broadcast(
        {
            "type": "heartbeat",
            "data": {
                "node_id": node.node_id,
                "last_seen": node.last_seen.isoformat(),
                "cpu_percent": node.cpu_percent,
                "ram_percent": node.ram_percent,
                "fps": node.fps,
                "model_format": node.model_format,
                "bandwidth_saved_mb": node.bandwidth_saved_mb,
                "status": node.status,
            },
        }
    )
    return {"status": "ok"}


@app.get("/api/nodes", response_model=List[NodeOut], dependencies=[Depends(require_api_key)])
def list_nodes(db: Session = Depends(get_db)):
    _refresh_node_statuses(db)
    return db.query(EdgeNode).all()


@app.post("/api/nodes/{node_id}/preview", dependencies=[Depends(require_api_key)])
async def upload_node_preview(node_id: str, image: UploadFile = File(...)):
    filename = _safe_node_filename(node_id)
    file_path = PREVIEW_DIR / filename
    tmp_path = PREVIEW_DIR / f".tmp_{filename}"
    content = await image.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Preview image exceeds 10 MB limit")
    _validate_image_bytes(content)
    async with aiofiles.open(tmp_path, "wb") as f:
        await f.write(content)
    tmp_path.replace(file_path)

    await manager.broadcast(
        {
            "type": "preview_updated",
            "data": {
                "node_id": node_id,
                "preview_url": f"/api/nodes/{node_id}/preview",
                "updated_at": _utc_now_naive().isoformat(),
            },
        }
    )
    return {"status": "ok", "preview_url": f"/api/nodes/{node_id}/preview"}


@app.get(
    "/api/nodes/{node_id}/preview",
    dependencies=[Depends(require_api_key)],
)
def get_node_preview(node_id: str):
    filename = _safe_node_filename(node_id)
    file_path = PREVIEW_DIR / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="No live preview frame available yet")
    return FileResponse(
        path=str(file_path),
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


@app.get(
    "/api/config/roi",
    response_model=ROIConfigOut,
    dependencies=[Depends(require_api_key)],
)
def get_roi(db: Session = Depends(get_db)):
    roi = db.query(ROIConfig).first()
    if roi is None:
        raise HTTPException(status_code=404, detail="ROI config not found")
    return ROIConfigOut(
        polygon=json.loads(roi.polygon_json),
        loitering_threshold_sec=roi.loitering_threshold_sec,
        updated_at=roi.updated_at,
    )


@app.put(
    "/api/config/roi",
    response_model=ROIConfigOut,
    dependencies=[Depends(require_api_key)],
)
async def update_roi(payload: ROIConfigIn, db: Session = Depends(get_db)):
    if len(payload.polygon) > 0 and len(payload.polygon) < 3:
        raise HTTPException(status_code=422, detail="Polygon must have >= 3 points or be empty")
    roi = db.query(ROIConfig).first()
    if roi is None:
        roi = ROIConfig()
        db.add(roi)
    roi.polygon_json = json.dumps(payload.polygon)
    roi.loitering_threshold_sec = payload.loitering_threshold_sec
    roi.updated_at = _utc_now_naive()
    db.commit()
    db.refresh(roi)

    await manager.broadcast(
        {
            "type": "roi_updated",
            "data": {
                "polygon": payload.polygon,
                "loitering_threshold_sec": payload.loitering_threshold_sec,
            },
        }
    )

    return ROIConfigOut(
        polygon=json.loads(roi.polygon_json),
        loitering_threshold_sec=roi.loitering_threshold_sec,
        updated_at=roi.updated_at,
    )


@app.websocket("/ws/dashboard")
async def ws_dashboard(websocket: WebSocket):
    if not await authorize_websocket(websocket):
        return
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await manager.disconnect(websocket)
