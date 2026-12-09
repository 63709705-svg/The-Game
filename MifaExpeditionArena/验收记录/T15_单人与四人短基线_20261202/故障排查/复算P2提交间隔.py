"""Reconcile the P2 late-wave spikes with native Present calls, peer submissions and process samples."""
import csv
import json
from bisect import bisect_left, bisect_right
from pathlib import Path
from statistics import median


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main():
    out = Path(__file__).resolve().parent
    base = out.parent
    run = "70ee6c7740a6492b9aaedf6b1500a98a"
    perf = base / "四人原始房" / run / "performance"
    late = base / "四人晚潮" / run
    source = base / "四人选卡" / run / "复算" / "dxgi_frames.csv"
    seat_info = read_json(late / "晚潮逐席复算.json")["seats"]
    owners = read_json(perf / "seat_processes.json")
    frequency = read_json(perf / "frame_capture.json")["clock_start"]["frequency_hz"]
    assert owners["run"] == run and frequency == 10_000_000

    def qpc_ticks(row):
        value, remainder = divmod(int(row["counter_ns"]), 100)
        assert remainder == 0
        return value

    markers = [r for r in rows(perf / "natural_markers.csv") if r["seat"] == "2"]
    start, = [qpc_ticks(r) for r in markers if r["event"] == "EXPEDITION_STAGE" and r["stage"] == "4"]
    end, = [qpc_ticks(r) for r in markers if r["event"] == "BOSS_SPAWN"]
    choices = [r for r in markers if r["event"] == "CHOICE_WORLD" and start <= qpc_ticks(r) <= end]
    assert [r["paused"] for r in choices] == ["1", "0"] * 5
    pauses = [(qpc_ticks(a), qpc_ticks(b)) for a, b in zip(choices[::2], choices[1::2])]
    owners_by_pid = {str(owner["pid"]): seat for seat, owner in owners["seats"].items()}
    frames = {seat: [] for seat in seat_info}
    for row in rows(source):
        seat = owners_by_pid[row["ProcessId"]]
        if int(row["SwapChainAddress"], 16) != int(seat_info[seat]["chain"], 16):
            continue
        finish = int(row["QpcTime"])
        duration = float(row["MsBetweenPresents"])
        begin = finish - round(duration * frequency / 1000)
        frames[seat].append((begin, finish, duration, row))
    ends = {seat: [row[1] for row in items] for seat, items in frames.items()}
    process = rows(perf / "P2" / "process.csv")
    sample_times = [float(r["qpc_s"]) for r in process]
    recorded = {int(r["to_ns"]) // 100 for r in rows(late / "长帧与开卡.csv")
                if r["seat"] == "2" and r["choice_relation"] == "active"}
    active = []
    found = []
    for i, (a, b, ms, row) in enumerate(frames["2"]):
        if not start <= a < b <= end or any(a < right and b > left for left, right in pauses):
            continue
        inside, outside = float(row["PreviousPresentCallMs"]), float(row["OutsidePreviousCallMs"])
        assert abs(ms - inside - outside) < .0002
        active.append((ms, inside, outside))
        if ms <= 50:
            continue
        assert b in recorded and row["PreviousThreadId"] == row["ThreadId"] and row["MatchedSDKMs"]
        data = dict(qpc_start=a, qpc_end=b, seconds_from_stage4=round((a-start)/frequency, 4),
                    interval_ms=ms, previous_present_ms=inside, outside_previous_present_ms=outside,
                    present_thread=int(row["ThreadId"]), frameview_ms=float(row["MatchedSDKMs"]),
                    following_interval_ms=frames["2"][i+1][2], second_following_interval_ms=frames["2"][i+2][2])
        for seat in ("1", "3", "4"):
            times = ends[seat]
            first, last = bisect_right(times, a), bisect_right(times, b)
            overlap = [r[2] for r in frames[seat][first:last+1] if r[0] < b and r[1] > a]
            data[f"P{seat}_submissions_in_gap"] = last - first
            data[f"P{seat}_max_overlapping_ms"] = max(overlap)
        before = process[bisect_right(sample_times, a/frequency)-1]
        after = process[bisect_left(sample_times, b/frequency)]
        for label, sample in (("before", before), ("after", after)):
            assert int(sample["pid"]) == owners["seats"]["2"]["pid"] and sample["window_observed"] == "1"
            data[f"process_{label}_qpc_s"] = sample["qpc_s"]
            for k in ("foreground", "minimized", "working_set_B", "private_B"):
                data[f"{label}_{k}"] = int(sample[k])
        found.append(data)
    assert len(active) == seat_info["2"]["frame_intervals"]["active"]["frames"]
    assert {r["qpc_end"] for r in found} == recorded and len(found) == 13
    with (out / "P2逐峰提交与进程.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(found[0]))
        writer.writeheader()
        writer.writerows(found)
    normal = [r for r in active if r[0] <= 50]
    summary = dict(run=run, late_active=len(active), spikes=len(found), comparison=len(normal),
                   normal_median_present_ms=median(r[1] for r in normal),
                   spike_median_present_ms=median(r["previous_present_ms"] for r in found),
                   spike_max_present_ms=max(r["previous_present_ms"] for r in found),
                   spike_min_pct_outside=min(r["outside_previous_present_ms"]/r["interval_ms"]*100 for r in found),
                   all_three_peers_submitted=sum(all(r[f"P{s}_submissions_in_gap"]>0 for s in (1,3,4)) for r in found),
                   other_seat_overlapping_50ms=sum(any(r[f"P{s}_max_overlapping_ms"]>50 for s in (1,3,4)) for r in found))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
