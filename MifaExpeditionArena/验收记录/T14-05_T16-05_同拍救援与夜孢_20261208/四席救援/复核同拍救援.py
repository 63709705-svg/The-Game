"""Measure the P3 rescue ring in the same native readbacks used for the five rays and the P2 lock."""
import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


ROOT=Path(__file__).resolve().parents[2]
path=ROOT/"T14-05_三阶段同拍与并行验收_20261208/复核三阶段同拍.py"
spec=importlib.util.spec_from_file_location("paired",path)
paired=importlib.util.module_from_spec(spec)
spec.loader.exec_module(paired)


def visible_segments(im,vertices,frame):
    rgb=np.array(im.convert("RGB"),dtype=np.int16)
    height,width=rgb.shape[:2]
    ink=paired.tracking.near(rgb,[171,194,248],22)
    vertices=paired.tracking.points(vertices,width/int(frame["width"]),height/int(frame["height"]),height)
    result=[]
    for a,b in zip(vertices[-1:]+vertices[:-1],vertices):
        v=b-a
        length=np.linalg.norm(v)
        n=np.array([-v[1],v[0]])/max(.001,length)
        q=a+np.linspace(.19,.81,max(4,round(.62*length)))[:,None]*v
        q=q[(q[:,0]>=5)&(q[:,0]<width-5)&(q[:,1]>=5)&(q[:,1]<height-5)]
        ij=np.rint(q[:,None,:]+np.arange(-4,5)[None,:,None]*n).astype(int)
        hits=int(np.any(ink[ij[:,:,1],ij[:,:,0]],axis=1).sum())
        result.append({"samples":len(q),"matching":hits,"fraction":round(hits/len(q),3) if len(q) else None})
    return result


def main(room,out):
    out.mkdir(exist_ok=True,parents=True)
    paired.main(room,out)
    tracks=json.loads((out/"四席追踪像素.json").read_bytes())
    summary={"run":tracks["run"],"ring_test":"Inner 62% of each projected rescue-ring chord, +/-4 pixels along its true normal, P3 RGB(171,194,248) max-channel difference 22. A counted chord needs four samples and 55% agreement.","seats":{}}
    phases=("pause","pause_end","camp","reopened")
    overview=Image.new("RGB",(4*480,len(phases)*290),(22,26,30))
    draw=ImageDraw.Draw(overview)
    for seat in range(1,5):
        name,=room.glob(f"lua_player{seat:02}_*.log")
        events=list(paired.tracking.records(name))
        def select(event,**fields):
            return [e for e in events if e.get("event")==event and all(e.get(k)==str(v) for k,v in fields.items())]
        start,=select("RESCUE_START",player=3)
        finish,=select("RESCUE_COMPLETE",player=3)
        seat_report={"start":start,"finish":finish,"frames":{},"phases":{}}
        summary["seats"][seat]=seat_report
        lock,=select("ART_TRACK_FRAME",viewer=seat,label="track3_lock")
        boss_token=f"r{lock['round']}.boss.{lock['group']}"
        request=select("ART_AUDIO_CLOCK",source_event="FEEDBACK_TRACK_REQUEST",token=boss_token)
        issued={}
        for cue in ("barrage","tracking","rescue_wait"):
            token=f"r{lock['round']}.p3.t{lock['warned']}" if cue=="rescue_wait" else boss_token
            row,=select("ART_AUDIO_CLOCK",source_event="FEEDBACK_AUDIO",kind=cue,token=token)
            issued[cue]={k:row.get(k) for k in ("tick","audio_qpc_ns","token","native","path")}
        seat_report["native_cues"]=issued
        if request:
            row,=request
            seat_report["tracking_request"]={k:row[k] for k in ("tick","audio_qpc_ns","token")}
            seat_report["tracking_request_to_native_ms"]=round(
                (int(issued["tracking"]["audio_qpc_ns"])-int(row["audio_qpc_ns"]))/1e6,2)
        for row in select("ART_RESCUE_FRAME",viewer=seat):
            label=row["label"]
            frame,=select("ART_TRACK_FRAME",viewer=seat,label=label)
            req,=select("ART_CAPTURE",seat=seat,label=label)
            assert frame["tick"]==req["tick"]==row["tick"]
            if label=="track3_lock":
                assert row["tick"]==start["tick"]==frame["warned"] and row["sources"]=="1,2,3,4"
            assert finish["seats"]=="4" and int(finish["tick"])-int(start["tick"])==59
            f=room/req["file"]
            entry={k:row[k] for k in ("tick","progress","sources","helper","target","locked","distances","ring_segments")}
            entry.update(file=f.name,png=f.is_file())
            if f.is_file():
                with Image.open(f) as im:
                    chords=visible_segments(im,row["ring"],frame)
                    entry["chords"]=chords
                    entry["independent_blue_chords"]=sum(c["samples"]>=4 and c["fraction"]>=.55 for c in chords)
            seat_report["frames"][label]=entry
        for i,label in enumerate(phases):
            req,=select("ART_CAPTURE",seat=seat,label="track3_"+label)
            f=room/req["file"]
            seat_report["phases"][label]={"file":f.name,"png":f.is_file(),"tick":int(req["tick"])}
            x=(seat-1)*480;y=i*290
            draw.text((x+6,y+4),f"P{seat}   {label}   tick {req['tick']}   "+("PNG" if f.is_file() else "missing"),fill="white")
            if f.is_file():
                with Image.open(f) as im:
                    overview.paste(im.convert("RGB").resize((480,270),Image.Resampling.LANCZOS),(x,y+20))
        phase_masks={}
        for label,entry in seat_report["phases"].items():
            if entry["png"]:
                with Image.open(room/entry["file"]) as im:
                    rgb=np.array(im.convert("RGB"),dtype=np.int16)
                h,w=rgb.shape[:2]
                mask=paired.tracking.near(rgb,[255,158,44],10)
                # The lower-right patch is outside the cards, minimap and corner counters.
                phase_masks[label]=mask[round(.43*h):round(.90*h),round(.65*w):round(.93*w)]
                entry["orange_lower_right"]=int(phase_masks[label].sum())
        if "pause" in phase_masks and "pause_end" in phase_masks:
            a,b=phase_masks["pause"],phase_masks["pause_end"]
            union=int((a|b).sum())
            seat_report["pause_orange_intersection_over_union"]=round(int((a&b).sum())/union,5) if union else None
    overview.save(out/"四席暂停营地与重开.png")
    (out/"四席救援实测.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    main(args.room,args.out)
