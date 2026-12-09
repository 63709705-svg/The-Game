"""Place the original second-long frame and actual stack captures against all four native card clicks."""
from pathlib import Path
from collections import defaultdict
import csv
import json
import re

here = Path(__file__).resolve().parent
def traced_actions(room):
    values = defaultdict(list)
    for path in sorted(room.glob("lua_player*_*.log")):
        file_seat = int(re.fullmatch(r"lua_player(\d+)_.*\.log", path.name)[1])
        for line in path.open(encoding="utf-8-sig",errors="replace"):
            if " event=NATURAL_CARD_TRACE " not in line:
                continue
            fields = dict(re.findall(r"(\w+)=([^\s]+)",line))
            assert fields["run"] == room.name and int(fields["client"]) == file_seat
            values[file_seat,int(fields["tick"])].append((fields["action"],int(fields["counter_ns"])/1e9,fields["mode"]))
    return values

def compare(room,frames):
    records = []
    actions = traced_actions(room)
    for seat,tick,start,end,sampled in frames:
        if not start < end:
            raise ValueError("Frame clocks out of order")
        def offset(qpc):
            return round((qpc-start)*1000,3)
        def first(own,kind):
            return next((t for act,t,mode in actions[own,tick] if act==kind),None)
        layout = [(t,m) for a,t,m in actions[seat,tick] if a=="mode_begin"]
        layouts = [t for a,t,m in actions[seat,tick] if a=="layout_end"]
        open_mode = [(t,m) for t,m in layout if t<=start]
        if not open_mode:
            raise ValueError("No card layout before frame")
        regular = open_mode[-1][0]
        applied = next(t for t in layouts if t>=regular)
        clicks = {str(s):offset(first(s,"request_begin")) for s in range(1,5)}
        sync = first(seat,"CHOICE_INPUT_SYNC")
        waiting = next((t for t,m in layout if m.endswith("/waiting")),None)
        records.append(dict(run=room.name,seat=seat,tick=tick,duration_ms=offset(end),local_mode_at_frame_start=open_mode[-1][1],
            layout_end_ms=offset(applied),own_request_ms=clicks[str(seat)],all_seat_first_request_ms=clicks,
            first_local_sync_ms=offset(sync) if sync else None,first_waiting_view_ms=offset(waiting) if waiting else None,
            second_snapshot_end_ms=offset(sampled) if sampled is not None else None))
    return records

room = here/"ccbc85d6f0f34e299fd6b958d647583d"
capture = json.loads((room/"本次快照与四席原生提交对时.json").read_text(encoding="utf8"))
frames = []
for window in capture:
    first,second = window["observed"][1:3]
    assert first["wholly_inside"] and second["wholly_inside"] and first["frame_start"]==second["frame_start"]
    frames.append((int(window["seat"]),window["tick"],first["frame_start"],first["frame_end"],second["end"]))
post = compare(room, frames)
old = here.parent/"ab9b788685574cfdb6076bf16f11a189"
with (old/"DXGI/slow_choice_presents.csv").open(encoding="utf-8-sig",newline="") as stream:
    old_frame, = [r for r in csv.DictReader(stream) if int(r["seat"])==2 and int(r["tick"])==5334 and float(r["ms"])>1850]
before = compare(old,[(2,5334,float(old_frame["from_qpc"]),float(old_frame["to_qpc"]),None)])
for record in before+post:
    print(record["run"][:4],record["seat"],record["tick"],record["duration_ms"], record["layout_end_ms"],
          record["all_seat_first_request_ms"],record["first_local_sync_ms"],record["second_snapshot_end_ms"])
out=dict(clock="ms relative to the first DXGI Present of each measured long frame; negative is earlier",old=before,current=post)
(here/"旧秒峰和五个实采慢帧的开牌及点选时序.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
