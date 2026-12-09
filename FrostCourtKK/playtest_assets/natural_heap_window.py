"""Observe a single late-wave heap window in the original seeded solo expedition."""
import re

from solo_heap_trace import BoundHeap


class NaturalHeapWindow(BoundHeap):
    def __init__(self, job, performance, exe):
        super().__init__(job, performance, exe, compressed=True, commit_stacks=True)
        self.meta["selected"] = "round 1 first field sample at/after battle tick 8520, up to 22s"
        self.native_start = None
        self.scans = set()

    def sample(self, stage, qpc):
        if stage not in self.scans:
            self.snapshot_unit_regions(stage, qpc, prefix="natural-regions-")
            self.scans.add(stage)

    def marker(self, line):
        if not any(token in line for token in (b" event=SOAK30_SAMPLE ", b" event=SOAK30_CYCLE_END ",
                                               b" event=CAMP_MEMORY_BEGIN ", b" event=CAMP_MEMORY_END ")):
            return
        fields = dict(re.findall(rb"(\w+)=([^\s]+)", line.split(b"[MIFA] ", 1)[-1]))
        if fields.get(b"run") != self.run.encode() or fields.get(b"client") != b"1":
            return
        event = fields[b"event"]
        qpc = int(fields[b"counter_ns"]) / 1e9
        if event == b"CAMP_MEMORY_BEGIN":
            if fields.get(b"cycle") == b"0" and fields.get(b"phase") == b"prepare":
                self.sample("initial_camp_before_start", qpc)
            return
        if event == b"CAMP_MEMORY_END":
            if fields.get(b"cycle") == b"0":
                self.sample("initial_camp", qpc)
            elif fields.get(b"cycle") == b"1":
                self.sample("returned_camp", qpc)
            return
        if fields.get(b"round") != b"1":
            return
        if event == b"SOAK30_SAMPLE" and fields.get(b"phase") == b"result":
            self.sample("settle_before_click", qpc)
        if event == b"SOAK30_CYCLE_END":
            self.sample("result", qpc)
            return
        if self.native_start is not None and qpc - self.native_start >= 20:
            self.sample("field_end", qpc)
        if self.armed or fields.get(b"phase") != b"field" or int(fields[b"tick"]) < 8520:
            return
        self.armed = True
        self.native_start = qpc
        self.meta.update(native_before_qpc_s=qpc, native_battle_tick=int(fields[b"tick"]))
        try:
            self.start()
        except Exception as error:
            self.meta["error"] = str(error)
            self.meta["status"] = "start_failed"
            self.finish("start_error")
            print("Late-wave heap trial:", self.meta["status"], self.meta["error"], flush=True)
        self.sample("field_start", qpc)
