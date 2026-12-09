"""Check actual screenshot output and paired native/process memory, immediately and after settling."""
import argparse
import csv
import json
from pathlib import Path
from statistics import median, mean
from PIL import Image
from verify_memory_attribution import difference, points, read_json, require, unique
from verify_resource_memory import evidence


def verify(log, perf, captures):
    game=read_json(perf/"target.json")
    require(game["image"].lower()=="game_x64h.exe" and game["pid"]>0 and game["creation_filetime"]>0,"Missing game identity")
    ev=evidence(log,game)
    unique(ev["RESOURCE_END"],cases="1",failures="0",owners="1")
    unique(ev["RESOURCE_CASE"],name="screen_camp_unchanged",files="12",**{"pass":"1"})
    start=unique(ev["RESOURCE_SCREEN_BEGIN"],blocks="8",pairs="4",width="1280",height="720",warm_captures="0")
    stages=("screen_before","screen_early","screen_settled","screen_idle_tail")
    rows=points(ev,perf,game,stages)
    require(len(rows)==25 and len(ev["RESOURCE_SCREEN_REQUEST"])==24 and all(
            r["cycle"]==0 and r["round"]==1 and r["native"]["phase"]=="prepare" for r in rows),"Mixed or incomplete track")
    with (perf/"process.csv").open(encoding="utf-8-sig",newline="") as f:
        process_rows=list(csv.DictReader(f))
    samples=[(float(r["qpc_s"]),int(r["private_B"])) for r in process_rows]
    begin_qpc=int(start["counter_ns"])/1e9
    end_qpc=int(ev["MEMDIAG_POINT_END"][-1]["counter_ns"])/1e9
    viewports={(int(r["client_w"]),int(r["client_h"])) for r in process_rows
               if begin_qpc<=float(r["qpc_s"])<=end_qpc and r["window_observed"]=="1" and
               int(r["client_w"])>0 and int(r["client_h"])>0}
    require(len(viewports)==1,"Screenshot fixture viewport changed")
    w,h=viewports.pop()
    scale=min(1280/w,720/h)
    expected_size=(round(w*scale),round(h*scale))
    png_sizes=set()
    ks=("process_private_B","private_commit_B","process_ws_B","lua_heap_B")
    blocks,groups,files=[],[],[]
    for pair,first in enumerate(("capture","idle","capture","idle"),1):
        group={}
        interval=2 if pair<=2 else 10
        for side,arm in enumerate((first,"idle" if first=="capture" else "capture"),1):
            n=2*pair+side-2
            pre,early,late=rows[3*n-3:3*n]
            for row,stage in zip((pre,early,late),stages):
                require(row["stage"]==stage and row["snapshot"]["block"]==n and row["snapshot"]["sink"]==arm,"Mismatched screenshot arm")
            shots=[]
            for i in (1,2,3):
                r=unique(ev["RESOURCE_SCREEN_REQUEST"],block=str(n),pair=str(pair),sink=arm,n=str(i),interval=str(interval),width="1280",height="720")
                name=f'screenmem_{game["run"]}_b{n:02d}_{i}.png'
                require(r["file"]==name,"Wrong capture request")
                a,b=int(r["before_ns"])/1e9,int(r["after_ns"])/1e9
                require(a<=b and (not shots or a-shots[-1]["after_s"]>=interval-0.005),"Wrong capture timing")
                if arm=="capture":
                    with Image.open(captures/name) as im:
                        require(all(abs(a-b)<=1 for a,b in zip(im.size,expected_size)),"Image does not match the viewport fitted to 1280x720")
                        png_sizes.add(im.size)
                        im.load()
                    files.append(name)
                else:
                    require(not (captures/name).exists(),"Idle arm unexpectedly captured")
                shots.append(dict(before_s=a,after_s=b,file=name if arm=="capture" else None))
            t0,t1=shots[0]["before_s"],shots[-1]["after_s"]
            require(early["snapshot"]["qpc_start_s"]>=t1 and late["snapshot"]["qpc_start_s"]>=t1+19.99,
                    "Settled window did not start 20 seconds after the last request")
            burst=[p for t,p in samples if t0<=t<=t1+4]
            require(burst,"No regular Windows counters around calls")
            group[arm]={phase:{k:difference(pre,row)[k] for k in ks}
                        for phase,row in (("early",early),("settled",late))}
            group[arm]["peak_private_B"]=max(burst)-pre["values"]["process_private_B"]
            blocks.append(dict(block=n,pair=pair,sink=arm,interval_s=interval,requests=shots,values=group[arm],
                               before={k:pre["values"][k] for k in ks},settled={k:late["values"][k] for k in ks},
                               samples=[row["window_samples"] for row in (pre,early,late)]))
        groups.append(group)
    tail=rows[-1]
    require(tail["stage"]=="screen_idle_tail" and tail["snapshot"]["qpc_start_s"]>=blocks[-1]["requests"][-1]["after_s"]+60,
            "Post-capture tail is too short")
    require(sorted(files)==sorted(p.name for p in captures.glob(f'screenmem_{game["run"]}_*.png')),"Missing or unrequested capture file")
    contrasts={}
    for phase in ("early","settled"):
        contrasts[phase]={}
        for k in ks:
            vals=[g["capture"][phase][k]-g["idle"][phase][k] for g in groups]
            contrasts[phase][k]=dict(values=vals,median=median(vals),mean=mean(vals),excluding_cold_median=median(vals[1:]))
    peaks=[g["capture"]["peak_private_B"]-g["idle"]["peak_private_B"] for g in groups]
    return dict(process=game,verified_png=files,requested_size=[1280,720],observed_viewport=[w,h],decoded_sizes=sorted(png_sizes),blocks=blocks,contrasts=contrasts,peak_minus_idle_B=peaks,
                final_tail_since_last_pre={k:tail["values"][k]-blocks[-1]["before"][k] for k in ks})


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("log",type=Path)
    ap.add_argument("--performance",type=Path,required=True)
    ap.add_argument("--captures",type=Path,required=True)
    ap.add_argument("--out",type=Path,required=True)
    p=ap.parse_args()
    result=verify(p.log,p.performance,p.captures)
    p.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("Verified 12 real PNGs, 12 empty requests and 25 same-process memory windows.")

