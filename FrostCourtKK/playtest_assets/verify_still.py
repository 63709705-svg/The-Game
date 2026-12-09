"""Rebuild RL_022 stack changes and measured timed walks from independent native Y3 positions."""
import argparse
import json
import math
import re
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, ordered, require
from verify_relic_chests import native_pick
from verify_relic_catalog import catalog


SHARED=set("""READY PEER STILL_CATALOG CHEST_SPAWN CHEST_END RELIC_POOL RELIC_ACQUIRED CHOICE_INPUT_SYNC CHOICE_APPLIED
STILL_BOX_SEED STILL_STRIDE STILL_SAMPLE STILL_NATIVE_ORDER INPUT DUO_STRIDE_TRIGGER DUO_STRIDE_SPEED STILL_CONTACT""".split())


def near(a,b,t,why):
    require(abs(float(a)-b)<=t,f"{why}: got {a}, expected {b} +/- {t}")


def native_chests(rows,seat,size):
    pool=catalog(rows,"STILL_CATALOG",10,size)
    wanted=["RL_022","RL_017"] if seat==1 else ["RL_014","RL_018"]
    awards=[]
    for n,target in enumerate(wanted[:size],1):
        chest=f"ob014_{n}"
        box=one(rows,"CHEST_SPAWN",id=chest,source="natural")
        seed=one(rows,"STILL_BOX_SEED",chest=chest)
        opened=one(rows,"CHEST_END",id=chest,source="natural",outcome="opened")
        hand=one(rows,"RELIC_POOL",player=seat,seats=size,chest=chest,source="natural")
        p=one(rows,"STILL_BOX_PANEL",seat=seat,chest=chest,reward=hand["reward"],target=target,cards=hand["options"])
        pick=native_pick(rows,seat,hand["reward"])
        grant=one(rows,"RELIC_ACQUIRED",option=target,reward=hand["reward"],player=seat,origin="choice")
        require(set(hand["pool"].split(","))==pool and pick["option"]==target and target in hand["options"].split(","),"Wrong native chest supply/recipient")
        ordered(box,seed,opened,hand,p,pick,grant)
        awards.append({"chest":chest,"seed":int(seed["seed"]),"item":target})
        pool.remove(target)
    return awards


def trace(rows,stage,seat):
    r=events(rows,"STILL_SAMPLE",stage=stage,seat=seat)
    require(len(r)>10 and [int(z["n"]) for z in r]==list(range(len(r))) and
            [int(z["tick"]) for z in r]==list(range(int(r[0]["tick"]),int(r[0]["tick"])+len(r))),"Missing/duplicate native tick: "+stage)
    for z in r:
        stacks=int(z["stacks"])
        require(0<=stacks<=5 and int(z["held"])==int(seat==1) and int(z["pct"])==6*stacks,"Ownership/percent "+stage)
        if seat!=1: require(stacks==int(z["moved"])==int(z["stationary"])==0,"Peer inherited stack state")
        road=float(z["road"])
        unboosted=(200+road)*(1+.06*stacks)
        boost=.25*unboosted if int(z["expires"])>0 else 0
        near(z["duo"],boost,.025,"RL_017 component")
        near(z["speed"],unboosted+boost,.025,"Native Y3 movement speed")
        if stage!="charge": near(road,0,.001,"Actual road-free measurement")
    return r


def reconstruct(r):
    for a,b in zip(r,r[1:]):
        stacks,stationary,moving=(int(a[k]) for k in ("stacks","stationary","moved"))
        displaced=any(math.floor(float(a[k])*1000+.5)!=math.floor(float(b[k])*1000+.5) for k in ("x","y"))
        if displaced:
            stationary=0
            if stacks:
                moving+=1
                if moving==20: stacks-=1;moving=0
        elif stacks<5:
            stationary+=1
            if stationary==20: stacks+=1;stationary=0
        require((int(b["stacks"]),int(b["stationary"]),int(b["moved"]))==(stacks,stationary,moving),
                f"Geometry and actual stack state disagree at {b['stage']} tick {b['tick']}")


def delta(a,b):
    return float(b["x"])-float(a["x"]),float(b["y"])-float(a["y"])


