"""Compare per-seat Present onsets with native game-clock events, one archived room at a time."""
import bisect
import collections
import csv
import ctypes
import json
import os
from pathlib import Path
import re
import statistics
import time


OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
ROOMS = {
    "0af0ebf7", "0dc82f07", "1673a876", "34a108d0", "3b968864", "3f01bd07",
    "45f770ba", "628598b4", "6b06e357", "708467e1", "7dbe3bec", "a62667bc",
    "ad462867", "c1c03cf5", "c78a68e5", "f1e94e96", "f48d6c3f",
}
if os.name == "nt":
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    if not kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x40):
        raise OSError("Could not select idle process priority")

LOG = re.compile(r" mode=manual tick=(\d+) event=(\w+) (.+?) run=")
PROFILE = re.compile(r"callback=game sample_tick=(\d+) start_ns=(\d+) stop_ns=(\d+)")
KEYS = {
    "普通单位成功创建", "怪包首槽成功", "怪包末槽成功", "怪包每槽含失败", "远程敌人创建",
    "近战敌人创建", "7319拍见证单位与四人同点三术", "固定三术之外的范围施法", "夹具四席走位选路", "走位后四拍对照",
    "敌人攻击预警", "敌人重新选定目标", "自然掉落", "灵屑吸附", "队伍经验入账",
    "伤害或生命改变", "阶段时钟或封印节点", "专项断言", "专项每20样本对象日志"}


def event_groups(events):
    groups = collections.defaultdict(set)
    for tick, event, fields in events:
        def mark(group):
            groups[group].add(tick)
        if event == "EXPEDITION_SPAWN":
            mark("怪包每槽含失败")
            if fields.get("result") == "ok":
                mark("普通单位成功创建")
                mark("远程敌人创建" if fields["selected"] == "EN_005" else "近战敌人创建")
                if fields["slot"] == "1":
                    mark("怪包首槽成功")
                if fields["slot"] == fields["pack"]:
                    mark("怪包末槽成功")
        if event == "OVERLAP_CONFIG":
            mark("7319拍见证单位与四人同点三术")
        if event == "AREA_CAST" and tick != 7319:
            mark("固定三术之外的范围施法")
        if event in ("ENEMY_MELEE_WINDUP", "SPIT_WARN"):
            mark("敌人攻击预警")
        if event == "ENEMY_TARGET":
            mark("敌人重新选定目标")
        if event == "XP_ORB_DROP":
            mark("自然掉落")
        if event == "XP_ATTRACT":
            mark("灵屑吸附")
        if event == "XP_TEAM":
            mark("队伍经验入账")
        if event == "DAMAGE_APPLIED":
            mark("伤害或生命改变")
        if event in ("EXPEDITION_CLOCK_VIEW", "EXPEDITION_STAGE", "SEAL_SPAWN", "SEAL_REMOVED"):
            mark("阶段时钟或封印节点")
        if event == "OVERLAP_CASE":
            mark("专项断言")
        if event == "PERF_OBJECTS":
            mark("专项每20样本对象日志")
    return groups


def join_intervals(intervals):
    out = []
    for lo, hi in sorted(intervals):
        if not out or out[-1][1] < lo:
            out.append([lo, hi])
        else:
            out[-1][1] = max(out[-1][1], hi)
    return out


def store_csv(name, rows):
    if rows:
        with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


class Stats:
    def __init__(self):
        self.n = self.slow = self.long = self.severe = self.seconds = 0

    def count(self, ms):
        self.n += 1
        self.slow += ms > 50
        self.long += ms > 100
        self.severe += ms > 200

    def add(self, other):
        for key in vars(self):
            setattr(self, key, getattr(self, key) + getattr(other, key))

    def report(self):
        return dict(实测席秒=round(self.seconds, 3), 帧数=self.n, 超50ms=self.slow, 超100ms=self.long,
                    超200ms=self.severe, 每百帧超50=round(100*self.slow/self.n, 3) if self.n else "",
                    每席分钟超50=round(60*self.slow/self.seconds, 3) if self.seconds else "")


