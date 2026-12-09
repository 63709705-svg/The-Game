"""Reconstruct eligible helpers and spell damage from actual native rescues."""
from verify_imprint import events, ordered, require
from verify_companion import near

SHARED = {"RESCUE_START", "RESCUE_INTERRUPTED", "RESCUE_COMPLETE", "RELIC_RESCUE_POWER",
          "AID_TEST_HIT", "AID_TEST_REPLAY"}


def verify(rows, seat, count):
    grants = events(rows, "RELIC_ACQUIRED", option="RL_011")
    payments = events(rows, "RELIC_RESCUE_POWER")
    if count == 1:
        require(not grants and not payments and not events(rows, "AID_TEST_HIT"), "Solo rescue relic activated")
        return {}
    require(sorted(int(r["player"]) for r in grants) == list(range(1, count)), "Rescue relic ownership")
    rescues = events(rows, "RESCUE_COMPLETE")
    require(len(rescues) == 2 and int(rescues[0]["old_life"])+1 == int(rescues[1]["old_life"]), "Two distinct lives")
    interrupted = events(rows, "RESCUE_INTERRUPTED", player=count, reason="empty")
    require(any(0 < int(r["progress"]) < 60 for r in interrupted), "Missing interrupted rescue")
    repeats = events(rows, "AID_TEST_REPLAY")
    require(len(repeats) == 3 and all(r["accepted"]=="0" and r["reason"]=="no_pending_rescue" for r in repeats),
            "Stale or incomplete rescue accepted")
    total=0
    for stage, done in enumerate(rescues,1):
        ids = [1] if stage==1 or count==2 else [1,2]
        receipt = f"r{done['round']}.rescue.p{count}.l{done['old_life']}"
        require(done["seats"]==",".join(map(str,ids)) and done["helpers"]==str(len(ids)) and done["receipt"]==receipt
                and done["player"]==str(count) and int(done["life"])==int(done["old_life"])+1
                and int(done["remaining"])==2-stage, "Invalid rescue completion")
        group = events(rows,"RELIC_RESCUE_POWER",receipt=receipt)
        total+=len(group)
        require([int(r["player"]) for r in group]==ids,"Wrong or repeated personal rescue awards")
        for item in group:
            stacks=stage if item["player"]=="1" else 1
            require(int(item["stacks"])==stacks and int(item["damage_pct"])==stacks*10
                    and int(item["crit_damage_pct"])==stacks*30 and item["rescued"]==str(count),"Rescue stacks")
            ordered(done,item)
        rep=next(r for r in repeats if r["phase"]=="already_paid" and r["receipt"]==receipt)
        ordered(group[-1],rep)
    require(total==len(payments),"Unexpected rescue award")
    probes=events(rows,"AID_TEST_HIT")
    require(len(probes)==3*count*2,"Missing actual native spell measurements")
    out={}
    for owner in range(1,count+1):
        result=[]
        for stage in range(3):
            health=[]
            stacks=stage if owner==1 else int(count==3 and owner==2 and stage==2)
            for face in (100,1):
                sample=[p for p in probes if p["stage"]==str(stage) and p["seat"]==str(owner) and p["face"]==str(face)]
                require(len(sample)==1,"Ambiguous native spell sample")
                p=sample[0]
                dmg=events(rows,"DAMAGE_APPLIED",key=p["key"])
                require(len(dmg)==1 and dmg[0]["spell"]=="SP_003" and dmg[0]["source"]==str(owner)
                        and dmg[0]["target"]==p["foe"] and dmg[0]["crit_roll"]==str(face)
                        and dmg[0]["critical"]==str(int(face==1)) and int(p["stacks"])==stacks,"Wrong starter hit")
                delta=float(p["before"])-float(p["after"])
                near(delta,float(dmg[0]["amount"]),.012,"unit HP vs event")
                base=result[0]["normal"] if result else (health[0] if health else delta)
                near(delta,base*(1+.1*stacks)*(1.5+.3*stacks if face==1 else 1),.025,"rescue damage")
                ordered(dmg[0],p)
                health.append(round(delta,6))
            result.append({"stacks":stacks,"normal":health[0],"critical":health[1]})
        out[str(owner)]=result
    return {"shots":out,"helpers":[r["seats"] for r in rescues],"receipts":[r["receipt"] for r in rescues]}
