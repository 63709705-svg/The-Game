"""Recompute the T02-06 results from two Y3 clients and a Windows click receipt."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from math import acos, degrees, dist, isfinite
from pathlib import Path
import re
import struct
from sys import exit


SEATS = (1, 2)
HZ = 20
POS_TOL = 1.0  # cm; rounding and native readback
SPEED_TOL = 0.05
WALL_TOL = 5.0  # cm; existing mifa_wall_check threshold
MOVE_COMMANDS = {1, 2, 3, 4, 11, 12, 16, 18, 21}
STAGES = ("axis", "stop_axis", "diagonal", "stop_diagonal", "wall_ns", "wall_ew",
          "card_before", "card_open", "card_after")
FIELDS = re.compile(r"(\w+)=([^\s]+)")


class Missing(ValueError):
    """Required observation is absent or does not belong to this test."""


def demand(condition, reason):
    if not condition:
        raise Missing(reason)


def rows_of(rows, event, **fields):
    return [r for r in rows if r.get("event") == event and
            all(r.get(k) == str(v) for k, v in fields.items())]


def one(rows, event, **fields):
    hits = rows_of(rows, event, **fields)
    demand(len(hits) == 1, f"{event} {fields} 要求一条记录，找到 {len(hits)} 条")
    return hits[0]


def xy(row):
    point = float(row["x"]), float(row["y"])
    demand(all(isfinite(v) for v in point), "采样坐标不是有限数值")
    return point


def peak(points):
    """True maximum pairwise distance between the observed world positions."""
    unique = list(set(points))
    return max((dist(p, q) for i, p in enumerate(unique) for q in unique[i+1:]), default=0)


def sample(rows, stage, player, count, advancing=True):
    hits = rows_of(rows, "INPAIR_SAMPLE", stage=stage, player=player)
    demand(len(hits) >= count, f"P{player} {stage} 需要至少 {count} 个采样，读到 {len(hits)} 个")
    steps = [int(r["step"]) for r in hits]
    demand(steps == list(range(1, len(hits)+1)), f"P{player} {stage} 的采样序号不连续")
    ticks = [int(r["tick"]) for r in hits]
    if advancing:
        demand(all(b-a == 1 for a, b in zip(ticks, ticks[1:])), f"P{player} {stage} 缺失战斗拍")
    return hits


def outcome(passed, **metrics):
    return dict(status="通过" if passed else "异常", **metrics)


def measured(fn, *args):
    try:
        return fn(*args)
    except (ValueError, KeyError, IndexError, OSError, TypeError) as err:
        return dict(status="证据不足", reason=str(err))


def read_native(path, seat):
    data = path.read_bytes()
    rows = []
    for line_no, line in enumerate(data.decode("utf-8-sig", "replace").splitlines(), 1):
        if "[MIFA] " in line:
            row = dict(FIELDS.findall(line.partition("[MIFA] ")[2]))
            row["line"] = line_no
            row["log_time"] = line.partition("]")[0].lstrip("[")
            rows.append(row)
    demand(rows and {r.get("client") for r in rows} == {str(seat)}, f"{path.name} 角色标签有误")
    runs = {r.get("run") for r in rows}
    demand(len(runs) == 1 and None not in runs, f"{path.name} 混有多个 run 或缺少 run")
    return rows, dict(file=path.name, run=runs.pop(), sha256=hashlib.sha256(data).hexdigest())


def inputs(rows, player, first, last):
    return [r for r in rows_of(rows, "INPUT", player=player) if first <= int(r["tick"]) <= last]


def owner_edges(rows, client):
    plan = {"axis":"W", "stop_axis":"W", "diagonal":"WD", "stop_diagonal":"WD",
            "wall_ns":"W" if client==1 else "S", "wall_ew":"D" if client==1 else "A"}
    local = rows_of(rows,"INPAIR_EDGE")
    demand(local and all(r["seat"]==str(client) and r["source"]=="injected" for r in local),
           "缺少所属端触发的按键边沿或席位不符")
    for stage, keys in plan.items():
        expected = [(key, "0" if stage.startswith("stop") else "1") for key in keys]
        edges = [(r["key"],r["down"]) for r in local if r["stage"]==stage]
        demand(edges==expected, f"{stage} 本端实际边沿 {edges}，预期 {expected}")
    return outcome(True, local_key_edges=len(local), source="local_handler_injection")


def speed(rows, player):
    results, vectors = {}, {}
    for stage, mask in (("axis", 1), ("diagonal", 9)):
        hits = sample(rows, stage, player, 29)
        a, b = hits[8], hits[28]
        p, q = xy(a), xy(b)
        ticks = int(b["tick"]) - int(a["tick"])
        demand(ticks == HZ, f"{stage} 步长为 {ticks} 拍，预期 {HZ} 拍")
        preceding = [r for r in rows_of(rows, "INPUT", player=player)
                     if int(r["tick"]) <= int(a["tick"])]
        demand(preceding and int(preceding[-1]["mask"]) == mask and
               preceding[-1]["source"] in ("hardware", "injected"), f"P{player} {stage} 缺少匹配按键掩码 {mask}")
        demand(all(int(r["mask"]) == mask for r in inputs(rows, player, int(a["tick"])+1, int(b["tick"]))),
               f"P{player} {stage} 稳态段中按键已改变")
        path = [xy(r) for r in hits[8:29]]
        segment = hits[8:29]
        vectors[stage] = (q[0]-p[0], q[1]-p[1])
        results[stage] = dict(ticks=[int(a["tick"]), int(b["tick"])], mask=mask,
                              source=preceding[-1]["source"], start_xy_cm=p, end_xy_cm=q,
                              displacement_cm=round(dist(p, q), 3),
                              path_cm=round(sum(dist(v, w) for v, w in zip(path, path[1:])), 3),
                              native_speeds_cm_s=sorted({float(r["speed"]) for r in segment}),
                              road_states=sorted({int(r["road"]) for r in segment}))
    axis, diagonal = [results[stage]["displacement_cm"] for stage in ("axis", "diagonal")]
    ratio = diagonal / axis if axis else None
    va,vb = vectors["axis"],vectors["diagonal"]
    norm = dist((0,0),va)*dist((0,0),vb)
    heading_difference = degrees(acos(max(-1,min(1,sum(x*y for x,y in zip(va,vb))/norm)))) if norm else 0
    comparable = (results["axis"]["native_speeds_cm_s"] == results["diagonal"]["native_speeds_cm_s"]
                  and results["axis"]["road_states"] == results["diagonal"]["road_states"])
    return outcome(comparable and axis > 55 and diagonal > 55 and abs(ratio-1) <= SPEED_TOL and
                   abs(heading_difference-45) <= 5, duration_s=1, comparable_conditions=comparable,
                   direction_difference_deg=round(heading_difference,2),
                   ratio=round(ratio, 5) if ratio is not None else None, **results)


def stop(rows, player, stage):
    samples = sample(rows, stage, player, 25)
    window = inputs(rows, player, int(samples[0]["tick"])-3, int(samples[-1]["tick"]))
    releases = [r for r in window if r["mask"] == "0"]
    demand(len(releases) == 1, f"P{player} {stage} 未能唯一定位松键回执")
    release = int(releases[0]["tick"])
    demand(not any(int(r["tick"]) > release and r["mask"] != "0" for r in window), "停止观察期出现新方向输入")
    samples_at_release = [s for s in samples if int(s["tick"]) >= release]
    demand(samples_at_release and int(samples_at_release[0]["tick"])-release <= 1, "缺松键当拍或下一拍位置")
    stable = [xy(s) for s in samples[6:25]]
    points = [xy(s) for s in samples_at_release]
    last_moving = max((i for i in range(1,len(points)) if dist(points[i-1], points[i]) > POS_TOL), default=0)
    settling_ticks = int(samples_at_release[last_moving]["tick"])-release
    travel = max(dist(points[0], p) for p in points)
    diameter = peak(stable)
    # A drift consisting of sub-centimetre steps must also settle near the final position.
    missed_settle = max((int(s["tick"])-release+1 for s,p in zip(samples_at_release,points)
                         if dist(p,points[-1]) > POS_TOL), default=0)
    settling_ticks = max(missed_settle, settling_ticks)
    return outcome(diameter <= POS_TOL and settling_ticks <= 2,
                   release_tick=release, first_sample_tick=int(samples_at_release[0]["tick"]),
                   input_source=releases[0]["source"], settled_after_ticks=settling_ticks,
                   settled_after_ms=50*settling_ticks, max_travel_after_release_cm=round(travel, 3),
                   stable_window_steps=[7, 25], stable_diameter_cm=round(diameter, 3))


def wall(rows, player, stage):
    meta = one(rows, "INPAIR_WALL", player=player, stage=stage)
    hits = sample(rows, stage, player, 90)
    nx, ny, edge = (float(meta[k]) for k in ("nx", "ny", "edge"))
    demand((abs(nx), abs(ny)) in ((0, 1), (1, 0)), "无效边界法向量")
    pts = [xy(r) for r in hits]
    gaps = [edge - x*nx - y*ny for x, y in pts]
    late = gaps[-30:]
    masks = {"north":1, "south":4, "east":8, "west":2}
    side = meta["side"]
    active = [r for r in rows_of(rows, "INPUT", player=player) if int(r["tick"]) <= int(hits[-30]["tick"])]
    demand(side in masks and active and active[-1]["mask"] == str(masks[side]), f"{side} 稳态段缺少持续压墙输入")
    held_through = not any(r["mask"] != str(masks[side]) for r in inputs(rows,player,
                            int(hits[-30]["tick"])+1, int(hits[-1]["tick"])-1))
    demand(held_through, f"{side} 后30拍未持续压墙")
    advance, normal_drift, span = gaps[0]-min(late), max(late)-min(late), peak(pts[-30:])
    states = [r["moving"] for r in hits[-30:]]
    return outcome(advance >= 100 and max(late) <= 160 and min(gaps) >= -20 and
                   normal_drift <= WALL_TOL and span <= WALL_TOL,
                   side=side, pressed_mask=masks[side], samples=len(hits), stable_samples=30,
                   stable_tick_range=[int(hits[-30]["tick"]), int(hits[-1]["tick"])],
                   advance_cm=round(advance,3), min_gap_cm=round(min(gaps),3),
                   stable_gap_range_cm=[round(min(late),3),round(max(late),3)],
                   normal_range_cm=round(normal_drift,3), position_diameter_cm=round(span,3),
                   native_moving_state_transitions=sum(a!=b for a,b in zip(states,states[1:])))


def card(rows, client, player):
    ready = one(rows, "INPAIR_CARD_READY", seat=client)
    if client == player:
        sent = one(rows,"CHOICE_INPUT_SENT",source=player,origin="ui",option=ready["option"])
        demand(sent["line"] > ready["line"], "点卡早于按钮就绪")
        input_path = one(rows,"INPAIR_BEGIN")["cards"]
        probes = rows_of(rows, "CHOICE_NATIVE_PROBE",source=player)
        if input_path=="native_control":
            demand(len(probes)==1 and ready["line"] < probes[0]["line"] < sent["line"] and
                   probes[0]["button"]==probes[0]["resolved"] and probes[0]["touch"]=="0",
                   "缺少实际解析控件并派发左键的原生探针")
        elif input_path=="external_mouse":
            demand(not probes, "屏幕点卡回合出现程序触发控件的记录")
        else:
            raise Missing(f"未知点卡路径 {input_path}")
    accepted = one(rows, "CHOICE_INPUT_SYNC", source=player, origin="ui", accepted=1)
    if client == player:
        demand(all(sent[k] == accepted[k] for k in ("option","batch","reward")) and
               sent["line"] <= accepted["line"], "按钮投递与权威回执不匹配")
    before = sample(rows,"card_before",player,15,False)
    during = sample(rows,"card_open",player,5,False)
    after = sample(rows,"card_after",player,45)
    demand(any(r["paused"]=="1" for r in during) and all(r["paused"]=="0" for r in after),
           "缺少真实选卡暂停或恢复的战斗采样")
    demand(before[0]["line"] < accepted["line"] < after[-1]["line"], "权威回执超出位置观察窗")
    trajectory = [xy(r) for r in before+during+after]
    orders = rows_of(rows, "INPAIR_ORDER", player=player)
    controls = [r for r in orders if r["stage"] in ("axis","diagonal","wall_ns","wall_ew") and
                int(r["cmd"]) in MOVE_COMMANDS]
    demand(controls, f"P{player} 原生命令监听未观测到运动正对照")
    observed = [r for r in orders if before[0]["line"] <= r["line"] <= after[-1]["line"]]
    moves = [r for r in observed if int(r["cmd"]) in MOVE_COMMANDS]
    unknown = [r for r in observed if int(r["cmd"]) not in {*range(1,20),21}]
    demand(not unknown, f"卡面有未知命令 {[r['cmd'] for r in unknown]}")
    span = peak(trajectory)
    return outcome(not moves and span <= POS_TOL, option=accepted["option"], batch=accepted["batch"],
                   input_tick=int(accepted["tick"]), positive_control_move_commands=len(controls),
                   card_command_types=dict(Counter(r["cmd"] for r in observed)), move_commands=len(moves),
                   before_samples=len(before), open_samples=len(during), after_samples=len(after),
                   post_click_ticks=int(after[-1]["tick"])-int(after[0]["tick"]), position_diameter_cm=round(span,3))


def agreement(left, right, stages=None):
    def all_positions(rows):
        series = {}
        for r in rows_of(rows,"INPAIR_SAMPLE"):
            if stages and r["stage"] not in stages:
                continue
            key = (r["stage"],int(r["step"]),int(r["player"]))
            demand(key not in series, f"相同采样键重复 {key}")
            series[key] = (int(r["tick"]), xy(r))
        return series
    first, second = all_positions(left), all_positions(right)
    demand(first and second and first.keys()==second.keys(), f"两端采样键不一致，数量 {len(first)}/{len(second)}")
    max_error = max(dist(first[k][1],second[k][1]) for k in first)
    tick_diff = sum(first[k][0]!=second[k][0] for k in first)
    return outcome(tick_diff == 0 and max_error <= 0.1,
                   shared_actor_samples=len(first), different_ticks=tick_diff, max_peer_error_cm=round(max_error,3))


def receipt(path, run, logs):
    demand(path is not None, "缺少 Windows 点击回执")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    demand(data["run"] == run, "Windows 回执 run 与客户端不一致")
    for client, rows in logs.items():
        one(rows, "INPAIR_BEGIN", cards="external_mouse")
    if data.get("method") == "user_mouse":
        demand(data.get("user_confirmed") is True and data.get("confirmation_text","").strip()
               and sorted(data["seats"])==[1,2], "缺少用户亲自操作并确认两席点击的原始说明")
        for client in SEATS:
            ready = one(logs[client], "INPAIR_CARD_READY", seat=client)
            sent = one(logs[client], "CHOICE_INPUT_SENT", source=client, origin="ui", option=ready["option"])
            demand(ready["line"]<sent["line"], f"P{client} 并未在卡片就绪后产生点击")
            for rows in logs.values():
                one(rows, "CHOICE_INPUT_SYNC", source=client, origin="ui", accepted=1,
                    option=sent["option"], batch=sent["batch"], reward=sent["reward"])
        return outcome(True, method="user_mouse",confirmation=data["confirmation_text"],file=path.name,
                       sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    attempts = data["clicks"]
    demand({int(c["seat"]) for c in attempts} == {1,2}, "缺少独立双端窗口点击尝试")
    clicks = []
    for client in SEATS:
        ready = one(logs[client], "INPAIR_CARD_READY", seat=client)
        sent = one(logs[client], "CHOICE_INPUT_SENT", source=client, origin="ui", option=ready["option"])
        match = []
        for click in attempts:
            if int(click["seat"]) != client or click["success"] is not True:
                continue
            demand(click["window_id"] and click["button"]=="left" and str(click["slot"])==ready["index"],
                   f"P{client} OS 目标与卡槽不匹配")
            demand(all(isfinite(float(click[k])) and float(click[k]) >= 0 for k in ("x","y")),
                   f"P{client} 缺少有效窗口像素坐标")
            stamp = datetime.fromisoformat(click["timestamp"].replace("Z","+00:00"))
            demand(stamp.tzinfo is not None, f"P{client} 点击未记录带时区的时间")
            local = stamp.astimezone(timezone(timedelta(hours=8)))
            native = datetime.strptime(f"{local.year}-{sent['log_time']}", "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=local.tzinfo)
            delta = (native-local).total_seconds()
            # Y3's wall-time prefix can lag the host under load. A driver may instead
            # bracket one actual OS click with reads of the owner-specific same-run log.
            bracket = click.get("native_receipt", {})
            observed = (bracket.get("before_count") == 0 and bracket.get("after_count") == 1 and
                        bracket.get("line") == sent["line"] and bracket.get("option") == sent["option"] and
                        bracket.get("batch") == sent["batch"])
            if observed or abs(delta)<=2:
                match.append(dict(click, native_ui_local_time=native.isoformat(),
                                  native_minus_receipt_seconds=round(delta,3),native_option=sent["option"],
                                  correlation="本次点击前后同一原生回执" if observed else "本机与原生日志时间相符"))
        demand(len(match)==1, f"P{client} 原生点卡与 OS 尝试无唯一对应，命中 {len(match)} 次")
        clicks.extend(match)
    demand(len({str(c["window_id"]) for c in clicks})==2,
           "两次点击未分别发往两个客户端")
    return outcome(True, method="window_mouse",clicks=clicks, file=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def captures(directory, run, logs):
    evidence = {}
    for client, rows in logs.items():
        for stage in ("camp", "axis", "stop_axis", "diagonal", "stop_diagonal", "wall_ns",
                      "wall_ew", "card_open", "card_after"):
            record = one(rows, "INPAIR_CAPTURE", seat=client, stage=stage)
            name = f"inpair_{run}_p{client}_{stage}.png"
            demand(record["file"] == name, f"原生截图名称不匹配 {name}")
            data = (directory/name).read_bytes()
            demand(data.startswith(b"\x89PNG\r\n\x1a\n") and data.endswith(b"IEND\xaeB`\x82") and
                   len(data)>32, f"PNG 不完整 {name}")
            width, height = struct.unpack(">II",data[16:24])
            demand((width,height)==(1280,720), f"原生截图尺寸异常 {name}: {width}×{height}")
            evidence[name] = dict(tick=int(record["tick"]),width=width,height=height,
                                  sha256=hashlib.sha256(data).hexdigest())
    return outcome(True, images=evidence)


def summarize_status(states):
    return "异常" if "异常" in states else "证据不足" if "证据不足" in states else "通过"


def verify(folder, receipt_path, captures_dir=None):
    report = dict(protocol="T02-06", units="cm, 20 Hz", rules=dict(
        speed_relative_tolerance=SPEED_TOL, stop_stable_cm=POS_TOL, stop_latency_ticks=2,
        wall_stable_cm=WALL_TOL, choice_position_cm=POS_TOL, peer_agreement_cm=0.1), files={}, clients={})
    logs = {}
    for seat in SEATS:
        files = list(folder.glob(f"lua_player{seat:02d}_*.log"))
        demand(len(files)==1, f"要求一份 P{seat} 原生日志，找到 {len(files)} 份")
        rows, meta = read_native(files[0], seat)
        logs[seat] = rows
        report["files"][f"P{seat}"] = meta
        end = rows_of(rows, "INPAIR_END", owners=2, failures=0)
        begin = rows_of(rows, "INPAIR_BEGIN", owners=2, hz=HZ)
        errors = [r.get("detail") for r in rows_of(rows,"INPAIR_ERROR")]
        checks = dict(scenario_card_input=begin[0].get("cards") if len(begin)==1 else None,
                      suite_end=outcome(True) if len(end)==len(begin)==1 else
                      dict(status="证据不足",reason="缺少唯一的完整开始或正常结束标记", errors=errors),
                      owner_edges=measured(owner_edges,rows,seat))
        checks["native_choice_trace"] = {
            event:[{k:r[k] for k in ("line","log_time","tick","seat","index","source","batch","reward","option",
                                      "origin","accepted","reason","detail","x","y","width","height") if k in r}
                   for r in rows_of(rows,event)] for event in
            ("INPAIR_CARD_READY","CHOICE_INPUT_SENT","CHOICE_INPUT_SYNC","INPAIR_ERROR")}
        for player in SEATS:
            checks[f"P{player}"] = dict(speed=measured(speed,rows,player),
                stop_axis=measured(stop,rows,player,"stop_axis"),stop_diagonal=measured(stop,rows,player,"stop_diagonal"),
                wall_ns=measured(wall,rows,player,"wall_ns"),wall_ew=measured(wall,rows,player,"wall_ew"),
                choice=measured(card,rows,seat,player))
        report["clients"][f"P{seat}"] = checks
    meta1, meta2 = report["files"].values()
    demand(meta1["run"] == meta2["run"] and meta1["sha256"] != meta2["sha256"], "原生日志并非同轮的两个独立客户端")
    report["run"] = meta1["run"]
    report["agreement"] = measured(agreement,logs[1],logs[2])
    report["os_clicks"] = measured(receipt,receipt_path,report["run"],logs)
    states = [report["agreement"]["status"], report["os_clicks"]["status"]]
    if captures_dir:
        report["captures"] = measured(captures,captures_dir,report["run"],logs)
        states.append(report["captures"]["status"])
    for group in report["clients"].values():
        states.append(group["suite_end"]["status"])
        states.append(group["owner_edges"]["status"])
        for player in SEATS:
            states.extend(check["status"] for check in group[f"P{player}"].values())
    report["checks"] = {}
    for name, fields, stages in (
            ("双人停步", ("stop_axis","stop_diagonal"), ("stop_axis","stop_diagonal")),
            ("斜移速度", ("speed",), ("axis","diagonal")),
            ("持续贴墙", ("wall_ns","wall_ew"), ("wall_ns","wall_ew")),
            ("选卡点击", ("choice",), ("card_before","card_open","card_after"))):
        peer = measured(agreement,logs[1],logs[2],stages)
        results = [group[f"P{n}"][key]["status"] for group in report["clients"].values()
                   for n in SEATS for key in fields]
        results.append(peer["status"])
        if name=="选卡点击":
            report["native_choice_observation"] = dict(
                status=summarize_status(results), scenario_input=report["clients"]["P1"]["scenario_card_input"],
                detail="按席核对卡片就绪、本端 UI 发出、双端权威接受、原生移动订单及恢复战斗后45拍的位置")
            results.append(report["os_clicks"]["status"])
        else:
            results.extend(group["owner_edges"]["status"] for group in report["clients"].values())
        report["checks"][name] = dict(status=summarize_status(results), peer=peer)
    report["status"] = summarize_status(states)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--captures", type=Path, help="核对两端的18张原生截图")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = measured(verify, args.logs, args.receipt, args.captures)
    content = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(content+"\n", encoding="utf-8")
    print(content)
    exit(0 if report["status"] == "通过" else 1)
