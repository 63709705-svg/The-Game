"""Verify T11-02 in four independent Y3 clients against the actual packaged road material."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import pickle
import re
import struct
import sys

from build_road_surface import build, PLAYABLE_TILES, PROJECT, SAMPLES_PER_TILE
from mifa_ground_native import decode_layers
from y3_scene_pack import decompress, sections

sys.path.insert(0,str(PROJECT))
from verify_choices import events, one, require


def close(a,b,tol=.035):
    require(abs(float(a)-float(b))<=tol,f"Expected {b}, got {a}")


def native_surface():
    require((PROJECT/"maps/EntryMap/script/mifa_road_surface.lua").read_text(encoding="utf8")==build(PROJECT),
            "Terrain has changed since the road mask was built")
    gmp,=(PROJECT/"maps/EntryMap").glob("*.gmp")
    parts=sections(gmp.read_bytes())
    terrain=decompress(parts[0xc][0])
    _,_,weights,indices=decode_layers(terrain)
    palette=pickle.loads(decompress(parts[0x5d][0]))
    width,height=struct.unpack_from("<II",terrain)
    # The full ground is centred at world (0,0). Look up the native texel in
    # world coordinates independently of the generated 256x256 road mask.
    stride=width*SAMPLES_PER_TILE
    offset_x=(width-PLAYABLE_TILES)*SAMPLES_PER_TILE//2
    offset_y=(height-PLAYABLE_TILES)*SAMPLES_PER_TILE//2

    def material(x,y):
        i,j=(math.floor((float(v)+6400)/50+.5) for v in (x,y))
        if not (0<=i<256 and 0<=j<256):return None
        p=(j+offset_y)*stride+i+offset_x
        slots=[(weights[p]>>(8*k))&255 for k in range(4)]
        return palette[(indices[p]>>(8*slots.index(max(slots))))&255]
    return material,hashlib.sha256(terrain).hexdigest()


def load(path):
    text=path.read_text(encoding="utf-8-sig",errors="replace")
    require("stack traceback:" not in text and "[error]" not in text.lower(),f"Engine script failure: {path.name}")
    rows=[dict(re.findall(r"(\w+)=([^\s]+)",line.split("[MIFA] ",1)[1]))
          for line in text.splitlines() if "[MIFA] " in line]
    require(rows and len({r["client"] for r in rows})==len({r["run"] for r in rows})==1,"Mixed client or run")
    require(not events(rows,"PACE_ERROR") and not events(rows,"PACE_PROBE_ERROR"),"Scenario error")
    end=one(rows,"PACE_END",failures=0,owners=4)
    return rows[:rows.index(end)+1]


def replay(rows,material,terrain):
    begin=one(rows,"ROAD_BEGIN",terrain=terrain,material=157,linger=20)
    close(begin["rate"],.25)
    one(rows,"ROAD_END",players=4)
    road_rows=events(rows,"ROAD_SPEED")+events(rows,"ROAD_PROBE")
    for r in road_rows:
        inside=material(r["x"],r["y"])==157
        # The native probe prints to 0.01 cm. A coordinate rounded exactly onto a
        # half-cell seam may come from either neighbour.
        if inside!=bool(int(r["painted"])):
            require(any((material(float(r["x"])+dx,float(r["y"])+dy)==157)==bool(int(r["painted"]))
                        for dx in [-.005,.005] for dy in [-.005,.005]),"Surface disagrees with the GMP")
        road=float(r["road"])
        close(float(r["base"])+float(r["state"])+road,r["actual"])
        close(road,float(r["base"])*(.25 if r["phase"]!="off" else 0))
        if r["phase"]=="road":require(r["painted"]=="1" and r["expires"]=="0","Bad road state")
        if r["phase"]=="linger":require(r["painted"]=="0" and int(r["tick"])<int(r["expires"]),"Bad linger state")
    state={}
    for r in events(rows,"ROAD_SPEED"):
        key=r["round"],r["unit"]
        prev=state.get(key)
        reason=r["reason"]
        if reason=="enter":require(not prev or prev["phase"]=="off","Duplicate road modifier")
        elif reason=="exit":
            require(prev and prev["phase"]=="road" and r["phase"]=="linger","Exit without road")
            require(int(r["expires"])==int(r["tick"])+20,"Wrong linger duration")
        elif reason in {"expired","reenter"}:
            require(prev and prev["phase"]=="linger","Missing departure")
            if reason=="expired":require(prev["expires"]==r["tick"] and r["phase"]=="off","Early/late expiry")
            else:require(int(r["tick"])<=int(prev["expires"]) and r["phase"]=="road","Late re-entry")
        state[key]=r
    probes={r["stage"]:r for r in events(rows,"ROAD_PROBE")}
    phases={"pace_off":"off","pace_on":"road","junction":"road","lower_outside":"off","upper_outside":"off",
            "lower_inside":"road","upper_inside":"road","slow_over_road":"road","upper_exit":"linger",
            "upper_reenter":"road","lower_exit":"linger","pause_linger":"linger","expired_with_slow":"off",
            "status_expired":"off","before_death":"road","ghost":"off","revive_off":"off","revive_on":"road"}
    require(len(probes)==len(events(rows,"ROAD_PROBE")) and set(probes)==set(phases),"Missing or repeated probe")
    require(all(probes[stage]["phase"]==phase for stage,phase in phases.items()),"Wrong phase at a probe")
    require(int(probes["junction"]["branches"])>=2,"Junction does not cover multiple roads")
    for side,direction,seat in [("lower",1,1),("upper",-1,2)]:
        a,b,c=(probes[side+"_"+s] for s in ("outside","inside","exit"))
        require(all(r["player"]==str(seat) for r in (a,b,c)) and
                (float(b["y"])-float(a["y"]))*direction>50 and (float(c["y"])-float(b["y"]))*direction<0,
                "Hero did not cross both ways")
    timed=one(rows,"ROAD_DISTANCE")
    distances=[]
    for mode in ("off","on"):
        p=[float(timed[f"{mode}_{k}"]) for k in ("x1","y1","x2","y2")]
        d=math.dist(p[:2],p[2:])
        close(timed[mode],d,.03)
        require((material(*p[:2])==157)==(mode=="on") and (material(*p[2:])==157)==(mode=="on"),
                "Distance sample changes terrain")
        distances.append(d)
    require(int(timed["tick"])-int(timed["start"])==int(timed["ticks"])==14 and distances[0]>70 and
            1.12<distances[1]/distances[0]<1.39,"Native path displacement lacks road speed")
    for stage in ("slow_over_road","lower_exit","pause_linger","expired_with_slow"):
        close(probes[stage]["state"],-60)
    close(probes["status_expired"]["state"],0)
    applied=one(rows,"ROAD_STATUS",action="apply",player=1,delta=-60)
    expired=one(rows,"ROAD_STATUS",action="expire",player=1,delta=60)
    require(applied["due"]==expired["due"]==expired["tick"] and int(expired["tick"])-int(applied["tick"])==110
            and int(probes["expired_with_slow"]["tick"])<int(expired["tick"])<=int(probes["status_expired"]["tick"]),
            "Status must independently expire after road linger")
    require(probes["lower_exit"]["expires"]==probes["pause_linger"]["expires"],"Linger timer changed during choice")
    clock=one(rows,"ROAD_CLOCK")
    require(clock["start"]==clock["finish"]==probes["pause_linger"]["tick"] and
            int(clock["control_finish"])-int(clock["control_start"])>=10,"Battle/control timers did not diverge")
    require(events(rows,"CHOICE_WORLD",paused=1,tick=clock["start"]) and events(rows,"CHOICE_WORLD",paused=0,tick=clock["finish"]),
            "Missing actual freeze/unfreeze")
    for seat in range(1,5):one(rows,"CHOICE_APPLIED",player=seat,tick=clock["finish"])
    enemy=one(rows,"ROAD_ENEMY")
    require(material(enemy["x"],enemy["y"])==157 and float(enemy["base"])>0,"No native crawler on the surface")
    close(enemy["base"],enemy["actual"])
    ghost=one(rows,"ROAD_GHOST",player=3)
    close(ghost["actual"],ghost["base"])
    require(ghost["body"]==probes["before_death"]["unit"]==probes["revive_on"]["unit"]!=ghost["avatar"],
            "Ghost not a distinct actor")
    dead=one(rows,"UNIT_DIED",team="hero",target=3)
    one(rows,"ROAD_SPEED",player=3,reason="death",tick=dead["tick"])
    one(rows,"GHOST_ENTER",player=3,tick=dead["tick"],avatar=ghost["avatar"])
    one(rows,"HERO_REVIVED",player=3,life=probes["revive_off"]["life"])
    require(int(probes["revive_on"]["life"])==int(probes["ghost"]["life"])+1,"Wrong life after revive")
    left=one(rows,"HERO_LEFT",player=4,reason="native_disconnect")
    removed=one(rows,"ROAD_SPEED",player=4,reason="left",tick=left["tick"],phase="off",painted=1)
    close(removed["actual"],removed["base"])
    require(not [r for r in events(rows,"ROAD_SPEED",player=4) if int(r["tick"])>int(left["tick"])],
            "Road modifier reapplied to departed seat")
    return {"terrain_sha256":terrain,"painted_material":157,"surface_cells_verified":65536,"shoulder_crossings":{
        side:[{"stage":stage,"tick":int(probes[side+"_"+stage]["tick"]),"x":float(probes[side+"_"+stage]["x"]),
               "y":float(probes[side+"_"+stage]["y"])} for stage in ("outside","inside","exit")] for side in ("lower","upper")},
        "native_displacement":{"battle_ticks":14,"off_cm":round(distances[0],2),"on_cm":round(distances[1],2),
                               "ratio":round(distances[1]/distances[0],4)},
        "junction_branches":int(probes["junction"]["branches"]),"linger_ticks":20,
        "control_ticks_while_frozen":int(clock["control_finish"])-int(clock["control_start"]),
        "native_speed_cm_s":{s:float(probes[s]["actual"]) for s in ("pace_off","pace_on","slow_over_road",
                              "expired_with_slow","status_expired","ghost","revive_off","revive_on")},
        "crawler_speed_cm_s":float(enemy["actual"]),"ghost_avatar_speed_cm_s":float(ghost["actual"]),
        "disconnect":{"seat":4,"tick":int(left["tick"]),"on_painted_road":True,"speed_cm_s":float(removed["actual"])}}


def verify(folder):
    surface,terrain=native_surface()
    clients=[load(path) for path in sorted(folder.glob("*.log"))]
    require(len(clients)==4 and {r[0]["client"] for r in clients}==set("1234") and
            len({r[0]["run"] for r in clients})==1,"Four distinct native logs required")
    baseline=tokens=report=session=None
    ui_count=0
    for rows in clients:
        seat=rows[0]["client"]
        ready=one(rows,"READY",round=1,roster="1,2,3,4",players=4)
        require(session in {None,ready["session"]},"Different engine sessions")
        session=ready["session"]
        peers={i:one(rows,"PEER",source=i,round=1)["token"] for i in range(1,5)}
        require(all(re.fullmatch(re.escape(session)+rf"-1-{i}-\d+",t) for i,t in peers.items())
                and len(set(peers.values()))==4 and (tokens is None or peers==tokens),"Peer token mismatch")
        tokens=peers
        normalized=[{k:v for k,v in r.items() if k!="client"} for r in rows if r["event"].startswith("ROAD_") and r["event"]!="ROAD_UI"]
        require(baseline is None or normalized==baseline,"Four clients disagree on road simulation receipts")
        baseline=normalized
        result=replay(rows,surface,terrain)
        require(report is None or report==result,"Four replay results differ")
        report=result
        owner_probes=events(rows,"ROAD_PROBE",player=seat)
        require(len(events(rows,"ROAD_UI"))==len(owner_probes),"Missing or duplicated owner HUD receipts")
        for p in owner_probes:
            ui=one(rows,"ROAD_UI",player=seat,stage=p["stage"],tick=p["tick"])
            require(ui["visible"]==str(int(p["phase"]!="off")) and (ui["text"]=="-" if p["phase"]=="off"
                else ("石道余速" if p["phase"]=="linger" else "石道加速") in ui["text"] and "+25%" in ui["text"]),
                "Owner HUD disagrees with native movement state")
            ui_count+=1
    return {"passed":True,"run":clients[0][0]["run"],"engine_session":session,"native_clients":4,
            "matching_road_events_per_client":len(baseline),"owner_hud_probes":ui_count,**report}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    text=json.dumps(verify(args.logs),ensure_ascii=False,indent=2)
    if args.out:
        args.out.parent.mkdir(exist_ok=True,parents=True)
        args.out.write_text(text+"\n",encoding="utf8")
    print(text)
