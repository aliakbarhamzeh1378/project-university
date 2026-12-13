from typing import Dict, List, Optional, Tuple

PRIMARY_OBJECT_CLASSES = {"کل ناحیه پلاک", "fire", "gun", "person"}
IGNORED_CLASSES = {"null"}
DIGITS = frozenset("0123456789")
PERSIAN_LETTERS = frozenset({
    "الف", "ب", "ت", "ث", "ج", "د", "س", "ش", "ص", "ط",
    "ظ", "ع", "ق", "ل", "م", "ن", "ه\u200d", "ه", "و", "پ",
    "ژ (معلولین و جانبازان)", "ژ", "ی",
})


def is_custom_plate_model(names: Dict[int, str]) -> bool:
    return bool(set(names.values()) & {"کل ناحیه پلاک", "fire", "gun"})


def get_inference_classes(names: Dict[int, str], track_all: bool = False) -> List[int]:
    if not names:
        return [0]
    if is_custom_plate_model(names) or track_all:
        return [cid for cid, cname in names.items() if cname not in IGNORED_CLASSES]
    person_ids = [cid for cid, cname in names.items() if cname == "person"]
    return person_ids if person_ids else list(names.keys())


def _normalize_letter(cname: str) -> str:
    return "ژ" if cname.startswith("ژ") else cname


def is_valid_iranian_plate_tokens(tokens: List[str]) -> bool:
    if len(tokens) != 8:
        return False
    for idx in (0, 1, 3, 4, 5, 6, 7):
        if tokens[idx] not in DIGITS:
            return False
    letter = tokens[2]
    if letter in DIGITS or letter in PRIMARY_OBJECT_CLASSES or letter in IGNORED_CLASSES:
        return False
    return letter in PERSIAN_LETTERS or not letter.isascii()


def format_iranian_plate(tokens: List[str]) -> str:
    letter = _normalize_letter(tokens[2])
    return (
        f"{tokens[0]}{tokens[1]} {letter} "
        f"{tokens[3]}{tokens[4]}{tokens[5]} ایران {tokens[6]}{tokens[7]}"
    )


def decode_plate_characters(
    plate_bbox: Tuple[float, float, float, float],
    char_detections: List[Tuple[Tuple[float, float, float, float], str, float]],
    iou_x_threshold: Optional[float] = None,
) -> Optional[str]:
    px1, py1, px2, py2 = plate_bbox
    pw = max(px2 - px1, 1.0)
    ph = max(py2 - py1, 1.0)
    pad_x = pw * 0.05
    pad_y = ph * 0.08
    x_thresh = iou_x_threshold if iou_x_threshold is not None else max(4.0, pw * 0.035)

    inside_chars: List[Tuple[float, str, float]] = []
    for (cx1, cy1, cx2, cy2), cname, conf in char_detections:
        cx = (cx1 + cx2) * 0.5
        cy = (cy1 + cy2) * 0.5
        if (px1 - pad_x) <= cx <= (px2 + pad_x) and (py1 - pad_y) <= cy <= (py2 + pad_y):
            inside_chars.append((cx, cname, conf))

    if len(inside_chars) < 8:
        return None

    inside_chars.sort(key=lambda item: item[0])

    deduped: List[Tuple[float, str, float]] = []
    for cx, cname, conf in inside_chars:
        if deduped and abs(cx - deduped[-1][0]) < x_thresh:
            if conf > deduped[-1][2]:
                deduped[-1] = (cx, cname, conf)
        else:
            deduped.append((cx, cname, conf))

    tokens = [c[1] for c in deduped]
    if not is_valid_iranian_plate_tokens(tokens):
        return None

    return format_iranian_plate(tokens)


def extract_tracked_objects(
    results,
    model_names: Dict[int, str],
    track_all_classes: bool = False,
) -> List[Tuple[int, Tuple[float, float, float, float], float, str, Optional[str]]]:
    if not results or results[0].boxes is None:
        return []

    boxes = results[0].boxes
    xyxys = boxes.xyxy.cpu().numpy()
    confs = boxes.conf.cpu().numpy()
    clss = boxes.cls.cpu().numpy().astype(int)
    ids = boxes.id.cpu().numpy().astype(int) if boxes.id is not None else [None] * len(xyxys)

    custom_mode = is_custom_plate_model(model_names)

    char_detections: List[Tuple[Tuple[float, float, float, float], str, float]] = []
    primary_items = []

    for tid, box, conf, cls_id in zip(ids, xyxys, confs, clss):
        cname = model_names.get(int(cls_id), str(cls_id))
        if cname in IGNORED_CLASSES:
            continue

        bbox_tuple = tuple(float(v) for v in box)
        if custom_mode and not track_all_classes and cname not in PRIMARY_OBJECT_CLASSES:
            char_detections.append((bbox_tuple, cname, float(conf)))
        elif tid is not None:
            primary_items.append((int(tid), bbox_tuple, float(conf), cname))

    tracked = []
    for tid, bbox_tuple, conf, cname in primary_items:
        plate_text = None
        if cname == "کل ناحیه پلاک" and char_detections:
            plate_text = decode_plate_characters(bbox_tuple, char_detections)
        tracked.append((tid, bbox_tuple, conf, cname, plate_text))

    return tracked