def window(r,i):
    part=r[i:i+21]
    require(len(part)==21,"Incomplete 20-tick physical interval")
    expected=sum(float(z["speed"])/20 for z in part[:-1])
    dx,dy=delta(part[0],part[-1])
    frames=0
    for a,b in zip(part,part[1:]):
        step,side=delta(a,b)
        near(side,0,.09,"Sideways displacement")
        low,high=sorted((float(a["speed"])/30,float(b["speed"])/30))
        fits=[f for f in (1,2) if low*f-.08<=step<=high*f+.08]
        require(fits,f"Native movement increment {step} inconsistent with rates at {b['tick']}")
        frames+=fits[0]
    require(frames==30,"A full second after observed onset must span 30 native movement frames")
    # Rate changes at a combat-tick edge can split a native 30-Hz interval.
    # The allowance follows the actual speed transition within the window.
    allowance=.12+sum(abs(float(b["speed"])-float(a["speed"]))/30 for a,b in zip(part,part[1:]))
    near(dx,expected,allowance,"Measured 20-tick distance")
    return {"from":int(part[0]["tick"]),"to":int(part[-1]["tick"]),"native_frames":frames,
            "x_start":float(part[0]["x"]),"x_end":float(part[-1]["x"]),"actual_cm":round(math.hypot(dx,dy),5),
            "sampled_speed_integral_cm":round(expected,5),"initial_speed":float(part[0]["speed"]),"final_speed":float(part[-1]["speed"])}


def verify_key(rows,stage,viewer):
    down=one(rows,"STILL_KEY",stage=stage,seat=viewer,down=1,key="W")
    up=one(rows,"STILL_KEY",stage=stage,seat=viewer,down=0,key="W")
    intents=events(rows,"INPUT",player=viewer,source="injected",mask=1)
    require(any(down["_index"]<e["_index"]<up["_index"] for e in intents)
            and any(e["_index"]>up["_index"] for e in events(rows,"INPUT",player=viewer,source="injected",mask=0)),"Missing owner W ingress")


def check_hud(rows,stage,viewer,stacks):
    hud=one(rows,"STILL_HUD",stage=stage,seat=viewer,stacks=stacks if viewer==1 else 0)
    if viewer==1:
        require(f"静候疾行_{stacks}/5" in hud["caption"] and f"+{6*stacks}%" in hud["caption"],"Wrong holder HUD")
    else:
        require("静候疾行" not in hud["caption"],"Peer HUD shows another player's stacks")


def solo(rows):
    r=trace(rows,"charge",1); reconstruct(r)
    require(len(r)==121 and int(r[0]["stationary"])==int(r[0]["stacks"])==0,"Incorrect start of stationary period")
    for n,s in ((20,1),(80,4),(100,5),(120,5)):
        require(int(r[n]["stacks"])==s and delta(r[0],r[n])==(0,0),"Incorrect stationary duration/cap")
        check_hud(rows,"stand"+str(n),1,s)
    d=trace(rows,"drain",1); reconstruct(d);verify_key(rows,"drain",1)
    first=next(i for i in range(1,len(d)) if delta(d[i-1],d[i])[0]>.001)
    require(int(d[first]["stacks"])==5 and int(d[first]["moved"])==1,"Actual onset not captured")
    samples=[]
    for i in range(6):
        report=window(d,first+20*i)
        near(report["initial_speed"],260-12*i,0,"Ordered native movement speed")
        # Include the actual first moving tick as well as a full frame-aligned
        # second. The very first interval can contain a partially elapsed frame.
        a,b=d[first-1+i*20],d[first-1+(i+1)*20]
        report["onset_window_cm"]=round(math.hypot(*delta(a,b)),5)
        samples.append(report)
    check_hud(rows,"empty",1,0)
    short=trace(rows,"short",1); reconstruct(short)
    first_stop=one(rows,"STILL_NATIVE_ORDER",stage="first",action="stop")
    restart=one(rows,"STILL_NATIVE_ORDER",stage="second",action="move_to_pos")
    ordered(one(rows,"STILL_NATIVE_ORDER",stage="first",action="move_to_pos"),first_stop,restart,one(rows,"STILL_NATIVE_ORDER",stage="second",action="stop"))
    mid=[z for z in short if first_stop["_index"]<z["_index"]<restart["_index"]]
    require(len(mid)==8 and all(int(z["stacks"])==5 and int(z["moved"])==16 and delta(mid[0],z)==(0,0) for z in mid),"Interrupted remainder or actual stop")
    tail=[z for z in short if z["_index"]>restart["_index"]]
    moved=sum(delta(a,b)!=(0,0) for a,b in zip([mid[-1]]+tail,tail))
    require(moved==4 and int(tail[-1]["moved"])==0 and int(tail[-1]["stacks"])==4,"Resume failed to consume exactly four more moving ticks")
    check_hud(rows,"short_stop",1,5)
    return {"idle_seconds":{"1":1,"4":4,"5":5,"6":5},"one_second_walks":samples,"short_stop":{"first_moves":16,"stationary_ticks":len(mid),"resumed_moves":moved,"final_stacks":4}}


