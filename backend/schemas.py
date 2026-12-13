from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class EventOut(BaseModel):
    id: int
    node_id: str
    event_type: str
    track_id: str
    confidence: float
    timestamp: datetime
    duration_sec: float
    bbox: str
    snapshot_path: Optional[str] = None
    snapshot_url: Optional[str] = None
    detected_class: Optional[str] = None
    plate_text: Optional[str] = None
    event_uid: Optional[str] = None

    model_config = {"from_attributes": True}


class NodeOut(BaseModel):
    node_id: str
    last_seen: datetime
    cpu_percent: float
    ram_percent: float
    fps: float
    model_format: str
    bandwidth_saved_mb: float
    status: str

    model_config = {"from_attributes": True}


class HeartbeatIn(BaseModel):
    node_id: str
    cpu_percent: float
    ram_percent: float
    fps: float
    model_format: str = "pt"
    bandwidth_saved_mb: float = 0.0


class ROIConfigOut(BaseModel):
    polygon: List[List[float]]
    loitering_threshold_sec: float
    updated_at: datetime


class ROIConfigIn(BaseModel):
    polygon: List[List[float]]
    loitering_threshold_sec: float = 10.0


class StatsOut(BaseModel):
    total_today: int
    intrusion_count: int
    loitering_count: int
    bandwidth_saved_mb: float
    hourly: List[dict]