def main():
    totals = collections.defaultdict(Stats)
    seconds = collections.defaultdict(Stats)
    tick_bins = collections.defaultdict(Stats)
    points = collections.defaultdict(Stats)
    populations = collections.defaultdict(Stats)
    counts_per_stage = collections.defaultdict(Stats)
    density_matched = collections.defaultdict(Stats)
    density_trace = []
    strata_counts = collections.defaultdict(lambda: [0,0,0,0])
    witness_bins = collections.defaultdict(Stats)
    witness_rooms = collections.defaultdict(set)
    rooms_per_group = collections.defaultdict(list)
    segments, per_run, slow_rows = [], [], []
    pause_s, total_seconds = 0, 0
    selected = sorted(p for p in ROOT.iterdir() if re.fullmatch("[a-f0-9]{32}",p.name) and p.name[:8] in ROOMS)
    assert len(selected)==len(ROOMS) and {p.name[:8] for p in selected}==ROOMS
    for run in selected:
        perf = run / "performance"
        meta = json.loads((perf / "overlap-performance.json").read_text(encoding="utf-8"))
        clients = meta["seats"]
        hz = meta["qpc_frequency_hz"]
        streams = {}
        with (ROOT / (run.name+"-慢帧.csv")).open(encoding="utf-8-sig",newline="") as f:
            profiles = {(r["seat"],round(float(r["to_qpc_s"]),6)):r for r in csv.DictReader(f) if r["phase"]=="horde"}
        for seat, client in clients.items():
            stage = client["stages"]["horde"]
            streams[(str(client["pid"]), stage["selected_chain"])] = []
        with (perf / "present.csv").open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                selected = streams.get((r["ProcessId"], r["SwapChainAddress"]))
                if selected is not None:
                    selected.append((int(r["QpcTime"])/hz, float(r["MsBetweenPresents"])))
        peers = {}
        for seat, client in clients.items():
            chain = client["stages"]["horde"]["selected_chain"]
            stream = streams[str(client["pid"]), chain]
            stream.sort()
            peers[seat] = [t for t, _ in stream]
        runstats = collections.defaultdict(Stats)
        for seat, client in clients.items():
            stage = client["stages"]["horde"]
            start_tick, end_tick = stage["start_tick"], stage["end_tick"]
            windows = [(w["from_qpc_s"], w["to_qpc_s"]) for w in stage["active_combat"]["windows"]]
            active_seconds = sum(z-a for a,z in windows)
            total_seconds += active_seconds
            pause_s += stage["active_combat"]["paused_seconds"]
            ticks, stops, events = {}, {}, []
            with (run / client["log"]).open(encoding="utf-8", errors="replace") as f:
                for line in f:
                    if "event=FRAME_PROFILE phase=horde" in line:
                        m = PROFILE.search(line)
                        if m and "boss," not in line:
                            # step() increments the battle tick after the callback entry marker.
                            # Modal callbacks that do not advance simulation have no 'move' span.
                            if ",move," in line:
                                ticks[int(m[1])+1] = int(m[2])/1e9
                                stops[int(m[1])+1] = int(m[3])/1e9
                        continue
                    if "event=FRAME_PROFILE" in line:
                        continue
                    m = LOG.search(line)
                    if m and start_tick <= int(m[1]) <= end_tick:
                        events.append((int(m[1]), m[2], dict(re.findall(r"(\w+)=([^ ]+)", m[3]))))
            order = sorted((q,t) for t,q in ticks.items())
            if not order:
                raise ValueError(f"No native game callbacks in {run.name} P{seat}")
            qpcs = [q for q,_ in order]
            # Midpoints assign each instant to its closest native callback. Do not bridge selection gaps.
            def at_tick(q):
                i = bisect.bisect_left(qpcs, q)
                if i == len(qpcs) or i and q-qpcs[i-1] < qpcs[i]-q:
                    i -= 1
                return order[i][1]
            for i, (q,tick) in enumerate(order):
                lo = (order[i-1][0]+q)/2 if i else windows[0][0]
                hi = (order[i+1][0]+q)/2 if i+1<len(order) else windows[-1][1]
                duration = sum(max(0, min(hi,z)-max(lo,a)) for a,z in windows)
                seconds[(tick-start_tick-1)//20].seconds += duration
                tick_bins[(tick-start_tick-1)//5].seconds += duration
                points[tick].seconds += duration
            groups = event_groups(events)
            wave = next(t for t,e,_ in events if e=="OVERLAP_CONFIG")
            resume = next(t for t,e,v in events if e=="OVERLAP_CASE" and v["name"]=="shared_target_burning_slowed")
            for left,right in ((start_tick,wave),(wave,resume),(resume,end_tick)):
                groups["夹具四席走位选路"].update(range(left,right,8))
                groups["走位后四拍对照"].update(range(left+4,right,8))
            # The scenario coroutine runs independently of the profiled game callback. Its
            # QPC entry/exit was not logged. Use the same-tick game return as a proxy.
            fixture = {"7319拍见证单位与四人同点三术","专项断言","夹具四席走位选路","走位后四拍对照"}
            counter = {t:int(v["counter_ns"])/1e9 for t,e,v in events if e=="PERF_OBJECTS"}
            begin = next(int(v["counter_ns"])/1e9 for _,e,v in events if e=="OVERLAP_BEGIN")
            ordinary, by_tick = set(), collections.defaultdict(list)
            for t,e,v in events:
                by_tick[t].append((e,v))
            living, exact = {}, {}
            for t in range(start_tick, end_tick+1):
                births = deaths = 0
                first = cap = ""
                for e,v in by_tick[t]:
                    if e=="ENEMY_SPAWN":
                        ordinary.add(v["target"])
                        births += 1
                    elif e=="UNIT_DIED" and v["team"]=="enemy":
                        deaths += v["target"] in ordinary
                        ordinary.discard(v["target"])
                    elif e=="EXPEDITION_SPAWN":
                        first, cap = v["alive_before"], v["cap"]
                living[t] = min(4,len(ordinary)//10)
                exact[t] = len(ordinary)
                if seat=="1":
                    density_trace.append(dict(运行=run.name, 战斗拍=t, 开场偏移秒=round((t-start_tick-1)/20,2),
                                              导演尝试前在场数=first, 该次上限=cap,
                                              成功创建=births, 普通单位死亡=deaths, 拍末已出生存活数=len(ordinary)))
            def stage_label(t):
                sec=(t-start_tick-1)//20
                if sec<2: return "0–2秒"
                if sec<7: return "2–7秒"
                return "第7秒起"
            tick_duration = {}
            for i,(q,t) in enumerate(order):
                lo = (order[i-1][0]+q)/2 if i else windows[0][0]
                hi = (order[i+1][0]+q)/2 if i+1<len(order) else windows[-1][1]
                tick_duration[t] = sum(max(0,min(hi,z)-max(lo,a)) for a,z in windows)
                populations[living[t]].seconds += tick_duration[t]
                counts_per_stage[stage_label(t), living[t]].seconds += tick_duration[t]
            wave_zero = stops[wave]
            for i in range(-4,8):
                lo,hi = wave_zero+i*.25,wave_zero+(i+1)*.25
                witness_bins[i].seconds += sum(max(0,min(hi,z)-max(lo,a)) for a,z in windows)
            # Independent windows around the originating simulation event. Co-occurrences may overlap.
            masks = {}
            for name in KEYS:
                anchors = counter if name=="专项每20样本对象日志" else stops if name in fixture else ticks
                stamp = [anchors[t] for t in groups[name] if t in anchors]
                if name=="夹具四席走位选路":
                    stamp.append(begin)
                raw = [(q-.025,q+.075) for q in stamp]
                intervals = join_intervals((max(a,l),min(z,h)) for l,h in raw for a,z in windows
                                           if min(z,h)>max(a,l))
                masks[name] = [y for pair in intervals for y in pair]
                exposed_seconds = sum(z-a for a,z in intervals)
                runstats[name,True].seconds += exposed_seconds
                runstats[name,False].seconds += active_seconds-exposed_seconds
            entries = [(z-ms/1000,z,ms) for z,ms in streams[str(client["pid"]), stage["selected_chain"]]
                       if ms > 0 and any(z-ms/1000 >= a and z <= h for a,h in windows)]
            measured = Stats()
            measured.seconds = active_seconds
            for a,z,ms in entries:
                tick = at_tick(a)
                measured.count(ms)
                seconds[(tick-start_tick-1)//20].count(ms)
                tick_bins[(tick-start_tick-1)//5].count(ms)
                points[tick].count(ms)
                populations[living[tick]].count(ms)
                band=stage_label(tick)
                counts_per_stage[band,living[tick]].count(ms)
                density_matched[run.name,exact[tick],band,"全部"].count(ms)
                for label in ("普通单位成功创建","敌人攻击预警","伤害或生命改变","夹具四席走位选路"):
                    in_window=bool(bisect.bisect_right(masks[label],a)%2)
                    density_matched[run.name,exact[tick],band,label+("窗内" if in_window else "窗外")].count(ms)
                wave_bin = int((a-wave_zero)//.25)
                if -4 <= wave_bin < 8:
                    witness_bins[wave_bin].count(ms)
                    if ms>100:
                        witness_rooms[wave_bin].add(run.name)
                exposed = []
                for name, bounds in masks.items():
                    inside = bool(bisect.bisect_right(bounds,a)%2)
                    runstats[name,inside].count(ms)
                    stratum = strata_counts[name,run.name,(tick-start_tick-1)//20]
                    offset = 0 if inside else 2
                    stratum[offset] += 1
                    stratum[offset+1] += ms>50
                    if inside: exposed.append(name)
                if ms > 50:
                    other_frames = {s: bisect.bisect_left(vals,z-1e-6)-bisect.bisect_right(vals,a+1e-6)
                                    for s,vals in peers.items() if s != seat}
                    profiled = profiles[seat,round(z,6)]
                    share = (float(profiled["game_ms"])+float(profiled["counter_ms"]))/ms
                    slow_rows.append(dict(运行=run.name, 席位=seat, 最近战斗拍=tick, 起点QPC秒=round(a,7),
                                          终点QPC秒=round(z,7), 提交间隔毫秒=round(ms,3),
                                          游戏与计数回调覆盖比例=round(share,5), 最长已测子段=profiled["longest_stage"],
                                          有提交的其他席数=sum(v>0 for v in other_frames.values()),
                                          其他席提交数=" ".join(f"P{s}={v}" for s,v in other_frames.items()),
                                          起点落入的事件窗=" / ".join(sorted(exposed))))
            expected = stage["active_combat"]
            assert (len(entries), measured.slow) == (expected["count"],expected["over_50ms_frames"]), (run,seat)
            segments.append(dict(运行=run.name, 席位=seat, 起拍=start_tick, 止拍=end_tick,
                                 战斗回调数=len(ticks), 选卡暂停秒=expected["paused_seconds"], **measured.report()))
        for name in sorted(KEYS):
            yes, no = runstats[name,True], runstats[name,False]
            if yes.n and no.n and no.slow:
                rooms_per_group[name].append((yes.slow/yes.n)/(no.slow/no.n))
            for k in (True,False):
                stats = runstats[name,k]
                totals[name,k].add(stats)
                per_run.append(dict(运行=run.name, 事件=name, 窗内=int(k), **stats.report()))
        time.sleep(.12)
    summary = []
    for name in sorted(KEYS):
        yes, no = totals[name,True],totals[name,False]
        ratios = rooms_per_group[name]
        for k, stats in (("事件窗内",yes),("同组窗外",no)):
            summary.append(dict(事件=name, 位置=k, **stats.report(),
                                按房帧率比中位=round(statistics.median(ratios),3) if ratios and k=="事件窗内" else "",
                                窗内帧率更高房数=sum(v>1 for v in ratios) if k=="事件窗内" else "",
                                可比较房数=len(ratios) if k=="事件窗内" else ""))
    store_csv("事件分母.csv",summary)
    stratified = []
    for name in sorted(KEYS):
        num = den = n_exposed = strata = 0
        for (key,room,sec),(n1,f1,n0,f0) in strata_counts.items():
            if key != name or not n1 or not n0:
                continue
            num += f1*n0/(n1+n0)
            den += f0*n1/(n1+n0)
            n_exposed += n1
            strata += 1
        stratified.append(dict(事件=name, 同房同战斗秒可比层数=strata, 纳入窗内帧=n_exposed,
                               所有窗内帧=totals[name,True].n,
                               分层超50帧率比=round(num/den,3) if den else ""))
    store_csv("同房同战斗秒分层.csv",stratified)
    store_csv("按已出生存活普通怪数.csv",[dict(普通怪数量=f"{i*10}+" if i==4 else f"{i*10}–{i*10+9}", **v.report())
                                     for i,v in sorted(populations.items())])
    store_csv("原生日志逐拍出生死亡和上限.csv",density_trace)
    store_csv("相同密度分时段.csv",[dict(时段=period,普通怪数量=f"{i*10}+" if i==4 else f"{i*10}–{i*10+9}",
                                   **v.report()) for (period,i),v in sorted(counts_per_stage.items())])
    matched = []
    for name in sorted({k[3] for k in density_matched}):
        yes, no = Stats(), Stats()
        num = den = pairs = 0
        rooms = set()
        counts = set()
        for (room,count,period,event),high in list(density_matched.items()):
            if period!="2–7秒" or event!=name:
                continue
            low = density_matched.get((room,count,"第7秒起",event))
            if not low or not low.n:
                continue
            rooms.add(room)
            counts.add(count)
            pairs += 1
            yes.add(high); no.add(low)
            num += high.slow*low.n/(high.n+low.n)
            den += low.slow*high.n/(high.n+low.n)
        matched.append(dict(共同事件条件=name, 匹配房数=len(rooms),房数乘存活数可比层=pairs,
                            共同实际在场数量=" ".join(map(str,sorted(counts))),
                            早段总帧=yes.n,早段超50=yes.slow,晚段总帧=no.n,晚段超50=no.slow,
                            分层早段与晚段超50率比=round(num/den,3) if den else ""))
    store_csv("同房同实际存活数并匹配事件.csv",matched)
    store_csv("7319前后每250毫秒.csv",[dict(起始偏移毫秒=i*250, 终止偏移毫秒=(i+1)*250,
                                      至少一席超100ms房数=len(witness_rooms[i]), **v.report())
                                    for i,v in sorted(witness_bins.items())])
    store_csv("逐房事件分母.csv",per_run)
    store_csv("各房原生阶段.csv",segments)
    store_csv("按战斗秒.csv",[dict(从后段怪潮开场起秒=i, **v.report()) for i,v in sorted(seconds.items())])
    store_csv("五拍窗口.csv",[dict(起拍=7200+i*5, 止拍=7204+i*5, **v.report()) for i,v in sorted(tick_bins.items())])
    store_csv("按原始战斗拍.csv",[dict(战斗拍=i, **v.report()) for i,v in sorted(points.items())])
    store_csv("慢帧时标与他席提交.csv",slow_rows)
    print(len(segments),"seat windows",round(total_seconds,3),"seat seconds",len(slow_rows),"over 50ms",
          "choice pause seat seconds",round(pause_s,3))


if __name__ == "__main__":
    main()
