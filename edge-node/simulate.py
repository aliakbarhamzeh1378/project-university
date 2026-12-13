import time
from typing import Iterator, Tuple

import cv2
import numpy as np

from config import SIM_FPS, SIM_HEIGHT, SIM_WIDTH


def _make_person_rect(t: float, idx: int):
    speed = 60 + idx * 25
    x = int((t * speed + idx * 200) % (SIM_WIDTH - 80))
    y = int(200 + 80 * np.sin(t * 0.7 + idx))
    return x, y, x + 50, y + 120


def synthetic_frames(duration_sec: float = 60) -> Iterator[Tuple[np.ndarray, float]]:
    frame_delay = 1.0 / SIM_FPS
    start = time.time()
    frame_count = 0
    fps_estimate = float(SIM_FPS)

    while True:
        t = time.time() - start
        if 0 < duration_sec < t:
            break

        frame = np.zeros((SIM_HEIGHT, SIM_WIDTH, 3), dtype=np.uint8)
        frame[:] = (20, 20, 30)

        for gx in range(0, SIM_WIDTH, 80):
            cv2.line(frame, (gx, 0), (gx, SIM_HEIGHT), (40, 40, 50), 1)
        for gy in range(0, SIM_HEIGHT, 60):
            cv2.line(frame, (0, gy), (SIM_WIDTH, gy), (40, 40, 50), 1)

        for idx in range(2):
            x1, y1, x2, y2 = _make_person_rect(t, idx)
            colour = (0, 200, 100) if idx == 0 else (100, 100, 220)
            cv2.rectangle(frame, (x1, y1), (x2, y2), colour, -1)
            cv2.putText(
                frame,
                f"P{idx}",
                (x1 + 5, y1 + 20),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (255, 255, 255),
                1,
            )

        cv2.putText(
            frame,
            f"SIM t={t:.1f}s fps={fps_estimate:.1f}",
            (10, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (200, 200, 200),
            2,
        )

        frame_count += 1
        if frame_count % SIM_FPS == 0:
            elapsed = time.time() - start
            fps_estimate = frame_count / max(elapsed, 1e-6)

        yield frame, fps_estimate
        time.sleep(frame_delay)
