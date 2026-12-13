import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from event_tracker import EventTracker
from roi_manager import ROIManager


class TestROIManager:
    def setup_method(self):
        self.roi = ROIManager()
        self.roi.update([[0.3, 0.3], [0.7, 0.3], [0.7, 0.7], [0.3, 0.7]])

    def test_point_inside(self):
        assert self.roi.contains_point(0.5, 0.5) is True

    def test_point_outside(self):
        assert self.roi.contains_point(0.1, 0.1) is False

    def test_point_on_edge(self):
        result = self.roi.contains_point(0.3, 0.5)
        assert isinstance(result, bool)

    def test_inactive_when_fewer_than_3_points(self):
        roi = ROIManager()
        roi.update([[0.1, 0.1], [0.9, 0.9]])
        assert roi.is_active() is False

    def test_active_with_3_points(self):
        roi = ROIManager()
        roi.update([[0.0, 0.0], [1.0, 0.0], [0.5, 1.0]])
        assert roi.is_active() is True

    def test_contains_bbox_center(self):
        assert self.roi.contains_bbox_center((40, 40, 60, 60), 100, 100) is True

    def test_does_not_contain_outside_bbox(self):
        assert self.roi.contains_bbox_center((0, 0, 10, 10), 100, 100) is False

    def test_loitering_threshold_updated(self):
        self.roi.update([[0.3, 0.3], [0.7, 0.3], [0.7, 0.7], [0.3, 0.7]], loitering_threshold=20.0)
        assert self.roi.loitering_threshold == 20.0

    def test_coords_returned(self):
        assert len(self.roi.coords) == 4


class TestEventTracker:
    def setup_method(self):
        self.tracker = EventTracker(cooldown_sec=5.0)

    def test_intrusion_on_enter(self):
        event = self.tracker.update(1, True, (10, 10, 50, 50), 0.9, loitering_threshold=10.0)
        assert event == "INTRUSION"

    def test_no_event_when_outside(self):
        event = self.tracker.update(2, False, (10, 10, 50, 50), 0.9, loitering_threshold=10.0)
        assert event is None

    def test_intrusion_cooldown_prevents_duplicate(self):
        self.tracker.update(3, True, (0, 0, 10, 10), 0.9, 10.0)
        event2 = self.tracker.update(3, True, (0, 0, 10, 10), 0.9, 10.0)
        assert event2 is None

    def test_re_entry_after_exit(self):
        self.tracker.update(4, True, (0, 0, 10, 10), 0.9, 10.0)
        self.tracker.update(4, False, (0, 0, 10, 10), 0.9, 10.0)
        self.tracker._states[4].intrusion_last_fired = 0
        event = self.tracker.update(4, True, (0, 0, 10, 10), 0.9, 10.0)
        assert event == "INTRUSION"

    def test_loitering_fires_after_threshold(self):
        threshold = 0.1
        self.tracker.update(5, True, (0, 0, 10, 10), 0.9, threshold)
        self.tracker._states[5].roi_enter_time = time.time() - 1.0
        self.tracker._states[5].intrusion_last_fired = 0
        self.tracker._states[5].loitering_last_fired = 0
        event = self.tracker.update(5, True, (0, 0, 10, 10), 0.9, threshold)
        assert event == "LOITERING"

    def test_loitering_cooldown(self):
        threshold = 0.01
        self.tracker.update(6, True, (0, 0, 10, 10), 0.9, threshold)
        self.tracker._states[6].roi_enter_time = time.time() - 1.0
        self.tracker._states[6].loitering_last_fired = 0
        self.tracker.update(6, True, (0, 0, 10, 10), 0.9, threshold)
        event = self.tracker.update(6, True, (0, 0, 10, 10), 0.9, threshold)
        assert event is None

    def test_prune_removes_gone_tracks(self):
        self.tracker.update(7, True, (0, 0, 10, 10), 0.9, 10.0)
        self.tracker.prune({99})
        assert 7 not in self.tracker._states

    def test_dwell_time_zero_when_outside(self):
        assert self.tracker.get_dwell_time(999) == 0.0


