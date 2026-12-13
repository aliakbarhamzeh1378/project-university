from typing import List, Tuple

import cv2
import numpy as np


def blur_regions(
    frame: np.ndarray,
    bboxes: List[Tuple[float, float, float, float]],
    face_only: bool = False,
    kernel: int = 51,
) -> np.ndarray:
    out = frame.copy()
    h, w = out.shape[:2]

    if kernel % 2 == 0:
        kernel += 1

    for x1, y1, x2, y2 in bboxes:
        x1 = max(0, min(int(x1), w - 1))
        x2 = max(0, min(int(x2), w - 1))
        y1 = max(0, min(int(y1), h - 1))
        y2 = max(0, min(int(y2), h - 1))

        if face_only:
            face_h = max(1, int((y2 - y1) * 0.30))
            y2_blur = min(y1 + face_h, h - 1)
        else:
            y2_blur = y2

        region = out[y1:y2_blur, x1:x2]
        if region.size == 0:
            continue
        out[y1:y2_blur, x1:x2] = cv2.GaussianBlur(region, (kernel, kernel), 0)

    return out
