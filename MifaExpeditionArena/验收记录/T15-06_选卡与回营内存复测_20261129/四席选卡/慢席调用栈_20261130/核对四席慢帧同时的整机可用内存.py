"""Identify which real slow-seat samples overlap this room’s aggregate physical-memory readings."""
import csv
import json
from pathlib import Path
import re

folder=Path(__file__).resolve().parent
summary=json.loads((folder/"同条件文字修前后摘要.json").read_text(encoding="utf-8-sig"))
room=folder/summary["after_run"]
with (folder/"修后四席中后段整机可用内存.csv").open(encoding="utf-8-sig") as src:
    rows=[{k:float(v) if k=="qpc_s" else int(v) for k,v in r.items()} for r in csv.DictReader(src)]
shots=[json.loads(line) for line in (room/"performance/choice-stacks/captures.jsonl").read_text(encoding="utf-8-sig").splitlines()]
result=None
with next(room.glob("lua_player01_*.log")).open(encoding="utf-8-sig",errors="replace") as log:
    for line in log:
        if " event=NATURAL_RESULT " in line:
            data=dict(re.findall(r"(\w+)=([^\s]+)",line));assert data["run"]==room.name
            result=int(data["counter_ns"])/1e9;break
assert result
battle=[r for r in rows if r["qpc_s"]<=result]
assert battle and len({r["physical_B"] for r in rows})==1
cased=[]
for shot in shots:
    qpc=shot["sample"]["before_qpc"]
    prev=[r for r in battle if qpc-.65<=r["qpc_s"]<=qpc]
    following=[r for r in battle if qpc<r["qpc_s"]<=qpc+.65]
    cased.append(dict(seat=shot["seat"],tick=shot["tick"],before=prev[-1] if prev else None,
                      after=following[0] if following else None,first_snapshot_qpc=qpc))
out=dict(run=room.name,physical_B=rows[0]["physical_B"],first_observation_qpc=battle[0]["qpc_s"],
         last_battle_observation_qpc=battle[-1]["qpc_s"],result_qpc=result,rows_in_battle=len(battle),
         lowest_available_B=min(r["available_B"] for r in battle),highest_available_B=max(r["available_B"] for r in battle),
         on_frame_readings=cased,scope="Aggregate memory headroom, with no per-fault source or hard-fault timing.")
(folder/"四席慢帧时的整机可用内存.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
print("battle samples",len(battle),"matched",[(v["seat"],v["tick"]) for v in cased if v["before"] and v["after"]])
