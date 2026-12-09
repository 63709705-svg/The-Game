"""Independently price every tested shard from its collector's native HP and the team ledger."""
from math import hypot, isclose, floor
from verify_imprint import events, one, ordered, require

SHARED={"PERIL_POSITION","PERIL_REQUEST","PERIL_SAMPLE","PERIL_BALANCE","RELIC_PERIL_XP",
        "XP_ATTRACT","XP_PICKUP","XP_TEAM","RELIC_SHARD_HEAL"}


def verify(rows, seat, count):
    expected={"upper":0,"flight":2000,"tie":4000,"fraction":27}
    if count>1:
        expected["nearer"]=0
    samples={}
    for stage,bp in expected.items():
        s=one(rows,"PERIL_SAMPLE",stage=stage)
        id_=s["shard"]
        winner=2 if stage=="nearer" else 1
        require(int(s["player"])==winner,"Wrong XP owner")
        positions=events(rows,"PERIL_POSITION",stage=stage,shard=id_)
        require([int(p["seat"]) for p in positions]==list(range(1,count+1)),"Missing contestant")
        # Native selection compares positions on a 1/1000 cm grid and breaks ties by seat.
        distances=[]
        for p in positions:
            x,y,ox,oy=(floor(float(p[key])*1000+.5) for key in ("x","y","ox","oy"))
            distances.append(hypot(x-ox,y-oy))
        require(distances.index(min(distances))+1==winner and max(distances)<=240000,"Wrong closest contestant")
        if winner==1:require(max(distances)==min(distances),"Unequal tie distances")
        drop=one(rows,"XP_ORB_DROP",id=id_)
        flight=one(rows,"XP_ATTRACT",id=id_,player=winner,count=count)
        pickup=one(rows,"XP_PICKUP",id=id_,player=winner,count=count)
        require(pickup["contenders"]==",".join(str(i) for i in range(1,count+1)),"Contested shard seats changed")
        acc=one(rows,"XP_TEAM",id=id_,player=winner)
        after=one(rows,"PERIL_BALANCE",stage=stage,shard=id_)
        ordered(drop,flight,s,pickup,acc,after)
        if count>1:
            rejected=one(rows,"PERIL_REQUEST",shard=id_,phase="contest",seat=3-winner,ok=0,why="another_collector")
            require(rejected["tick"]==flight["tick"],"Contested requests on different ticks")
        one(rows,"PERIL_REQUEST",shard=id_,phase="claim",seat=winner,ok=1,why="attracting")
        one(rows,"PERIL_REQUEST",shard=id_,phase="in_flight",seat=winner,ok=0,why="in_flight")
        for p in range(1,count+1):
            replay=one(rows,"PERIL_REQUEST",shard=id_,phase="settled",seat=p,ok=0,why="gone")
            ordered(after,replay)
        hp,maximum=float(s["hp"]),float(s["max"])
        if winner==1:
            sampled=one(rows,"RELIC_PERIL_XP",shard=id_,player=winner,living=1)
            hp,max_read=float(sampled["before"]),float(sampled["max"])
            require(isclose(hp,float(s["hp"]),abs_tol=.002) and isclose(max_read,maximum,abs_tol=.002),"HP changed before shard heal")
            independent=floor(min(40,max(0,60-100*hp/maximum))*100+.5)
            require(independent==bp==int(sampled["bonus_bp"]),"Wrong pre-heal curve")
            roll=one(rows,"RELIC_SHARD_HEAL",shard=id_,player=winner)
            ordered(pickup,sampled,roll,acc)
            require(isclose(float(roll["before"]),hp,abs_tol=.002) and int(roll["roll"])==int(s["face"]),"Wrong overlapping heal")
            if stage in ("tie","fraction"):
                threshold=20 if stage=="tie" else 60
                require(hp/maximum*100<=threshold+.002 and float(roll["after"])/maximum*100>threshold+.002,
                        "Did not cross HP threshold during settlement")
            if stage=="flight":
                require(isclose(float(positions[0]["hp"]),maximum,abs_tol=.002) and hp<maximum*.41,
                        "Did not sample HP at arrival")
        else:
            require(not events(rows,"RELIC_PERIL_XP",shard=id_),"Non-holder received relic bonus")
        base=int(drop["amount"])
        require(base==int(s["base"])==int(acc["base"]) and int(acc["peril_bp"])==bp,"Wrong shard or bonus")
        card=float(s["card"])
        require(isclose(card,float(acc["card_percent"])) and isclose(card+bp/100,float(acc["bonus_percent"]),abs_tol=.0001),"Wrong additive XP")
        credit=base*(10000+round(card*100)+bp)
        new_total,rem=divmod(int(s["carry"])+credit,10000)
        require(int(acc["gained"])==new_total and int(s["total"])+new_total==int(acc["total"])==int(after["total"])
                and rem==int(acc["remainder_bp"])==int(after["carry"]) and rem//100==int(acc["remainder"])
                and credit==int(after["credit"]),"Team XP ledger lost or duplicated fractional credit")
        samples[stage]={"shard":id_,"collector":winner,"before":hp,"after":float(after["hp"]),"max":maximum,
                        "bonus_pct":bp/100,"card_pct":card,"base":base,"credit":credit/10000,
                        "whole_awarded":new_total,"carry_before":int(s["carry"])/10000,"carry_after":rem/10000}
    return {"samples":samples}
