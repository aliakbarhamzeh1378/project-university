import threading
from typing import List, Optional, Tuple

from shapely.geometry import Point, Polygon


class ROIManager:
    def __init__(self):
        self._lock = threading.RLock()
        self._polygon_coords: List[Tuple[float, float]] = []
        self._polygon: Optional[Polygon] = None
        self._loitering_threshold: float = 10.0

    def update(
        self,
        coords: List[List[float]],
        loitering_threshold: float = 10.0,
    ) -> None:
        with self._lock:
            self._loitering_threshold = loitering_threshold
            if len(coords) >= 3:
                self._polygon_coords = [(c[0], c[1]) for c in coords]
                self._polygon = Polygon(self._polygon_coords)
            else:
                self._polygon_coords = []
                self._polygon = None

    def is_active(self) -> bool:
        with self._lock:
            return self._polygon is not None and self._polygon.is_valid

    def contains_point(self, nx: float, ny: float) -> bool:
        with self._lock:
            if self._polygon is None:
                return False
            return self._polygon.contains(Point(nx, ny))

    def contains_bbox_center(
        self, bbox: Tuple[float, float, float, float], frame_w: int, frame_h: int
    ) -> bool:
        x1, y1, x2, y2 = bbox
        cx = ((x1 + x2) / 2) / frame_w
        cy = ((y1 + y2) / 2) / frame_h
        return self.contains_point(cx, cy)

    @property
    def loitering_threshold(self) -> float:
        with self._lock:
            return self._loitering_threshold

    @property
    def coords(self) -> List[Tuple[float, float]]:
        with self._lock:
            return list(self._polygon_coords)
