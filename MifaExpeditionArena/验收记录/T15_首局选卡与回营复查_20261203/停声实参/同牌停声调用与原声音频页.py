"""Time each actual normal P1 voice termination, and match J and K on actual delivered choices."""
from bisect import bisect_left
from collections import Counter,defaultdict
from pathlib import Path
import argparse
import json
import re


STABLE="same_position_without_observed_reversal"


def read(p):return json.loads(p.read_bytes())


def summarize(room):
    normal=read(room/"正常开牌与520KiB留存.json")
    calls=read(room/"原生停声实参回放与实战调用.json")["room"]
    owners=read(room/"performance/seat_processes.json")
    vm=read(room/"performance/party-soak-vm/receipt.json")
    assert room.name==normal["room"]==calls["run"]==owners["run"]==vm["run"]
    assert normal["pid"]==owners["seats"]["1"]["pid"]
    data=defaultdict(dict)
    sound_spans={"audio_play":[],"audio_stop":[]}
    with (room/owners["seats"]["1"]["log"]).open("rb") as stream:
        for line in stream:
            if not any(b" event="+e+b" " in line for e in (b"PARTY_WARM_CALLS",b"NATURAL_CARD_TRACE",
                        b"CHOICE_OFFER",b"CHOICE_APPLIED",b"FEEDBACK_AUDIO",b"FEEDBACK_STOP")):continue
            r={k.decode():v.decode() for k,v in re.findall(rb"(\w+)=([^\s]+)",line.split(b"[MIFA] ",1)[1])}
            assert r["run"]==room.name and r["client"]=="1"
            e=r["event"]
            if e=="PARTY_WARM_CALLS":
                for span in r["spans"].split(";"):
                    kind,a,b=span.split(",")
                    if kind in sound_spans:sound_spans[kind].append((int(a),int(b)))
                continue
            if r.get("token"):
                token=r["token"]
            elif r.get("reward") and r.get("batch"):
                token="/".join((r["round"],r["batch"],r["reward"]))
            else:continue
            if e=="CHOICE_OFFER" and r["player"]=="1":data[token]["options"]=r["options"]
            elif e=="CHOICE_APPLIED" and r["player"]=="1":
                data[token].update(choice=r["option"],rank=r["rank"],before=r["before"],after=r["after"],origin=r["origin"])
            elif e=="NATURAL_CARD_TRACE" and r.get("action")=="CHOICE_INPUT_SYNC" and r.get("source")=="1" and r.get("accepted")=="1":
                data[token]["accepted_ns"]=int(r["counter_ns"])
            elif e=="FEEDBACK_STOP" and r["kind"]=="choice_open":
                data[token]["stop"]=(r["reason"],int(r["frame"]))
            elif e=="FEEDBACK_AUDIO" and r["kind"]=="choice_confirm":
                data[token]["confirm"]=(r["sound"],r["native"],r["path"],int(r["frame"]))
    limit={k:sorted(v) for k,v in sound_spans.items()}
    windows=[]
    for w in normal["windows"]:
        token=w["token"]
        state=data[token]
        required={"options","choice","rank","before","after","origin","accepted_ns"}
        assert required<=state.keys(),(token,required-state.keys())
        assert state["origin"]=="ui"
        low,high=w["click_ns"],state["accepted_ns"]
        assert w["start_ns"]<=low<=high
        relevant={}
        for kind,spans in limit.items():
            first=bisect_left(spans,(low,0))
            last=bisect_left(spans,(high+1,0))
            relevant[kind]=[t for t in spans[first:last] if t[1]<=high]
        named=(state.get("stop") is not None and state["stop"][0]=="priority" and
               state.get("confirm")==("134299900","1","2d",state["stop"][1]))
        unambiguous=(named and len(relevant["audio_stop"])==len(relevant["audio_play"])==1 and
                     relevant["audio_stop"][0][1]<=relevant["audio_play"][0][0])
        stop_ns=relevant["audio_stop"][0][0] if unambiguous else None
        selected=[]
        for hit in w["events"]:
            if not hit["selected"]:continue
            q=hit["qpc"]*1000000000//vm["frequency_hz"]
            selected.append(dict(size_B=hit["extent_B"],qpc=hit["qpc"],
                ms_after_open_audio=hit["relative_to_single_audio_return_ms"],
                ms_before_same_offers_stop=round((stop_ns-q)/1e6,3) if stop_ns is not None else None,
                strict_B=hit["held_at_checkpoints_B"].get(STABLE,0),checkpoints=hit["held_at_checkpoints_B"]))
        windows.append(dict(token=token,round=w["round"],level=w["level"],options=state["options"],
                   choice=state["choice"],version=[state["before"],state["after"],state["rank"]],
                   receipt_pair_same_frame=named,unambiguous_stop=unambiguous,click_ns=low,sync_receipt_ns=high,
                   click_and_confirmation_calls=relevant,open_to_native_stop_ms=round((stop_ns-w["public_audio_calls"][0][1])/1e6,3)
                   if stop_ns is not None and len(w["public_audio_calls"])==1 else None,selected_commits=selected))
    return dict(room=room.name,pid=normal["pid"],cold_chosen_tid=normal["unique_cold_tid"],
                measured_stop_path=calls["measured_stop_path"],windows=windows)


def pack(rows):
    hits=[v for r in rows for v in r["selected_commits"]]
    return dict(menus=len(rows),confirmed_stop_markers=sum(r["receipt_pair_same_frame"] for r in rows),
                individually_timed_stops=sum(r["unambiguous_stop"] for r in rows),selected_commits=len(hits),
                strict_held_B=sum(v["strict_B"] for v in hits),
                selected_extents=dict(Counter(r["size_B"] for r in hits)),
                actual_ms_before_same_offers_stop=[r["ms_before_same_offers_stop"] for r in hits])


def compare(rooms):
    key=lambda w:(w["round"],w["level"],w["options"],w["choice"],*w["version"])
    indexes=[{key(w):w for w in d["windows"]} for d in rooms]
    assert all(len(rows)==len(d["windows"]) for rows,d in zip(indexes,rooms))
    shared=sorted(set.intersection(*(set(d) for d in indexes)))
    return dict(rooms=[d["room"] for d in rooms],key_fields=["round","level","ordered_options","chosen","before","after","rank"],
                same_offers=len(shared),same_offers_with_following_camp=sum(k[0] in (2,3) for k in shared),
                all=[pack(d["windows"]) for d in rooms],identical_offers=[pack([index[k] for k in shared]) for index in indexes],
                pairs=[dict(key=list(k),windows=[i[k] for i in indexes]) for k in shared])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rooms",type=Path,nargs="+")
    args=parser.parse_args()
    results=[]
    for room in args.rooms:
        d=summarize(room);results.append(d)
        (room/"开牌音实际停声与原生页.json").write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding="utf8")
        print(room.name,pack(d["windows"]))
    if len(results)>1:
        d=compare(results)
        (args.rooms[-1]/"修前后同牌同构筑音频提交.json").write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding="utf8")
        print("matched",d["same_offers"],d["same_offers_with_following_camp"],d["identical_offers"])
