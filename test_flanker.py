import unittest

from flanker import QuitTask, flankers_for


class FlankerTests(unittest.TestCase):
    def test_quit_task_can_be_raised(self):
        with self.assertRaises(QuitTask):
            raise QuitTask

    def test_flankers_for_each_condition(self):
        cases = (
            ("congruent", "left", "left"),
            ("incongruent", "left", "right"),
            ("neutral", "left", "neutral"),
        )
        for condition, target, expected in cases:
            with self.subTest(condition=condition):
                self.assertEqual(flankers_for(condition, target), expected)
