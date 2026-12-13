import argparse
import base64
import json
import logging
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import httpx
import numpy as np
import psutil

import config
from event_tracker import EventTracker
from fallback_queue import FallbackQueue
from plate_reader import extract_tracked_objects, get_inference_classes
from privacy import blur_regions
from roi_manager import ROIManager
from simulate import synthetic_frames

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("edge-node")


def _http_client() -> httpx.Client:
    """HTTP client with API-key auth headers (no headers when token unset)."""
    headers = {"X-API-Key": config.API_TOKEN} if config.API_TOKEN else {}
    return httpx.Client(headers=headers)

# 720p H.264 stream baseline (~1 Mbps = 0.125 MB/s)
_RAW_STREAM_MBPS = 0.125
_bw_lock = threading.Lock()
_snapshot_bytes_sent = 0
_frames_processed = 0
_session_start = time.time()


def _record_bytes_sent(n_bytes: int) -> None:
    global _snapshot_bytes_sent
    with _bw_lock:
        _snapshot_bytes_sent += n_bytes


def _bytes_saved_mb() -> float:
    elapsed = max(time.time() - _session_start, 1.0)
    raw_mb = elapsed * _RAW_STREAM_MBPS
    with _bw_lock:
        actual_mb = _snapshot_bytes_sent / 1_048_576
    return max(raw_mb - actual_mb, 0.0)


def load_model(model_name: str):
    from ultralytics import YOLO

    primary = model_name
    fallback = config.FALLBACK_MODEL_NAME
    try:
        m = YOLO(primary)
        logger.info("Loaded model: %s", primary)
        return m, Path(primary).suffix.lstrip(".") or "pt"
    except Exception as exc:
        if primary == fallback:
            raise
        logger.warning("Could not load %s (%s), falling back to %s", primary, exc, fallback)
        m = YOLO(fallback)
        logger.info("Loaded fallback model: %s", fallback)
        return m, Path(fallback).suffix.lstrip(".") or "pt"


def _post_heartbeat(client: httpx.Client, fps: float, model_fmt: str) -> None:
    bw_saved = round(_bytes_saved_mb(), 3)
    payload = {
        "node_id": config.NODE_ID,
        "cpu_percent": psutil.cpu_percent(interval=None),
        "ram_percent": psutil.virtual_memory().percent,
        "fps": round(fps, 2),
        "model_format": model_fmt,
        "bandwidth_saved_mb": bw_saved,
    }
    try:
        r = client.post(f"{config.BACKEND_URL}/api/heartbeat", json=payload, timeout=5)
        r.raise_for_status()
        logger.debug("Heartbeat ok | fps=%.1f | bw_saved=%.3f MB", fps, bw_saved)
    except Exception as exc:
        logger.warning("Heartbeat failed: %s", exc)


def _poll_roi(client: httpx.Client, roi_manager: ROIManager) -> None:
    try:
        r = client.get(f"{config.BACKEND_URL}/api/config/roi", timeout=5)
        if r.status_code == 200:
            data = r.json()
            coords = data.get("polygon", [])
            threshold = data.get("loitering_threshold_sec", config.LOITERING_THRESHOLD_SEC)
            roi_manager.update(coords, threshold)
    except Exception as exc:
        logger.warning("ROI poll failed: %s", exc)


def _post_event(
    client: httpx.Client,
    queue: FallbackQueue,
    event_type: str,
    track_id: int,
    confidence: float,
    bbox,
    duration_sec: float,
    snapshot_jpg: bytes,
    detected_class: Optional[str] = None,
    plate_text: Optional[str] = None,
) -> None:
    _record_bytes_sent(len(snapshot_jpg))

    payload = {
        "node_id": config.NODE_ID,
        "event_type": event_type,
        "track_id": str(track_id),
        "confidence": round(float(confidence), 4),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "duration_sec": round(duration_sec, 2),
        "bbox": json.dumps([round(float(v), 2) for v in bbox]),
        # Unique id enables backend-side deduplication on retry (idempotency)
        "event_uid": uuid.uuid4().hex,
    }
    if detected_class:
        payload["detected_class"] = detected_class
    if plate_text:
        payload["plate_text"] = plate_text

    url = f"{config.BACKEND_URL}/api/events"
    try:
        r = client.post(
            url,
            data=payload,
            files={"snapshot": ("snapshot.jpg", snapshot_jpg, "image/jpeg")},
            timeout=10,
        )
        r.raise_for_status()
        logger.info(
            "Event sent: %s track=%s class=%s plate=%s | bw_saved=%.3f MB",
            event_type, track_id, detected_class or "person", plate_text or "-", _bytes_saved_mb(),
        )
        queue.flush(client)
    except Exception as exc:
        logger.warning("Event POST failed (%s), queuing locally.", exc)
        b64 = base64.b64encode(snapshot_jpg).decode()
        queue.enqueue(url, payload, b64)


