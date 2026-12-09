"""Reconcile RL_010 with raw HP writes, movement samples and the combat clock."""
from math import hypot, isclose

from verify_imprint import events, one, ordered, require

SHARED = {"SHOCK_STRIDE_TRIGGER", "SHOCK_STRIDE_SPEED", "SHOCK_HIT", "SHOCK_REPLAY",
          "SHOCK_WALK", "SHOCK_BOUNDARY", "SHOCK_RESTART"}


def verify(rows, seat, count):
    trigger = one(rows,"SHOCK_HIT",stage="start",seat=1)
    origin = int(trigger["tick"])
    probes = events(rows,"SHOCK_HIT")
    stages = ["dodge",*["other"+str(n) for n in range(2,count+1)],"start","last_active","expired","last_cooldown","ready"]
    require([r["stage"] for r in probes]==stages,"Missing or reordered shock damage probes")
    for r in probes:
        label, target, key = r["stage"],r["seat"],r["key"]
        dodged = label=="dodge"
        kind = "HIT_DODGED" if dodged else "DAMAGE_APPLIED"
        receipt = one(rows,kind,key=key,source=r["foe"],target=target)
        before,after = float(r["before"]),float(r["after"])
        require((before==after if dodged else before>after) and r["result"]==("dodged" if dodged else "applied"),"Unexpected damage outcome")
        if not dodged:
            require(isclose(float(receipt["before"]),before,abs_tol=.006)
                    and isclose(float(receipt["actual"]),after,abs_tol=.006),"Issued damage differs from native HP")
        retry = one(rows,"SHOCK_REPLAY",key=key,result="duplicate",seat=target)
        ordered(receipt,r,retry)
        require(retry["tick"]==r["tick"] and isclose(float(retry["hp"]),after,abs_tol=1e-5)
                and retry["speed"]==r["speed"],"Duplicate contact changed health or speed")
        starts = events(rows,"SHOCK_STRIDE_TRIGGER",key=key)
        if label in ("start","ready"):
            require(len(starts)==1,"Missing or repeated sprint")
            ordered(receipt,starts[0],r)
            t=int(r["tick"])
            require(int(starts[0]["expires"])==t+40 and int(starts[0]["ready_at"])==t+140,"Wrong duration or cooldown")
        else:
            require(not starts,"Sprint on dodge, cooldown hit or non-holder")
        if target!="1":
            require(float(r["speed"])==200 and int(r["ready"])==0,"Sprint reached a non-holder")
    boundaries = {"start":(0,260),"last_active":(39,260),"expired":(40,200),
                  "last_cooldown":(139,200),"ready":(140,260),"second_expiry":(180,200)}
    for label,(offset,speed) in boundaries.items():
        b=one(rows,"SHOCK_BOUNDARY",stage=label)
        require(int(b["tick"])==origin+offset and isclose(float(b["speed"]),speed,abs_tol=.01)
                and isclose(float(b["bonus"]),speed-200,abs_tol=.01),"Incorrect speed at tick "+str(offset))
    walks={}
    for stage,expected in (("baseline",200),("boosted",260)):
        samples=events(rows,"SHOCK_WALK",stage=stage)
        require([int(r["n"]) for r in samples]==list(range(21)),"Missing walk samples")
        start=int(samples[0]["tick"])
        require([int(r["tick"]) for r in samples]==list(range(start,start+21)),"Invalid one-second window")
        if stage=="boosted":
            require(start==origin+5,"Walk outside one continuous proc")
        require(all(float(r["road"])==0 and isclose(float(r["speed"]),expected,abs_tol=.01) for r in samples),"Road or another modifier during walk")
        dx=float(samples[-1]["x"])-float(samples[0]["x"])
        dy=float(samples[-1]["y"])-float(samples[0]["y"])
        require(all(float(b["x"])>float(a["x"]) for a,b in zip(samples,samples[1:]))
                and abs(dy)<.1 and isclose(dx,expected,abs_tol=.15),"Measured displacement differs from speed")
        walks[stage]=round(hypot(dx,dy),6)
    reset=one(rows,"SHOCK_RESTART",round=2,seat=seat,owned=0,ready=0,expires=0)
    require(float(reset["bonus"])==0,"Residual sprint speed")
    return {"distance_cm":walks,"first_tick":origin,"expired_tick":origin+40,"retrigger_tick":origin+140}
