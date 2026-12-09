"""Offline checks for the supervised natural four-seat exit gate."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from natural_party_performance import verify_renderer_exits


class NaturalRendererExitsTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.run = Path(directory.name) / "room"
        self.perf = self.run / "performance"
        self.perf.mkdir(parents=True)
        owners = {str(i): {"pid": 100+i, "process_start_filetime": 100000+i} for i in range(1, 5)}
        self.mapping = {"run": self.run.name, "players": 4, "seats": owners}
        self.receipt = {"run": self.run.name, "expected_players": 4, "seats": {
            seat: {**owner, "code_before_job_cleanup": 0, "code_after_job_cleanup": 0}
            for seat, owner in owners.items()}}

    def verify(self):
        (self.perf / "seat_exits.json").write_text(json.dumps(self.receipt), encoding="utf-8")
        verify_renderer_exits(self.run, self.perf, self.mapping)

    def test_clean_and_still_active_then_clean(self):
        self.receipt["seats"]["3"]["code_before_job_cleanup"] = 259
        self.verify()

    def test_rejects_fault_before_or_after_shutdown(self):
        renderer = self.receipt["seats"]["1"]
        for before, after in [(259, 0xc0000374), (0xc0000374, 0), (259, 1), (259, 259), (None, 0)]:
            with self.subTest(before=before, after=after):
                renderer.update(code_before_job_cleanup=before, code_after_job_cleanup=after)
                with self.assertRaisesRegex(ValueError, "P1"):
                    self.verify()

    def test_rejects_receipt_for_another_process_with_same_pid(self):
        self.receipt["seats"]["4"]["process_start_filetime"] += 1
        with self.assertRaisesRegex(ValueError, "P4"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
