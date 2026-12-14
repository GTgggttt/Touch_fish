"""局部人体过滤以及进入/新增人员告警的回归测试，不使用摄像头或发送邮件。"""

import unittest

import numpy as np
import torch
from ultralytics.engine.results import Results

from person_filter import filter_truncated_people
from presence_tracker import EventType, PresenceTracker


class PersonFilterTests(unittest.TestCase):
    def make_result(self, boxes, width=1280, height=720):
        data = torch.tensor(
            [list(box) + [0.99, 0] for box in boxes], dtype=torch.float32
        ).reshape(-1, 6)
        return Results(
            orig_img=np.zeros((height, width, 3), dtype=np.uint8),
            path="test.jpg", names={0: "person"}, boxes=data,
        )

    def test_sample_left_side_partial_body_is_rejected(self):
        result = self.make_result([[0, 2, 246, 713]])
        self.assertEqual(len(filter_truncated_people(result).boxes), 0)
        self.assertEqual(len(result.boxes), 1)  # 原始结果保持不变

    def test_each_frame_edge_is_filtered_even_with_high_confidence(self):
        for box in (
            [0, 100, 200, 650], [1100, 100, 1280, 650],
            [400, 0, 600, 650], [400, 100, 600, 720],
        ):
            with self.subTest(box=box):
                self.assertEqual(len(filter_truncated_people(self.make_result([box])).boxes), 0)

    def test_margin_excludes_near_edge_jitter(self):
        result = self.make_result([[10, 100, 200, 650]])
        self.assertEqual(len(filter_truncated_people(result).boxes), 0)
        self.assertEqual(len(filter_truncated_people(result, 0.005).boxes), 1)

    def test_zero_margin_still_excludes_clipped_body(self):
        result = self.make_result([[0, 100, 200, 650]])
        self.assertEqual(len(filter_truncated_people(result, 0).boxes), 0)

    def test_central_person_retained_and_partial_person_removed(self):
        result = self.make_result([[0, 2, 246, 713], [500, 100, 700, 650]])
        filtered = filter_truncated_people(result)
        self.assertEqual(filtered.boxes.xyxy.tolist(), [[500, 100, 700, 650]])
        self.assertEqual(filtered.plot().shape, (720, 1280, 3))

    def test_resolution_independent_margin(self):
        for scale in (0.5, 1, 2):
            with self.subTest(scale=scale):
                boxes = [[v * scale for v in box] for box in
                         ([10, 100, 200, 650], [500, 100, 700, 650])]
                result = self.make_result(boxes, int(1280 * scale), int(720 * scale))
                self.assertEqual(len(filter_truncated_people(result).boxes), 1)

    def test_empty_result_and_plot(self):
        filtered = filter_truncated_people(self.make_result([]))
        self.assertEqual(len(filtered.boxes), 0)
        self.assertEqual(filtered.plot().shape, (720, 1280, 3))

    def test_invalid_margins_are_rejected(self):
        for margin in (-0.01, 0.5, float("nan"), float("inf")):
            with self.subTest(margin=margin), self.assertRaises(ValueError):
                filter_truncated_people(self.make_result([]), margin)

    def test_partial_body_never_triggers_entry_or_reminder(self):
        tracker = PresenceTracker(entry_debounce=3, reminder_interval=5)
        partial = filter_truncated_people(self.make_result([[0, 2, 246, 713]]))
        for now in range(200):
            self.assertIsNone(tracker.update(len(partial.boxes), now))
        self.assertEqual(tracker.confirmed_count, 0)

    def test_central_person_triggers_entry_but_partial_newcomer_does_not(self):
        tracker = PresenceTracker(entry_debounce=3)
        full = [500, 100, 700, 650]
        count = len(filter_truncated_people(self.make_result([full])).boxes)
        self.assertIsNone(tracker.update(count, 0))
        self.assertIsNone(tracker.update(count, 1))
        self.assertEqual(tracker.update(count, 2).type, EventType.ENTRY)

        mixed = self.make_result([full, [0, 2, 246, 713]])
        count = len(filter_truncated_people(mixed).boxes)
        for now in range(3, 10):
            self.assertIsNone(tracker.update(count, now))
        self.assertEqual(tracker.confirmed_count, 1)


if __name__ == "__main__":
    unittest.main()
