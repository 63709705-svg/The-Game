"""Prove a tighter upper bound on spawn pre-check path queries from recorded single-seat distances."""
import math
from pathlib import Path
import re

FORMATION=[(0,0),(180,0),(0,180),(-180,0),(0,-180),(180,180),(-180,180),(-180,-180),(180,-180)]

def upper(log, layout_file):
    text=layout_file.read_text(encoding="utf-8-sig").split("enemy_spawn_points = {",1)[1].split("},\n}",1)[0]
    sites={k:(int(x),int(y)) for k,x,y in re.findall(r"id='([^']+)',\s*x=(-?\d+),\s*y=(-?\d+)",text)}
    assert len(sites)==26
    rows,previous,prior_stage={},None,None
    total=successes=0
    directions=72
    for raw in log.open("rb"):
        if b"[MIFA]" not in raw: continue
        d={k.decode():v.decode() for k,v in re.findall(rb"(\w+)=([^\s]+)",raw)}
        if int(d["round"])>1 or int(d["round"])==1 and int(d["tick"])>9600: break
        if d["round"]!="1": continue
        if d["event"] in ("ENEMY_SPAWN","ENEMY_SPAWN_SKIP"):
            rows[int(d["attempt"])]=d
        if d["event"]!="EXPEDITION_SPAWN": continue
        rec=rows.pop(int(d["attempt"]))
        stage,slot,pack=map(int,(d["stage"],d["slot"],d["pack"]))
        if stage!=prior_stage: previous=None
        prior_stage=stage
        if rec["reason"] in ("cap","no_hero"): continue
        if rec["reason"]!="ok":
            total+=len(sites)*len(FORMATION)
            continue
        successes+=1
        site=rec["point"]
        sx,sy=sites[site]
        x,y=int(rec["x"]),int(rec["y"])
        r=float(rec["nearest"])
        # Single living hero distance logged to 0.01cm. All compatible hero positions
        # lie within E cm of some sample on the circle around the accepted spawn.
        E=2*r*math.sin(math.pi/(2*directions))+.006
        bounded=0
        if previous!=site:
            for k in range(directions):
                a=2*math.pi*k/directions
                hx,hy=x+r*math.cos(a),y+r*math.sin(a)
                # Candidate center band is floor(distance/350). The actual
                # target's band can be at most floor((dist(sampled hero,site)+E)/350).
                furthest=(math.floor((math.hypot(hx-sx,hy-sy)+E)/350)+1)*350+E
                eligible=[name for name,(px,py) in sites.items() if name!=site and
                          (name==previous or math.hypot(hx-px,hy-py)<=furthest)]
                bounded=max(bounded,len(eligible))
        # Successful center was tested on offsets rotated by slot; the accepted offset is logged as x,y.
        finish=1+(FORMATION.index((x-sx,y-sy))-(slot-1))%len(FORMATION)
        total+=bounded*len(FORMATION)+finish
        previous=site if slot%pack else None
    assert not rows and successes
    return successes,total

if __name__=="__main__":
    import sys
    print(upper(Path(sys.argv[1]),Path("MifaExpeditionArena/maps/EntryMap/script/mifa_map_layout.lua")))
