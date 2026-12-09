"""Archive a completed third ten-round session and reconcile three independent, equal-protocol runs."""
import argparse
import csv
from hashlib import file_digest
import json
from os.path import relpath
from pathlib import Path
from shutil import copyfile

from compare_camp_memory import compare_first_field, encounter_evidence, read
from verify_camp_memory import verify as verify_camps
from verify_camp_regions import verify as verify_regions


LABELS = ("原建怪", "普通怪复用", "复用与宿主修正")


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def checksum(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def archive(source, destination):
    log, = source.glob("lua_player01_*.log")
    files = [log, source / "cleanup.json", *(source / "performance" / name for name in
             ("process.csv", "markers.csv", "target.json", "camp_options.json"))]
    files.extend(sorted((source / "performance").glob("camp_region*")))
    hashes = {}
    for file in files:
        name = file.relative_to(source)
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        expected = checksum(file)
        if not target.exists():
            copyfile(file, target)
        if checksum(target) != expected:
            raise ValueError(f"Archive disagrees with original: {name}")
        hashes[name.as_posix()] = expected
    write_json(destination / "原件SHA256.json", hashes)


def combine(reports, directories, labels=LABELS):
    if len({report["run"] for report in reports}) != len(labels):
        raise ValueError("Expected independent game clients for each supplied configuration")
    measurements, trends, traces, totals = [], {}, [], {}
    for label, report, directory in zip(labels, reports, directories, strict=True):
        workload, trace = encounter_evidence(directory)
        traces.append(trace)
        windows = report["camp_windows"]
        cycles = {g["round"]: g for g in report["gameplay"]["cycles"]}
        if (report["exit"]["remaining"] != 0 or list(cycles) != list(range(1, 11))
                or [w["cycle"] for w in windows] != list(range(11))):
            raise ValueError(f"Incomplete natural run: {label}")
        log, = directory.glob("lua_player01_*.log")
        resources = {}
        with log.open("rb") as lines:
            for line in lines:
                if b" event=CAMP_MEMORY_END " not in line:
                    continue
                fields = dict(item.split(b"=", 1) for item in line.split(b"[MIFA] ", 1)[1].split() if b"=" in item)
                if fields[b"run"].decode() != report["run"]:
                    raise ValueError(f"Camp report identifier does not match source log: {label}")
                cycle = int(fields[b"cycle"])
                if cycle in (0, 1, 10):
                    resources[cycle] = {k.decode(): v.decode() for k, v in fields.items()
                                        if k not in (b"client", b"round", b"mode", b"tick", b"event", b"counter_ns", b"run")}
        if set(resources) != {0, 1, 10}:
            raise ValueError(f"Missing initial, first or final resource counts: {label}")
        totals[label] = dict(run=report["run"], pid=report["process"]["pid"], cases=report["gameplay"]["cases"],
                             camp_resources=resources,
                             wins=sum(g["outcome"] == "win" for g in cycles.values()),
                             final_balance=cycles[10]["balance"],
                             late_spawns=sum(workload[i]["ordinary_spawns"] for i in range(7, 11)),
                             late_deaths=sum(workload[i]["ordinary_deaths"] for i in range(7, 11)),
                             late_hits=sum(cycles[i]["unique_damage_events"] for i in range(7, 11)),
                             total_spawns=sum(s["ordinary_spawns"] for s in workload.values()),
                             total_native_created=sum(s["fresh_units"] for s in workload.values()),
                             total_reuses=sum(s["reused_units"] for s in workload.values()))
        for w in windows:
            index = w["cycle"]
            game = cycles.get(index, {})
            r = dict(label=label, cycle=index, tail_samples=w["final_four_s_samples"], balance=w["balance"],
                     field_ticks=game.get("field_ticks"), outcome=game.get("outcome"),
                     unique_hits=game.get("unique_damage_events"))
            for key in ("private", "working_set"):
                field = key + "_median_B"
                r[key + "_MiB"] = w[field] / 1048576
                r[key + "_from_first_camp_MiB"] = (w[field] - windows[1][field]) / 1048576 if index else None
                r[key + "_local_range_MiB"] = w[key + "_range_B"] / 1048576
            for key in ("ordinary_spawns", "fresh_units", "reused_units", "ordinary_deaths", "pickups", "choices", "acid_shots"):
                r[key] = workload[index][key] if index else None
            measurements.append(r)
        trends[label] = report["memory_trends"]
    result = {"measurements": measurements, "trends": trends, "totals": totals,
              "first_field_reuse_vs_fixed": compare_first_field(traces[1], traces[2])}
    if len(traces) == 4:
        result["first_field_after_scene_fix"] = compare_first_field(traces[2], traces[3])
    return result


def render(destination, comparison, regional, previous_reports):
    rows, totals = comparison["measurements"], comparison["totals"]
    lookup = {(row["label"], row["cycle"]): row for row in rows}
    groups = " | ".join(LABELS)
    changes = [lookup[label,10]["private_MiB"] - lookup[label,6]["private_MiB"] for label in LABELS]
    last_label = LABELS[-1]
    rising = sum(lookup[last_label,i]["private_MiB"] > lookup[last_label,i-1]["private_MiB"] for i in range(7,11))
    lines = ["# 三组同进程十局自然远征", "",
             f"从第6次至第10次回营，原建怪、普通怪复用、复用加宿主修正三组的进程私有字节分别变化 "
             f"**{changes[0]:+.3f}、{changes[1]:+.3f}、{changes[2]:+.3f} MiB**。第三组后四段有{rising}段高于上一次回营。"
             "每种代码配置各运行一次，逐局实际工作量见下表。", "",
             "三组均在同一台机器各启动一个单人正式镜头客户端，按1倍速连续打完10局，分别把游戏引擎随机种子设定并回读为150628。"
             "普通四席自然房未指定数值种子，成绩另行归档。",
             "", "在每次原生结算、入账、回营、重载后完整回收 Lua 垃圾并静置10秒，取末4秒的 Windows 私有字节和工作集中位数。"
             "第0窗是单独的初始营地。第三组使用宿主压缩修正，保持逐生命绑定原生死亡监听，并用原有进程句柄在主窗前段采集私有区域。",
             "", "## 每次回营的内存", "",
             "每格依次为私有字节 / 工作集（MiB），括号内为各组末4秒样本数。", "",
             f"| 营地 | {groups} |", "|---|---:|---:|---:|"]
    for i in range(11):
        cells = [f"{r['private_MiB']:.3f} / {r['working_set_MiB']:.3f}（{r['tail_samples']}）"
                 for r in (lookup[label,i] for label in LABELS)]
        lines.append("| " + (f"第{i}次回营" if i else "初始营地") + " | " + " | ".join(cells) + " |")
    lines.extend(["", "## 同组营地之间的变化", "", "数值依次为私有字节 / 工作集（MiB）。", "",
                  f"| 区间 | {groups} |", "|---|---:|---:|---:|"])
    for a, b in ((1,10), (6,10), (6,7), (7,8), (8,9), (9,10)):
        cells = []
        for label in LABELS:
            first, last = lookup[label,a], lookup[label,b]
            cells.append(f"{last['private_MiB']-first['private_MiB']:+.3f} / "
                         f"{last['working_set_MiB']-first['working_set_MiB']:+.3f}")
        lines.append(f"| 第{a} → {b}次 | " + " | ".join(cells) + " |")
    lines.extend(["", "## 实际战斗工作量", "",
                  "单元格依次为普通怪生成（原生新建 / 复用）、普通怪死亡数、唯一伤害次数和胜负。完整逐局 CSV 保留拾取、选卡、投酸及到账余额。", "",
                  f"| 局次 | {groups} |", "|---:|---:|---:|---:|"])
    for i in range(1,11):
        cells = [f"{r['ordinary_spawns']}（{r['fresh_units']}/{r['reused_units']}），{r['ordinary_deaths']}，"
                 f"{r['unique_hits']}，{'胜' if r['outcome']=='win' else '负'}" for r in (lookup[label,i] for label in LABELS)]
        lines.append(f"| {i} | " + " | ".join(cells) + " |")
    lines.extend(["", f"| 核验 | {groups} |", "|---|---:|---:|---:|"])
    for name, fields in (("自然胜场 / 检查项 / 最终余额", ("wins","cases","final_balance")),
                         ("第7至10局普通怪生成 / 死亡 / 唯一伤害", ("late_spawns","late_deaths","late_hits")),
                         ("十局普通怪生成 / 原生新建 / 复用", ("total_spawns","total_native_created","total_reuses"))):
        lines.append("| " + name + " | " + " | ".join(" / ".join(str(totals[label][k]) for k in fields) for label in LABELS) + " |")
    resource_keys = ("heroes","enemies","projectiles","warnings","orbs","choice","areas","particles","tracked_units",
                     "old_units","old_particles","timers","ctimers","ltimers","round_timers","old_timers","stale_callbacks","audio","loops","demands")
    lines.extend(["", "## 再次进入营地时的资源", "", "每格顺序为初始营地 / 第1次回营 / 第10次回营，均由原生日志读取。",
                  "", f"| 日志计数 | {groups} |", "|---|---:|---:|---:|"])
    for key in resource_keys:
        cells = [" / ".join(totals[label]["camp_resources"][i][key] for i in (0,1,10)) for label in LABELS]
        lines.append(f"| {key} | " + " | ".join(cells) + " |")
    lines.extend(["", "## 第三组附带的 Windows 区域快照", "",
                  f"11个营地中通过目标身份、主窗时间和逐基址总账核对的快照有{regional['valid_snapshots']}张。"
                  "各基址使用本次进程内的匿名标识，出现于两个窗的同一基址可能经历过释放与重新分配。"])
    if regional["camps"]:
        scanned = regional["camps"]
        lines.append("")
        lines.append(f"有效读取耗时 {min(s['scan_ms'] for s in scanned):.1f} 至 {max(s['scan_ms'] for s in scanned):.1f} 毫秒，"
                     f"读取完成与末4秒计量窗的最短间隔为 {min(s['gap_before_counter_tail_s'] for s in scanned):.3f} 秒。")
    for segment in regional["segments"]:
        lines.extend(["", f"第{segment['from']}至第{segment['to']}次回营的私有区域已提交量变动 "
                      f"{segment['change_in_private_commit_B']/1048576:+.3f} MiB，同基址净变化 "
                      f"{segment['same_base_commit_change_B']/1048576:+.3f} MiB，新出现基址 "
                      f"{segment['new_base_commit_B']/1048576:+.3f} MiB，消失基址 "
                      f"{segment['gone_base_commit_B']/1048576:+.3f} MiB。"])
    links = [f"[{label}原始复核]({Path(relpath(path, destination)).as_posix()})"
             for label, path in zip(LABELS[:2], previous_reports)]
    appendix = Path("附录_第5局野外阶跃/阶跃与原生死亡对照.md")
    if (destination / appendix).is_file():
        lines.extend(["", f"第五局较大的野外增量、同期死亡事件和邻窗对照见 [野外阶跃附录]({appendix.as_posix()})。"])
    lines.extend(["", " · ".join(links + ["[第三组逐局复核](十局复核.json)", "[三组逐局数值](三组逐局实测.csv)",
                  "[三组原生工作量与资源](三组同条件对照.json)", "[区域复核](营地私有区域复核.json)",
                  "[第三组实际启动开关](performance/camp_options.json)", "[原件校验](原件SHA256.json)",
                  "[退出回执](cleanup.json)"]) + "。"])
    (destination / "三组十局回营.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--original", type=Path, required=True, help="First stock-client camp report")
    parser.add_argument("--reuse", type=Path, required=True, help="Verified ordinary-reuse camp report")
    options = parser.parse_args()
    # Validate the full run before admitting a new dataset into the comparison.
    latest = verify_camps(options.source)
    original, reuse = read(options.original), read(options.reuse)
    comparison = combine((original, reuse, latest), (options.original.parent, options.reuse.parent, options.source))
    launch = json.loads((options.source / "performance" / "camp_options.json").read_text(encoding="utf-8"))
    actual = set(launch["lua_options"])
    if not (launch["run"] == latest["run"] and launch["suite"] == "campmemory" and launch["players"] == 1
            and launch["game_camera"] and launch["camp_regions"] and not launch["screenshots"]
            and {"lua_mifa_meta@soak30", "lua_mifa_camp_memory@yes", "lua_mifa_comparison_seed@150628"} <= actual
            and not actual.intersection({"lua_mifa_natural_party@yes", "lua_mifa_capture@yes", "lua_mifa_stock_enemy_lives@yes"})):
        raise ValueError("Unexpected launcher settings for the final camp comparison")
    comparison["latest_launch_options"] = launch
    regional = verify_regions(options.source, latest)
    archive(options.source, options.destination)
    write_json(options.destination / "十局复核.json", latest)
    write_json(options.destination / "三组同条件对照.json", comparison)
    write_json(options.destination / "营地私有区域复核.json", regional)
    table = comparison["measurements"]
    with (options.destination / "三组逐局实测.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=table[0])
        writer.writeheader()
        writer.writerows(table)
    render(options.destination, comparison, regional, (options.original, options.reuse))
    print(json.dumps(comparison["totals"], ensure_ascii=False))
    print(f"Verified {regional['valid_snapshots']}/11 early-window region snapshots")


if __name__ == "__main__":
    main()
