"""Retain completed per-seat accounting and pre-crash facts from the actual interrupted F room."""
from pathlib import Path
import argparse,csv,json,re
BASE=Path(__file__).resolve().parent.parent
keys=re.compile(rb"\b(\w+)=([^\s]+)")
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("room",type=Path);ap.add_argument("out",type=Path);a=ap.parse_args()
    raw=a.room;out=a.out;perf=raw/"performance";exits=read(perf/"seat_exits.json");owners=read(perf/"seat_processes.json")
    assert owners["run"]==exits["run"]==raw.name
    watched=("NATURAL_RESULT","NATURAL_ACCOUNT","PARTY_SOAK_CAMP_ENTER","PARTY_SOAK_CAMP","PARTY_SOAK_CAMP_HANDLES","PICKUP_LABEL_CACHE","TRAINING_PAYLOAD","PARTY_SOAK_BEGIN","XP_PICKUP","XP_TEAM")
    tokens=[(" event="+k+" ").encode() for k in watched]
    data={}
    for seat,owner in owners["seats"].items():
        grouped={k:[] for k in watched};tail=None
        for line in (raw/owner["log"]).open("rb"):
            if b" event=" in line:tail=line
            if not any(k in line for k in tokens):continue
            d={k.decode():v.decode() for k,v in keys.findall(line)};assert d["run"]==raw.name and d["client"]==seat
            d["log_local_time"]=line[1:19].decode()
            grouped[d["event"]].append(d)
        last={k.decode():v.decode() for k,v in keys.findall(tail)};last["log_local_time"]=tail[1:19].decode()
        assert len(grouped["NATURAL_ACCOUNT"])==len(grouped["NATURAL_RESULT"])==1
        result,account=grouped["NATURAL_RESULT"][0],grouped["NATURAL_ACCOUNT"][0]
        assert result["round"]=="1" and account["round"]=="2" and all(result[k]==account[k] for k in ("seat","match","reward","balance"))
        payload=next(d for d in grouped["TRAINING_PAYLOAD"] if d["player"]==seat)
        assert all(result[k]==payload[k] for k in ("match","reward","outcome","reason"))
        camps=[]
        with (perf/("P"+seat)/"process.csv").open(encoding="utf-8-sig",newline="") as fh:
            rows=list(csv.DictReader(fh))
        for cycle in (0,1):
            start,stop,sdk=[next(d for d in grouped[k] if int(d["cycle"])==cycle) for k in ("PARTY_SOAK_CAMP_ENTER","PARTY_SOAK_CAMP","PARTY_SOAK_CAMP_HANDLES")]
            lo,hi=[int(q["counter_ns"])/1e9 for q in (start,stop)]
            sample=min((q for q in rows if lo<=float(q["qpc_s"])<=hi),key=lambda r:abs(float(r["qpc_s"])-lo-3))
            assert int(sample["pid"])==owner["pid"]
            camps.append(dict(cycle=cycle,qpc_s=float(sample["qpc_s"]),private_B=int(sample["private_B"]),working_set_B=int(sample["working_set_B"]),
                              lua_kib=float(stop["lua_kib"]),sdk={k:int(v) for k,v in sdk.items() if k.startswith(("sdk_","choice_"))}))
        data[seat]=dict(pid=owner["pid"],exits=exits["seats"][seat],first_result=result,first_account=account,first_payload=payload,
                        camps=camps,last_logged_game_event=last,last_pickup=grouped["XP_PICKUP"][-1],last_team_xp=grouped["XP_TEAM"][-1],
                        completed_pickup_receipt=grouped["PICKUP_LABEL_CACHE"])
    assert data["4"]["exits"]["code_before_job_cleanup"]==0xc0000374
    assert all(data[s]["exits"]["code_before_job_cleanup"]==259 for s in "123")
    out.mkdir(parents=True,exist_ok=True)
    (out/"中断房首局与回营.json").write_text(json.dumps(dict(room=raw.name,seats=data),indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    print([(s,x["first_result"]["balance"],x["camps"][1]["private_B"]) for s,x in data.items()])
if __name__=="__main__":main()
