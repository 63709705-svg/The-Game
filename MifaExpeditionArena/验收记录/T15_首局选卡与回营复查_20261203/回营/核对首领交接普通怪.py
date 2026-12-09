"""Count created, revived, fallback and removed ordinary units at the natural boss handoff."""
import argparse
from collections import Counter,defaultdict
from hashlib import sha256
import json,re
from pathlib import Path
HERE=Path(__file__).resolve().parent
def read(log,room):
    rows=defaultdict(lambda:{"model_path":Counter(),"spawned":Counter(),"removed_at_boss":Counter(),"models":Counter(),"boss_spawns":[],"managed_clear":[]})
    keys=(b" event=ENEMY_CREATED ",b" event=ACTOR_REMOVED ",b" event=ENEMY_LIFETIME_CLEAR ",b" event=BOSS_SPAWN ")
    for line in log.open("rb"):
        if not any(k in line for k in keys):continue
        d={k.decode():v.decode() for k,v in re.findall(rb"\b(\w+)=([^\s]+)",line)}
        assert d["run"]==room
        n=int(d["round"]); out=rows[n]; e=d["event"]
        if e=="ENEMY_CREATED":
            out["model_path"][d["model_path"]]+=1
            assert d["kind"] in ("EN_001","EN_005")
            if d["managed"]=="1":
                group="managed_reused" if d["reused"]=="1" else "managed_new"
            else:group="outside_pool_new"
            out["spawned"][group]+=1;out["models"][d["model"]]+=1
        elif e=="BOSS_SPAWN":out["boss_spawns"].append({k:d[k] for k in ("unit","model","hp","max_hp","tick")})
        elif e=="ENEMY_LIFETIME_CLEAR" and d["reason"]=="boss_entry":
            out["managed_clear"].append({k:int(d[k]) for k in ("created","reused","retired","inactive_removed","remaining","peak","limit")})
        elif e=="ACTOR_REMOVED" and d["team"]=="enemy" and d["reason"]=="boss_entry":
            out["removed_at_boss"][d["retained"]]+=1
    return {n:r for n,r in rows.items() if r["boss_spawns"]}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("room",type=Path);a=p.parse_args()
    logs=sorted(a.room.glob("lua_player*.log"));assert len(logs)==4
    rows=read(logs[0],a.room.name)
    assert all(read(f,a.room.name)==rows for f in logs[1:])
    for g in rows.values():
        one,=g["managed_clear"];assert one["created"]==g["spawned"]["managed_new"] and one["reused"]==g["spawned"]["managed_reused"] and one["remaining"]==0
        assert len(g["boss_spawns"])==1
    r={"room":a.room.name,"log_sha256":[sha256(f.read_bytes()).hexdigest() for f in logs],"rounds":rows}
    (HERE/("首领交接普通怪_"+a.room.name+".json")).write_text(json.dumps(r,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    for n,g in rows.items():print(n,g["model_path"],g["spawned"],g["managed_clear"],g["removed_at_boss"])
if __name__=="__main__":main()