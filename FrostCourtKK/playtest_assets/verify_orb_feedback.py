"""Verify the round-one two-seat orb feedback fixture against native events and six Y3 images."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_orb_mod import before, close, events, one, read, require


def position(row):
    return [float(row[k]) for k in ("x", "y")]


def picture(path):
    with Image.open(path) as image:
        require(image.format == "PNG" and image.size == (1600, 900), f"Wrong Y3 image dimensions: {path}")
        image.verify()
    with Image.open(path) as image:
        image.load()
        sample = image.crop((240, 135, 1360, 765)).resize((96, 54)).convert("RGB")
        require(len(sample.getcolors(96*54)) > 32, f"Empty or flat game surface: {path}")
    return dict(file=path.name, width=1600, height=900, sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def inspect(path, folder, images, seat):
    run = folder.name
    rows = read(path)
    require(rows[0]["run"] == run and rows[0]["client"] == str(seat), f"Wrong run/owner in {path}")
    first = [r for r in rows if r["round"] == "1"]
    ready = one(first, "READY", players=2, roster="1,2")
    peers = {p["source"]: p["token"] for p in events(first, "PEER")}
    require(set(peers) == {"1", "2"} and all(token.startswith(f"{ready['session']}-1-{key}-") for key, token in peers.items()),
            f"Missing independent peer receipts: P{seat}")
    # Other build probes can follow for several rounds. Only this fixture determines this result.
    retired = one([r for r in first if r.get("name") == "orb_feedback_objects_retired"], "BUILD_CASE", **{"pass": 1})
    rows = [r for r in first if r["_index"] <= retired["_index"]]
    marks = events(rows,"ORB_FEEDBACK_CASE")
    require([m["case"] for m in marks] == ["hit","lost","expired"], "Three ordered outcomes required")
    require(len(events(rows, "ORB_FEEDBACK_VIEW")) == 3, "Wrong number of local views")
    observed = events(rows,"ORB_FEEDBACK_RETIRE")
    require(len(observed)==3, "All three native effect retirement receipts are required")
    simulation, views = [], []
    for i, mark in enumerate(marks):
        stage,key = mark["case"],mark["key"]
        cast = one(rows,"CAST_COMMITTED", key=key, source=1, spell="SP_003", generation=0, parent=0, shot=1, shots=1)
        view = one(rows,"ORB_FEEDBACK_VIEW", case=stage, key=key, seat=seat, native_live=1)
        require(cast["cast"] == mark["cast"] and mark["source"] == "1" and
                int(cast["expires"])-int(cast["tick"]) == 60 and close(cast["damage"], 10), "Wrong primary orb")
        require(view["density"] == ("full" if seat==1 else "low") and int(view["hit_volume"]) == (24 if seat==1 else 0),
                "Wrong presentation settings")
        require(int(mark["fades"]) == i and not events(rows,"ORB_SPLIT",parent=cast["cast"]), "Unexpected child or fade")
        spawn = one(rows,"ENEMY_CREATED",target=cast["target"])
        before(spawn,cast)
        health = int(float(spawn["hp"]))
        victim_hits = events(rows,"DAMAGE_APPLIED",target=cast["target"])
        note = dict(case=stage, cast=cast["cast"], key=key, tick=int(cast["tick"]),
                    target=cast["target"], initial_hp=health, observed_hp=float(mark["hp"]))
        hits = events(rows,"DAMAGE_APPLIED",key=key)
        audio = events(rows,"FEEDBACK_AUDIO",viewer=seat,kind="hit",token=key)
        if stage=="hit":
            contact = one(rows,"SPELL_CONTACT",cast=cast["cast"],source=1,target=cast["target"],relation="enemy")
            hit = one(rows,"DAMAGE_APPLIED",key=key,cast=cast["cast"],source=1,spell="SP_003",target=cast["target"])
            before(cast,contact,hit,mark,view)
            require(len(victim_hits)==1 and health==40 and close(hit["amount"],10) and close(hit["actual"],30)
                    and close(hit["actual"],mark["hp"]) and close(hit["before"],health) and mark["sound_requests"]=="1"
                    and not events(rows,"SHOT_CANCEL",key=key), "Normal hit did not deduct ten exactly once")
            require(len(audio)==1 and (seat==2 or audio[0]["native"]=="1"), "Missing original hit audio receipt")
            require(view["fx"]==ready["fx"] and mark["reason"]=="hit", "Wrong native impact")
            terminal=contact
        else:
            reason="target_dead" if stage=="lost" else "expired"
            cancel=one(rows,"SHOT_CANCEL",key=key,cast=cast["cast"],source=1,target=cast["target"],reason=reason,fade=102724,ticks=12)
            before(cast,cancel,mark,view)
            require(not hits and not events(rows,"SPELL_CONTACT",cast=cast["cast"]) and not audio and mark["sound_requests"]=="0",
                    f"Cancelled orb made contact, applied damage or requested a hit sound: {key}")
            require(mark["reason"]==reason and view["fx"]==cancel["fade"] and close(view["scale"],cancel["scale"])
                    and float(cancel["height"])==78, "Wrong miss particle")
            if stage=="lost":
                other = one(rows,"CAST_COMMITTED",source=2,spell="SP_003",target=cast["target"])
                kill = one(rows,"DAMAGE_APPLIED",key=other["key"],source=2,target=cast["target"],spell="SP_003")
                death = one(rows,"UNIT_DIED",key=other["key"],source=2,target=cast["target"],deaths=1,hits=1)
                before(cast,other,kill,death,cancel)
                require(len(victim_hits)==1 and health==10 and close(kill["amount"],10) and close(kill["actual"],0)
                        and close(mark["hp"],0), "Missing teammate's lethal ten damage")
                # P1 advances before P2 in each step; it stops at its previous completed 60-cm step.
                travel=60*(int(cancel["tick"])-int(cast["tick"])-1)
                require(abs(math.dist(position(cast),position(cancel))-travel)<.1,"Lost orb was not at its last flight position")
                note["teammate_lethal_key"]=other["key"]
            else:
                require(not victim_hits and health==40 and close(mark["hp"],40) and cancel["tick"]==cast["expires"],
                        "Natural 60-tick expiry or unaffected target HP missing")
            terminal=cancel
        xy=position(terminal)
        require(math.dist(xy,position(view))<=.02, "Rendered effect differs from the actual impact/cancel position")
        scheduled=24 if stage=="hit" else 12
        retirement=one(observed,"ORB_FEEDBACK_RETIRE",case=stage,key=key,retired=1)
        before(view,retirement,retired)
        age=int(retirement["tick"])-int(retirement["born"])
        require(terminal["tick"]==retirement["born"] and age==int(retirement["age"])==scheduled,
                f"Wrong observed effect lifetime: {key}")
        note.update(terminal_tick=int(terminal["tick"]), xy=xy, effect_id=int(view["fx"]),
                    scale=float(view["scale"]), scheduled_fx_ticks=scheduled, observed_retire_ticks=age,
                    retired_by_tick=int(retired["tick"]), own_damage=sum(float(h["amount"]) for h in hits),
                    own_hit_sound_requests=int(mark["sound_requests"]))
        evidence=picture(images/f"build_{run}_p{seat}_orb_{stage}.png")
        views.append(dict(case=stage, density=view["density"], hit_volume=int(view["hit_volume"]),
                          capture_tick=int(view["tick"]), screenshot=evidence))
        simulation.append(note)
    require(len({v["screenshot"]["sha256"] for v in views})==3, "The three captures repeat one image")
    return dict(session=ready["session"], peers=peers, simulation=simulation), dict(seat=seat,log=path.name,views=views)


def verify(folder, images):
    shared=None
    reports=[]
    for seat in (1,2):
        paths=list(folder.glob(f"lua_player{seat:02d}_*.log"))
        require(len(paths)==1, f"Expected one native log for P{seat}")
        parsed,owner=inspect(paths[0],folder,images,seat)
        require(shared is None or shared==parsed, "The two seats disagree about damage, timing, positions or effects")
        shared=parsed
        reports.append(owner)
    return dict(passed=True,run=folder.name,**shared,owners=reports)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("--captures",type=Path,required=True)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    report=json.dumps(verify(args.run,args.captures),indent=2,ensure_ascii=False)
    if args.output:
        args.output.write_text(report+"\n",encoding="utf-8")
    print(report)