def _ascii_class_tag(detected_class: Optional[str]) -> str:
    if not detected_class:
        return ""
    if detected_class == "کل ناحیه پلاک":
        return "PLATE"
    return detected_class.encode("ascii", errors="ignore").decode("ascii") or "OBJECT"


def _encode_jpeg(frame: np.ndarray, quality: int = 75) -> bytes:
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise RuntimeError("Failed to encode frame to JPEG")
    return buf.tobytes()


def _capture_snapshot(
    frame: np.ndarray,
    bboxes: List[Tuple[float, float, float, float]],
    roi_coords: List[Tuple[float, float]],
    trigger_track_id: int,
    trigger_bbox: Tuple[float, float, float, float],
    event_type: str,
    privacy_mode: bool,
    face_only: bool = False,
    quality: int = 75,
    detected_class: Optional[str] = None,
) -> bytes:
    out = blur_regions(frame, bboxes, face_only=face_only) if (privacy_mode and bboxes) else frame.copy()
    h, w = out.shape[:2]

    if len(roi_coords) >= 3:
        pts = np.array([[int(nx * w), int(ny * h)] for nx, ny in roi_coords], dtype=np.int32)
        cv2.polylines(out, [pts], isClosed=True, color=(255, 160, 50), thickness=2)

    x1, y1, x2, y2 = (int(v) for v in trigger_bbox)
    color = (68, 68, 239) if event_type == "INTRUSION" else (11, 158, 245)
    cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
    tag = _ascii_class_tag(detected_class)
    label = f"{event_type} #{trigger_track_id}"
    if tag:
        label += f" [{tag}]"
    if privacy_mode:
        label += " [PRIVACY]"
    cv2.putText(out, label, (max(x1, 4), max(y1 - 8, 20)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
    return _encode_jpeg(out, quality=quality)


def _encode_preview_jpeg(
    frame: np.ndarray,
    detections: list,
    privacy_mode: bool,
    face_only: bool = False,
    max_width: int = 640,
    quality: int = 55,
) -> bytes:
    bboxes = [d[1] for d in detections]
    out = blur_regions(frame, bboxes, face_only=face_only) if (privacy_mode and bboxes) else frame.copy()

    for item in detections:
        tid, bbox, conf = item[0], item[1], item[2]
        cls_name = item[3] if len(item) > 3 else None
        x1, y1, x2, y2 = (int(v) for v in bbox)
        cv2.rectangle(out, (x1, y1), (x2, y2), (59, 130, 246), 2)
        tag = _ascii_class_tag(cls_name)
        lbl = f"#{tid} {tag} {conf:.0%}".strip()
        cv2.putText(out, lbl, (max(x1, 4), max(y1 - 6, 18)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (59, 130, 246), 1)

    h, w = out.shape[:2]
    if w > max_width:
        scale = max_width / float(w)
        out = cv2.resize(out, (max_width, int(h * scale)), interpolation=cv2.INTER_AREA)

    return _encode_jpeg(out, quality=quality)


def _heartbeat_loop(fps_ref: list, model_fmt: str, stop_event: threading.Event) -> None:
    with _http_client() as client:
        while not stop_event.is_set():
            _post_heartbeat(client, fps_ref[0], model_fmt)
            stop_event.wait(config.HEARTBEAT_INTERVAL)


def _roi_poll_loop(roi_manager: ROIManager, stop_event: threading.Event) -> None:
    with _http_client() as client:
        while not stop_event.is_set():
            _poll_roi(client, roi_manager)
            stop_event.wait(config.CONFIG_POLL_INTERVAL)


def _preview_loop(
    preview_state: dict,
    preview_lock: threading.Lock,
    privacy_mode: bool,
    face_only: bool,
    stop_event: threading.Event,
) -> None:
    if config.PREVIEW_INTERVAL <= 0:
        return
    url = f"{config.BACKEND_URL}/api/nodes/{config.NODE_ID}/preview"
    with _http_client() as client:
        while not stop_event.is_set():
            frame_data = None
            with preview_lock:
                if preview_state["frame"] is not None:
                    frame_data = (preview_state["frame"], list(preview_state["detections"]))
                    preview_state["frame"] = None

            if frame_data is not None:
                try:
                    jpg = _encode_preview_jpeg(
                        frame_data[0],
                        frame_data[1],
                        privacy_mode=privacy_mode,
                        face_only=face_only,
                    )
                    _record_bytes_sent(len(jpg))
                    r = client.post(
                        url,
                        files={"image": ("preview.jpg", jpg, "image/jpeg")},
                        timeout=5,
                    )
                    r.raise_for_status()
                except Exception as exc:
                    logger.debug("Preview upload skipped: %s", exc)

            stop_event.wait(config.PREVIEW_INTERVAL)


def _iter_video_frames(source: str, loop_file: bool = False):
    is_stream = source.isdigit() or source.startswith(("rtsp://", "rtsps://", "http://", "https://"))
    src = int(source) if source.isdigit() else source
    timestamps: deque = deque(maxlen=30)
    backoff = 1.0

    while True:
        cap = cv2.VideoCapture(src)
        if not cap.isOpened():
            if not is_stream:
                logger.error("Cannot open video source: %s", source)
                return
            logger.warning("Stream unreachable (%s), retrying in %.1fs...", source, backoff)
            time.sleep(backoff)
            backoff = min(backoff * 2.0, 15.0)
            continue

        backoff = 1.0
        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                now = time.perf_counter()
                timestamps.append(now)
                if len(timestamps) >= 2:
                    dt = timestamps[-1] - timestamps[0]
                    fps_est = (len(timestamps) - 1) / max(dt, 1e-6)
                else:
                    fps_est = 25.0
                yield frame, fps_est
        finally:
            cap.release()

        if is_stream:
            logger.warning("Stream dropped (%s), reconnecting...", source)
            time.sleep(1.0)
        elif loop_file:
            logger.info("Restarting video file loop: %s", source)
        else:
            break


def run(args: argparse.Namespace) -> None:
    global _frames_processed, _session_start, _snapshot_bytes_sent
    _frames_processed = 0
    _snapshot_bytes_sent = 0
    _session_start = time.time()

    if args.simulate:
        model = None
        model_names = {}
        inference_classes = [0]
        model_fmt = Path(args.model).suffix.lstrip(".") or "pt"
    else:
        model, model_fmt = load_model(args.model)
        model_names = getattr(model, "names", {}) or {}
        inference_classes = get_inference_classes(model_names, track_all=args.track_all_classes)
        logger.info("Tracking %d class(es) from %s", len(inference_classes), args.model)

    roi_manager = ROIManager()
    event_tracker = EventTracker(cooldown_sec=config.COOLDOWN_SEC)
    queue = FallbackQueue(config.FALLBACK_QUEUE_PATH)
    privacy_mode = args.privacy_mode
    face_only = args.privacy_face_only

    event_client = _http_client()
    _poll_roi(event_client, roi_manager)
    queue.flush(event_client)

    fps_ref = [float(config.SIM_FPS if args.simulate else 25)]
    stop_event = threading.Event()
    preview_lock = threading.Lock()
    preview_state = {"frame": None, "detections": []}

    threads = [
        threading.Thread(target=_heartbeat_loop, args=(fps_ref, model_fmt, stop_event), daemon=True),
        threading.Thread(target=_roi_poll_loop, args=(roi_manager, stop_event), daemon=True),
        threading.Thread(
            target=_preview_loop,
            args=(preview_state, preview_lock, privacy_mode, face_only, stop_event),
            daemon=True,
        ),
    ]
    for t in threads:
        t.start()

    logger.info(
        "Edge node started | model=%s | source=%s | privacy=%s",
        model_fmt, "simulate" if args.simulate else args.source, privacy_mode,
    )

    frame_source = (
        synthetic_frames(duration_sec=args.sim_duration)
        if args.simulate
        else _iter_video_frames(args.source, loop_file=args.loop)
    )
    last_bw_log = time.time()

    try:
        for frame, fps_est in frame_source:
            _frames_processed += 1
            fps_ref[0] = fps_est

            if args.simulate:
                h, w = frame.shape[:2]
                t = time.time() - _session_start
                detections = []
                for idx in range(2):
                    speed = 60 + idx * 25
                    x1 = int((t * speed + idx * 200) % (w - 80))
                    y1 = int(200 + 80 * np.sin(t * 0.7 + idx))
                    x2, y2 = x1 + 50, y1 + 120
                    cls_name = "کل ناحیه پلاک" if idx == 0 else "person"
                    plate_txt = "12 ب 345 ایران 67" if idx == 0 else None
                    detections.append((idx + 1, (x1, y1, x2, y2), 0.90, cls_name, plate_txt))

                if not roi_manager.is_active():
                    cx, cy = 0.5, 0.5
                    roi_manager.update(
                        [
                            [cx - 0.2, cy - 0.25],
                            [cx + 0.2, cy - 0.25],
                            [cx + 0.2, cy + 0.25],
                            [cx - 0.2, cy + 0.25],
                        ],
                        config.LOITERING_THRESHOLD_SEC,
                    )
            else:
                results = model.track(
                    frame,
                    persist=True,
                    tracker="bytetrack.yaml",
                    conf=args.conf,
                    imgsz=args.imgsz,
                    classes=inference_classes,
                    verbose=False,
                )
                detections = extract_tracked_objects(
                    results,
                    model_names,
                    track_all_classes=args.track_all_classes,
                )

            active_ids = {d[0] for d in detections}
            event_tracker.prune(active_ids)

            with preview_lock:
                preview_state["frame"] = frame.copy()
                preview_state["detections"] = list(detections)

            all_bboxes = [d[1] for d in detections]

            for track_id, bbox, conf, detected_class, plate_text in detections:
                if detected_class == "کل ناحیه پلاک" and not plate_text:
                    logger.debug("Skipping track=%s: invalid or incomplete plate", track_id)
                    continue

                inside = roi_manager.contains_bbox_center(bbox, frame.shape[1], frame.shape[0])
                dwell = event_tracker.get_dwell_time(track_id)

                event_type = event_tracker.update(
                    track_id,
                    inside,
                    bbox,
                    conf,
                    roi_manager.loitering_threshold,
                )

                if event_type:
                    snapshot = _capture_snapshot(
                        frame=frame,
                        bboxes=all_bboxes,
                        roi_coords=roi_manager.coords,
                        trigger_track_id=track_id,
                        trigger_bbox=bbox,
                        event_type=event_type,
                        privacy_mode=privacy_mode,
                        face_only=face_only,
                        detected_class=detected_class,
                    )
                    _post_event(
                        event_client,
                        queue,
                        event_type,
                        track_id,
                        conf,
                        bbox,
                        dwell,
                        snapshot,
                        detected_class=detected_class,
                        plate_text=plate_text,
                    )

            if time.time() - last_bw_log >= 10.0:
                last_bw_log = time.time()
                logger.info(
                    "Telemetry | fps=%.1f | frames=%d | bandwidth_saved=%.3f MB",
                    fps_est, _frames_processed, _bytes_saved_mb(),
                )

    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
    finally:
        stop_event.set()
        event_client.close()
        logger.info(
            "Session ended | frames=%d | bandwidth_saved=%.2f MB",
            _frames_processed,
            _bytes_saved_mb(),
        )


def main():
    parser = argparse.ArgumentParser(description="Smart Surveillance Edge Node")
    parser.add_argument("--source", default="0", help="Camera index, RTSP URL, or video path")
    parser.add_argument("--simulate", action="store_true", help="Use synthetic frames (no camera)")
    parser.add_argument("--sim-duration", type=float, default=60, help="Simulate duration in seconds")
    parser.add_argument("--loop", action="store_true", help="Loop local video file indefinitely")
    parser.add_argument("--model", default=config.MODEL_NAME, help="YOLO model file (.pt or .onnx)")
    parser.add_argument("--conf", type=float, default=config.DETECTION_CONFIDENCE, help="Confidence threshold")
    parser.add_argument("--imgsz", type=int, default=640, help="Inference image size")
    parser.add_argument("--privacy-mode", action="store_true", default=config.PRIVACY_MODE)
    parser.add_argument("--privacy-face-only", action="store_true", help="Blur only upper 30% (face region)")
    parser.add_argument("--track-all-classes", action="store_true", help="Track all non-null classes individually")
    args = parser.parse_args()
    run(args)


if __name__ == "__main__":
    main()
