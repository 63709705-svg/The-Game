"""Compare the same client's private bytes at a menu frame with its later field samples."""
import csv
import json
from pathlib import Path
from statistics import median


HERE = Path(__file__).resolve().parent
ROOMS = {
    "172963b3703c4edfa0b3a8ca1522e7c4": "DXGI",
    "ab9b788685574cfdb6076bf16f11a189": "DXGI",
    "5eeb7433dd6e440190791fbb65ff820d": "FrameView",
}
MIB = 1024 ** 2


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def seat_readings(room):
    perf = room / "performance"
    manifest = json.loads((perf / "seat_processes.json").read_text(encoding="utf-8-sig"))
    assert manifest["run"] == room.name and manifest["players"] == 4
    readings = {}
    for seat_key, binding in manifest["seats"].items():
        seat = int(seat_key)
        samples = read_rows(perf / f"P{seat}" / "process.csv")
        assert {int(row["pid"]) for row in samples} == {binding["pid"]}
        readings[seat] = [
            (float(row["qpc_s"]), int(row["private_B"]), int(row["working_set_B"]))
            for row in samples
        ]
    return readings


def measure(samples, start, end):
    window = [row for row in samples if start <= row[0] <= end]
    assert len(window) >= 2, (start, end, len(window))
    return (len(window), window[0][0], window[-1][0],
            median(row[1] for row in window), median(row[2] for row in window))


def main():
    rows = []
    for run, frame_source in ROOMS.items():
        room = HERE.parent / run
        readings = seat_readings(room)
        for gap in read_rows(room / frame_source / "slow_choice_presents.csv"):
            if float(gap["ms"]) < 1000:
                continue
            start, end = float(gap["from_qpc"]), float(gap["to_qpc"])
            windows = [("before_4s", start - 4, start), ("after_0_to_3s", end, end + 3),
                       ("after_8_to_12s", end + 8, end + 12),
                       ("after_20_to_25s", end + 20, end + 25)]
            for seat, samples in readings.items():
                baseline = measure(samples, start - 4, start)
                for label, low, high in windows:
                    count, first, last, private, resident = measure(samples, low, high)
                    rows.append(dict(run=run, source=frame_source, tick=gap["tick"],
                                     affected_seat=gap["seat"], measured_seat=seat, gap_ms=gap["ms"],
                                     gap_start_qpc=start, gap_end_qpc=end, window=label,
                                     first_qpc=first, last_qpc=last, sample_count=count,
                                     private_MiB=private / MIB, resident_MiB=resident / MIB,
                                     private_change_MiB=(private - baseline[3]) / MIB,
                                     resident_change_MiB=(resident - baseline[4]) / MIB))
    assert len(rows) == 7 * 4 * 4
    with (HERE / "七次秒峰结束后内存读数.csv").open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()