def pair(rows,viewer):
    trig=events(rows,"DUO_STRIDE_TRIGGER",owner=1,ally=2)
    require(len(trig)==2,"Expected two genuine contacts")
    outputs={}
    for stage,t in zip(("early","late"),trig):
        start,expiry=int(t["tick"]),int(t["expires"])
        require(expiry==start+100,"Incorrect duration of RL_017")
        contact=one(rows,"STILL_CONTACT",stage=stage,mover=2)
        require(int(contact["tick"])<start,"Contact placement must precede the genuine entry")
        verify_key(rows,stage,viewer)
        holder=trace(rows,stage,1);reconstruct(holder)
        peer=trace(rows,stage,2)
        if stage=="early":
            require(int(holder[0]["stacks"])==5 and float(holder[0]["speed"])==325
                    and float(peer[0]["speed"])==250,"Both genuine native starting speeds are required")
        require(any(int(z["tick"])==expiry and float(z["duo"])==0 for z in holder),"Expiry not observed")
        last_stack=next(int(b["tick"]) for a,b in zip(holder,holder[1:]) if int(a["stacks"])==1 and int(b["stacks"])==0)
        require((expiry<last_stack) if stage=="early" else (last_stack<expiry),"Did not reverse effect expiry order")
        phases=[]
        for label,condition in (("overlap",lambda z:int(z["stacks"])>0 and float(z["duo"])>0),
                                ("one_remaining",lambda z:int(z["stacks"])>0 and float(z["duo"])==0 if stage=="early" else int(z["stacks"])==0 and float(z["duo"])>0),
                                ("restored",lambda z:int(z["stacks"])==0 and float(z["duo"])==0)):
            for i in range(1,len(holder)-20):
                if (int(holder[i]["tick"])<start or not all(condition(z) for z in holder[i:i+21])
                    or any(not (1<=dx<=23 and abs(dy)<.09) for r in (holder,peer)
                           for dx,dy in (delta(a,b) for a,b in zip(r[i-1:i+20],r[i:i+21])))):
                    continue
                phases.append({"phase":label,"owner":window(holder,i),"peer":window(peer,i)})
                break
            else: raise ValueError(f"No full native second in {stage} {label}")
        outputs[stage]={"trigger_tick":start,"expires_tick":expiry,"zero_stacks_tick":last_stack,"measured_seconds":phases}
    check_hud(rows,"both",viewer,5);check_hud(rows,"stride_only",viewer,0);check_hud(rows,"baseline",viewer,0)
    for r in (holder,peer):
        z=r[-1]
        near(z["duo"],0,0,"Residual duo buff");near(z["speed"],200,.015,"Final native baseline")
    return outputs


def verify(folder,suite):
    folder=Path(folder)
    size={"stillsolo":1,"stillpair":2}[suite]
    logs=sorted(folder.glob("lua_player??_*.log"))
    require(len(logs)==size,"Wrong client log count")
    prior=None;owners={}
    for seat,p in enumerate(logs,1):
        prefix=suite.upper();rows=load(p,prefix)
        # The HUD uses IDEOGRAPHIC SPACE between spells and relic text. It is
        # part of the player's full native HUD caption, not a field delimiter.
        lines=p.read_text(encoding="utf-8-sig").splitlines()
        for hud in events(rows,"STILL_HUD"):
            caption=re.search(r" caption=(.*?) run=",lines[hud["_index"]-1])
            require(caption,"Missing native HUD caption")
            hud["caption"]=caption[1]
        require(rows[0]["run"]==folder.name and rows[0]["client"]==str(seat) and not events(rows,"CHEST_FIXTURE_POOL"),"Wrong room or catalog")
        one(rows,"READY",players=size,roster="1" if size==1 else "1,2")
        end=one(rows,prefix+"_END",failures=0,owners=size)
        rows=[r for r in rows if r["_index"]<=end["_index"]]
        owners[seat]={"chests":native_chests(rows,seat,size),"samples":solo(rows) if size==1 else pair(rows,seat)}
        sync=[{k:v for k,v in r.items() if k not in {"client","_index"}} for r in rows if r["event"] in SHARED]
        require(prior is None or prior==sync,"Authoritative facts differ between clients")
        prior=sync
    return {"passed":True,"suite":suite,"room":folder.name,"authoritative_events":len(prior),"owners":owners}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("suite",choices=("stillsolo","stillpair"));p.add_argument("folder",type=Path);p.add_argument("--out",type=Path)
    a=p.parse_args();result=json.dumps(verify(a.folder,a.suite),ensure_ascii=False,indent=2)
    if a.out:a.out.write_text(result+"\n",encoding="utf-8")
    print(result)
