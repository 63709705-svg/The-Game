"""Check every native CHOICE_OPEN and replay the two actual observers' recorded requests."""
from collections import Counter
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
PROJECT=next(p for p in HERE.parents if (p/"header.project").is_file())
sys.path.insert(0,str(PROJECT/"playtest_assets"))


def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


OLD=load(HERE.parents[1]/"选卡诊断程序/party_soak_stacks.py","ab_observer")
NEW=load(HERE/"party_soak_stacks.py","c_observer")


def check_choice(module,line,room,seat,now,local,recent,visible=None,touch=None):
    states={s:module.Menu(room,s) for s in module.SEATS}
    states[seat].read(line)
    states[seat].latest,states[seat].visible,states[seat].touch=local,visible,touch
    for s,q in recent.items():
        states[s].read(line.replace(b"client="+seat.encode()+b" ",b"client="+s.encode()+b" ",1))
        states[s].latest=q
    decision=module.eligible(states,now,set())
    return [decision[0],decision[1]] if decision else None


def audit(room):
    perf=room/"performance"
    man=json.loads((perf/"seat_processes.json").read_text())
    native={}
    counts=Counter()
    for s,o in man["seats"].items():
        with (room/o["log"]).open("rb") as fp:
            for line in fp:
                if b" event=NATURAL_CARD_TRACE " not in line or b"action=CHOICE_OPEN " not in line:
                    continue
                f=dict(OLD.FIELD.findall(line))
                if f[b"run"].decode()!=room.name or f[b"client"].decode()!=s:
                    raise ValueError("Wrong log owner")
                key=(s,int(f[b"round"]),int(f[b"tick"]),f[b"batch"].decode())
                if key in native:
                    raise ValueError("Nonunique menu identity")
                native[key]=line
                q=int(f[b"counter_ns"])/1e9
                peer=next(p for p in "1234" if p!=s)
                listed=f.get(b"seats",b"")
                explicit=bool(re.fullmatch(rb"[1-4](?:,[1-4])*",listed))
                wanted=not explicit or s.encode() in listed.split(b",")
                old,new=(check_choice(mod,line,room.name,s,q+.17,q,{peer:q+.16}) for mod in (OLD,NEW))
                if old!=["pulse_gap",s] or new!=(old if wanted else None):
                    raise ValueError(f"First-draw trigger changed for {key}")
                counts["all_opens"]+=1
                counts["participating_first_draw_eligible" if wanted else "explicit_nonparticipant_suppressed"]+=1
                # The old no-seats format must still fire without any local cards_visible marker.
                legacy=re.sub(rb"\bseats=[^ ]+ ",b"",line)
                if any(check_choice(mod,legacy,room.name,s,q+.17,q,{peer:q+.16})!=old for mod in (OLD,NEW)):
                    raise ValueError("Legacy first draw changed")
    results=[]
    for line in (perf/"party-soak-stacks/captures.jsonl").read_text().splitlines():
        r=json.loads(line)
        key=(r["seat"],r["round"],r["tick"],r["batch"])
        source=native[key]
        args=(source,room.name,r["seat"],r["requested"],r["latest_local_marker"],r["peer_latest_qpc"],
              r.get("cards_visible_qpc"),r.get("touch_qpc"))
        old,new=(check_choice(mod,*args) for mod in (OLD,NEW))
        if old!=[r["trigger"],r["seat"]]:
            raise ValueError(f"Actual A/B request failed to replay {key}")
        results.append(dict(round=r["round"],tick=r["tick"],batch=r["batch"],seat=r["seat"],old=old,new=new))
    return dict(run=room.name,finished=(perf/"seat_exits.json").is_file(),opens=counts,original_requests=results)


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("room",nargs="+",type=Path)
    ap.add_argument("--out",type=Path,required=True)
    args=ap.parse_args()
    report=dict(method="Every actual CHOICE_OPEN is tested with the same peer-active silent-owner condition before first draw, "
                       "including an explicit legacy seats-absent variant. Actual requests are separately replayed using their recorded QPC markers.",
                hashes={name:hashlib.sha256(Path(mod.__file__).read_bytes()).hexdigest() for name,mod in (("ab",OLD),("c",NEW))},
                rooms=[audit(p) for p in args.room])
    args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    for room in report["rooms"]:
        print(room["run"],room["opens"],len(room["original_requests"]),sum(r["old"]!=r["new"] for r in room["original_requests"]))
