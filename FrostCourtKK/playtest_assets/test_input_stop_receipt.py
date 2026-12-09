import unittest

from verify_input_pair import Missing, stop


class StopReceiptTests(unittest.TestCase):
    def observations(self, positions, release=7):
        rows = [
            dict(event="INPUT", player="1", mask="0", tick=str(release), source="injected"),
            dict(event="INPAIR_ORDER", player="1", stage="stop_axis", cmd="5", tick=str(release)),
        ]
        for tick, x in enumerate(positions, 1):
            rows.append(dict(event="INPAIR_SAMPLE", player="1", stage="stop_axis",
                             step=str(tick), tick=str(tick), x=str(x), y="0"))
        return rows

    def test_deadline_starts_at_acknowledged_release(self):
        report = stop(self.observations(list(range(0, 80, 10)) + [70] * 22), 1, "stop_axis")
        self.assertEqual(report["status"], "通过")
        self.assertEqual(report["settled_after_ticks"], 1)
        self.assertEqual(report["stable_window_steps"], [9, 27])

    def test_drift_after_the_deadline_fails(self):
        report = stop(self.observations([0] * 12 + [3] * 18), 1, "stop_axis")
        self.assertEqual(report["status"], "异常")

    def test_short_observation_does_not_pass(self):
        with self.assertRaises(Missing):
            stop(self.observations([0] * 25, release=8), 1, "stop_axis")


if __name__ == "__main__":
    unittest.main()
