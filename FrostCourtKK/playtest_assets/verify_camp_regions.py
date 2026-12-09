"""Reconcile optional early-window virtual-region snapshots with the verified camp counter windows."""
import argparse
from collections import Counter
import json
from pathlib import Path


def totals(first, last, spanning):
    a, b = first["private_allocations"], last["private_allocations"]
    common, added, gone = a.keys() & b.keys(), b.keys() - a.keys(), a.keys() - b.keys()
    changes = {k: b[k]["committed_B"] - a[k]["committed_B"] for k in common}
    largest = sorted(changes.items(), key=lambda item: (-abs(item[1]), item[0]))[:12]
    first_seen = sorted(added, key=lambda k: (-b[k]["committed_B"], k))[:12]
    return {
        "from": first["cycle"], "to": last["cycle"],
        "change_in_private_commit_B": (last["region_types"]["private"]["committed_B"]
                                       - first["region_types"]["private"]["committed_B"]),
        "same_base_count": len(common), "same_base_commit_change_B": sum(changes.values()),
        "new_base_count": len(added), "new_base_commit_B": sum(b[k]["committed_B"] for k in added),
        "gone_base_count": len(gone), "gone_base_commit_B": -sum(a[k]["committed_B"] for k in gone),
        "largest_new_bases": [
            {"token": k, "final_commit_B": b[k]["committed_B"],
             "series": [{"cycle": row["cycle"], **row["private_allocations"][k]}
                        for row in spanning if k in row["private_allocations"]]} for k in first_seen
        ],
        "largest_same_base_changes": [
            {"token": k, "change_B": v, "observed_in_each_available_window": all(k in row["private_allocations"] for row in spanning),
             "series": [{"cycle": row["cycle"], **row["private_allocations"][k]}
                        for row in spanning if k in row["private_allocations"]]}
            for k, v in largest if v
        ],
    }


def verify(folder, camps):
    identity = camps["process"]
    windows = {row["cycle"]: row for row in camps["camp_windows"]}
    source = folder / "performance" / "camp_regions.jsonl"
    error_file = source.with_name("camp_region_unavailable.json")
    data = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line] if source.exists() else []
    duplicates = {cycle for cycle, n in Counter(row["cycle"] for row in data).items() if n > 1}
    verified, issues = {}, []
    for row in data:
        cycle = row["cycle"]
        window = windows.get(cycle)
        if cycle in duplicates or window is None:
            issues.append({"cycle": cycle, "reason": "unknown or repeated camp snapshot"})
        elif any(row[k] != identity[k] for k in ("pid", "run", "creation_filetime")):
            issues.append({"cycle": cycle, "reason": "unmatched supervised process"})
        elif row["status"] != "sampled":
            issues.append({"cycle": cycle, "reason": row.get("reason", row["status"])})
        elif not (window["window_qpc_start_s"] <= row["scan_start_qpc_s"] <= row["scan_end_qpc_s"]
                  <= min(window["window_qpc_start_s"] + 2, window["window_qpc_end_s"] - 4)):
            issues.append({"cycle": cycle, "reason": "outside the early two-second interval"})
        elif sum(region["committed_B"] for region in row["private_allocations"].values()) != row["region_types"]["private"]["committed_B"]:
            issues.append({"cycle": cycle, "reason": "private base sum disagrees with region totals"})
        else:
            verified[cycle] = row
    report = {
        "run": identity["run"], "pid": identity["pid"], "valid_snapshots": len(verified),
        "missing_or_unusable": sorted(windows.keys() - verified.keys()), "issues": issues,
        "failure_note": json.loads(error_file.read_text(encoding="utf-8")) if error_file.exists() else None,
        "camps": [
            {"cycle": i, "scan_ms": row["scan_ms"], "ready_after_start_ms": round(
                (row["scan_end_qpc_s"] - windows[i]["window_qpc_start_s"]) * 1000, 2),
             "gap_before_counter_tail_s": windows[i]["window_qpc_end_s"] - 4 - row["scan_end_qpc_s"],
             "region_types": row["region_types"], "private_bases": len(row["private_allocations"])}
            for i, row in sorted(verified.items())
        ],
        "intervals": [], "segments": [],
    }
    for end in sorted(windows):
        if end-1 in verified and end in verified:
            report["intervals"].append(totals(verified[end-1], verified[end], [verified[end-1], verified[end]]))
    last = max(windows)
    for start in (1, last-4):
        if start in verified and last in verified:
            report["segments"].append(totals(verified[start], verified[last],
                                              [verified[i] for i in range(start, last+1) if i in verified]))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--camp-report", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = verify(args.folder, json.loads(args.camp_report.read_text(encoding="utf-8")))
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{result['valid_snapshots']} verified early-window snapshots; missing/unusable: {result['missing_or_unusable']}")