class TestPrivacyAndQueue:
    def test_blur_regions_modifies_bbox_pixels(self):
        import numpy as np
        from privacy import blur_regions

        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        frame[20:80, 20:80] = (0, 255, 0)
        frame[20:80, 48:52] = (255, 0, 0)

        blurred = blur_regions(frame, [(20, 20, 80, 80)], face_only=False, kernel=15)
        assert blurred.shape == frame.shape
        assert not np.array_equal(blurred[20:80, 20:80], frame[20:80, 20:80])

    def test_blur_regions_face_only_preserves_lower_body(self):
        import numpy as np
        from privacy import blur_regions

        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        frame[10:90, 20:80] = (0, 255, 0)
        frame[10:90, 48:52] = (255, 0, 0)

        blurred = blur_regions(frame, [(20, 10, 80, 90)], face_only=True, kernel=15)
        assert not np.array_equal(blurred[10:34, 20:80], frame[10:34, 20:80])
        assert np.array_equal(blurred[60:90, 20:80], frame[60:90, 20:80])

    def test_fallback_queue_enqueue_and_persist(self, tmp_path):
        from fallback_queue import FallbackQueue

        q_file = tmp_path / "queue.json"
        q = FallbackQueue(str(q_file))
        assert len(q) == 0
        q.enqueue("http://localhost:8000/api/events", {"event_type": "INTRUSION"}, image_b64="AAAA")
        assert len(q) == 1

        q2 = FallbackQueue(str(q_file))
        assert len(q2) == 1


class TestPlateReader:
    def test_custom_model_class_selection_excludes_null(self):
        from plate_reader import get_inference_classes, is_custom_plate_model

        names = {
            0: "0", 1: "1", 11: "ب", 30: "کل ناحیه پلاک",
            32: "fire", 33: "gun", 34: "null",
        }
        assert is_custom_plate_model(names) is True
        classes = get_inference_classes(names)
        assert 30 in classes
        assert 32 in classes
        assert 33 in classes
        assert 34 not in classes

    def test_decode_valid_iranian_plate(self):
        from plate_reader import decode_plate_characters

        plate_bbox = (100.0, 200.0, 420.0, 260.0)
        char_dets = [
            ((115.0, 210.0, 135.0, 245.0), "1", 0.95),
            ((140.0, 210.0, 160.0, 245.0), "2", 0.94),
            ((170.0, 210.0, 195.0, 245.0), "ب", 0.91),
            ((210.0, 210.0, 230.0, 245.0), "3", 0.93),
            ((235.0, 210.0, 255.0, 245.0), "4", 0.92),
            ((260.0, 210.0, 280.0, 245.0), "5", 0.90),
            ((320.0, 210.0, 340.0, 245.0), "6", 0.96),
            ((345.0, 210.0, 365.0, 245.0), "7", 0.95),
            ((10.0, 10.0, 30.0, 30.0), "9", 0.99),
        ]
        assert decode_plate_characters(plate_bbox, char_dets) == "12 ب 345 ایران 67"

    def test_decode_rejects_incomplete_or_invalid_plate(self):
        from plate_reader import decode_plate_characters

        plate_bbox = (100.0, 200.0, 420.0, 260.0)
        short_dets = [
            ((115.0, 210.0, 135.0, 245.0), "1", 0.95),
            ((140.0, 210.0, 160.0, 245.0), "2", 0.94),
            ((170.0, 210.0, 195.0, 245.0), "ب", 0.91),
            ((210.0, 210.0, 230.0, 245.0), "3", 0.93),
        ]
        assert decode_plate_characters(plate_bbox, short_dets) is None

        wrong_pos = [
            ((115.0 + i * 25, 210.0, 135.0 + i * 25, 245.0), str(i + 1), 0.95)
            for i in range(8)
        ]
        assert decode_plate_characters(plate_bbox, wrong_pos) is None
