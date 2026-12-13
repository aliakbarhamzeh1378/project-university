import time
from dataclasses import dataclass
from typing import Dict, Optional, Tuple


@dataclass
class TrackState:
    track_id: int
    inside_roi: bool = False
    intrusion_last_fired: float = 0.0
    roi_enter_time: Optional[float] = None
    loitering_fired: bool = False
    loitering_last_fired: float = 0.0
    last_bbox: Tuple[float, float, float, float] = (0, 0, 0, 0)
    last_confidence: float = 0.0


class EventTracker:
    def __init__(self, cooldown_sec: float = 15.0):
        self.cooldown_sec = cooldown_sec
        self._states: Dict[int, TrackState] = {}

    def update(
        self,
        track_id: int,
        inside_roi: bool,
        bbox: Tuple[float, float, float, float],
        confidence: float,
        loitering_threshold: float,
    ) -> Optional[str]:
        now = time.time()
        state = self._states.setdefault(track_id, TrackState(track_id=track_id))
        state.last_bbox = bbox
        state.last_confidence = confidence

        event: Optional[str] = None

        if inside_roi:
            if not state.inside_roi:
                state.inside_roi = True
                state.roi_enter_time = now
                state.loitering_fired = False
                if now - state.intrusion_last_fired >= self.cooldown_sec:
                    state.intrusion_last_fired = now
                    event = "INTRUSION"
            else:
                dwell = now - (state.roi_enter_time or now)
                if (
                    dwell >= loitering_threshold
                    and now - state.loitering_last_fired >= self.cooldown_sec
                ):
                    state.loitering_fired = True
                    state.loitering_last_fired = now
                    event = "LOITERING"
        else:
            state.inside_roi = False
            state.roi_enter_time = None
            state.loitering_fired = False

        return event

    def get_dwell_time(self, track_id: int) -> float:
        state = self._states.get(track_id)
        if state and state.roi_enter_time is not None:
            return time.time() - state.roi_enter_time
        return 0.0

    def remove(self, track_id: int) -> None:
        self._states.pop(track_id, None)

    def prune(self, active_ids: set) -> None:
        dead = set(self._states) - active_ids
        for tid in dead:
            self.remove(tid)
