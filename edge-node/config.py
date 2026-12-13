import os

BACKEND_URL: str = os.getenv("BACKEND_URL", "http://127.0.0.1:8000")
NODE_ID: str = os.getenv("NODE_ID", "edge-node-01")
API_TOKEN: str = os.getenv("API_TOKEN", "")

MODEL_NAME: str = os.getenv("MODEL_NAME", "best5.pt")
FALLBACK_MODEL_NAME: str = os.getenv("FALLBACK_MODEL_NAME", "yolo11n.pt")

LOITERING_THRESHOLD_SEC: float = float(os.getenv("LOITERING_THRESHOLD_SEC", "10"))
COOLDOWN_SEC: float = float(os.getenv("COOLDOWN_SEC", "15"))
DETECTION_CONFIDENCE: float = float(os.getenv("DETECTION_CONFIDENCE", "0.4"))

HEARTBEAT_INTERVAL: float = float(os.getenv("HEARTBEAT_INTERVAL", "5"))
CONFIG_POLL_INTERVAL: float = float(os.getenv("CONFIG_POLL_INTERVAL", "5"))
PREVIEW_INTERVAL: float = float(os.getenv("PREVIEW_INTERVAL", "1.0"))

PRIVACY_MODE: bool = os.getenv("PRIVACY_MODE", "false").lower() == "true"
FALLBACK_QUEUE_PATH: str = os.getenv("FALLBACK_QUEUE_PATH", "fallback_queue.json")

SIM_WIDTH: int = 1280
SIM_HEIGHT: int = 720
SIM_FPS: int = 20
