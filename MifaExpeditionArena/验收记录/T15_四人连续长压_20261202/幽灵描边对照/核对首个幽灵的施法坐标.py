from collections import defaultdict
from pathlib import Path
import json,math,re,sys
r=Path(sys.argv[1])
data=json.loads((r/"首领与救援窗口提交.json").read_text(encoding="utf-8"))["seats"]
points=defaultdict(list)
ghost={}
for line in (r/"lua_player01_test_account1.log").open("rb"):
    if not any(x in line for x in (b"event=CAST_COMMITTED ",b"event=GHOST_ENTER ")):continue
    d=dict(re.findall(rb"\b(\w+)=([^\s]+)",line))
    if not all(k in d for k in (b"x",b"y",b"round",b"tick")):continue
    n,t=d[b"round"].decode(),int(d[b"tick"])
    xy=float(d[b"x"]),float(d[b"y"])
    if d[b"event"]==b"GHOST_ENTER":
        ghost[n,t,d[b"player"].decode()]=xy
        continue
    if d.get(b"kind")==b"spell" and d.get(b"source") in (b"1",b"2",b"3",b"4"):
        points[n,d[b"source"].decode()].append((t,*xy))
events=[]
for n,g in data["1"].items():
    for a in g["round_ghost_windows"]:
        if a["active_ghost_seats_before"]:continue
        p=ghost[n,a["tick"],a["player"]]
        seats={}
        for s in "1234":
            cast=min(points[n,s],key=lambda x:abs(x[0]-a["tick"]))
            event=next(w for w in data[s][n]["round_ghost_windows"] if w["tick"]==a["tick"] and w["player"]==a["player"])
            seats[s]=dict(cast_x=cast[1],cast_y=cast[2],cast_tick=cast[0],cast_minus_ghost_ticks=cast[0]-a["tick"],
                          distance=math.dist(p,cast[1:]),presenter_after_half_second_B=event["after_half_second_B"])
        events.append(dict(cycle=int(n),tick=a["tick"],ghost_player=a["player"],ghost_x=p[0],ghost_y=p[1],seats=seats))
(r/"首个幽灵与英雄施法坐标.json").write_text(json.dumps(dict(room=r.name,events=events,
    method="Nearest CAST_COMMITTED spell source coordinates; this is not a camera projection or a direct visibility measurement."),
    ensure_ascii=False,indent=2),encoding="utf-8")
