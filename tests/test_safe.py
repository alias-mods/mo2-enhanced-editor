import logging
import unittest

import support  # noqa: F401  (puts src/ on the path)
from enhanced_editor.qt.safe import safe


class SafeTests(unittest.TestCase):
    def test_swallows_and_logs(self):
        @safe
        def boom():
            raise ValueError("x")
        with self.assertLogs("enhanced_editor.qt.safe", logging.ERROR):
            self.assertIsNone(boom())

    def test_drops_signal_arguments_the_slot_does_not_take(self):
        class Owner:
            calls = 0

            @safe
            def refresh(self):
                Owner.calls += 1
        owner = Owner()
        owner.refresh(3)  # what currentIndexChanged(int) does
        Owner.refresh(owner, "text", True)
        self.assertEqual(Owner.calls, 2)

    def test_keeps_arguments_it_takes(self):
        @safe
        def add(a, b=0, *rest):
            return a + b + sum(rest)
        self.assertEqual(add(1, 2, 3), 6)


if __name__ == "__main__":
    unittest.main()
