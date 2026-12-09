"""按四席重叠测窗汇总本机显卡数据。命令参数为含 gpu.csv 和 performance 的单场目录。"""
import argparse
import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from statistics import median


def summarize(run):
    perf = run / "performance"
    frames = json.loads((perf / "overlap-performance.json").read_text(encoding="utf-8"))
    capture = json.loads((perf / "frame_capture.json").read_text(encoding="utf-8"))
    anchor = capture["clock_start"]
    hz = anchor["frequency_hz"]
    offset = anchor["unix_ns"] / 1e9 - anchor["qpc"] / hz
    end = capture["clock_end"]
    drift_ms = 1000 * (end["unix_ns"] / 1e9 - end["qpc"] / hz - offset)
    samples = []
    with (run / "gpu.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, skipinitialspace=True):
            wall = datetime.strptime(row["timestamp"], "%Y/%m/%d %H:%M:%S.%f").replace(
                tzinfo=timezone(timedelta(hours=8)))
            samples.append((wall.timestamp() - offset, int(row["utilization.gpu [%]"])))
    result = {"run": frames["run"], "clock_drift_ms": round(drift_ms, 3), "phases": {}}
    for phase in ("horde", "rescue", "boss"):
        group = [seat["stages"][phase] for seat in frames["seats"].values()]
        start, finish = max(row["qpc_start_s"] for row in group), min(row["qpc_end_s"] for row in group)
        subset = [(t, v) for t, v in samples if start <= t <= finish]
        values = [v for _, v in subset]
        result["phases"][phase] = {
            "four_seat_common_window_s": round(finish - start, 3),
            "gpu_samples": len(values),
            "first_to_last_gpu_sample_s": round(subset[-1][0] - subset[0][0], 3) if subset else 0,
            "max_sample_spacing_s": round(max((b[0]-a[0] for a, b in zip(subset, subset[1:])), default=0), 3),
            "gpu_median_pct": median(values) if values else None,
            "samples_at_least_90_pct": sum(v >= 90 for v in values),
            "samples_at_least_99_pct": sum(v >= 99 for v in values),
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    results = {
        "口径": "NVIDIA 驱动上报整卡忙碌比例。每 250ms 请求一次，驱动有自己的滑动取样窗口。仅统计四席均已进入且均尚未结束的墙钟测窗。整卡占用不区分各进程，不能据此给某次卡顿分配原因。",
        "runs": [summarize(run) for run in args.runs],
    }
    report = json.dumps(results, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(report + "\n", encoding="utf-8")
    print(report)
