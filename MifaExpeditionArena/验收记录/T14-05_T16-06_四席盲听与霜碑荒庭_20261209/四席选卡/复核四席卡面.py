"""Match the four rendered card states and per-owner native submissions to their engine PNGs."""
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote

import numpy as np
from PIL import Image, ImageDraw, ImageFont


ROOT=Path(__file__).resolve().parent
ROOM=ROOT/"原生四席"
LABELS=("cards_open","only_p1_submitted","waiting_for_p4","all_resumed","second_choice","clean_result","clean_camp","clean_restart")
PICKS=("UG_006","UG_007","UG_008","UG_007")
FONT=ImageFont.truetype("C:/Windows/Fonts/msyh.ttc",16)
PANELS=("cards_open","only_p1_submitted","waiting_for_p4")


def records(path):
    for line in path.read_text(encoding="utf-8",errors="replace").splitlines():
        if "[MIFA]" in line:
            yield {k:unquote(v) for k,v in re.findall(r"(\w+)=([^\s]+)",line.split("[MIFA]",1)[1])}


def text_ink(im,card):
    # Public offer text positions come from the same normal widget layout for every owner.
    # The three lines are sampled independently, away from the button edges and the icon.
    rgb=np.asarray(im.convert("RGB"),dtype=np.int16)
    sx=im.width/int(card["width"]); sy=im.height/int(card["height"])
    x=float(card["screen_x"])*sx;y=float(card["screen_y"])*sy
    ink={}
    for key,dy,cx,width in (("name",-51,20,123),("description",-8,0,173),("value",28,0,173),("action",66,0,80)):
        yy=round(y+dy*sy);xx=round(x+cx*sx)
        region=rgb[yy-round(9*sy):yy+round(9*sy)+1,xx-round(width*sx/2):xx+round(width*sx/2)+1]
        mask=np.min(region,axis=2)>=123 if key!="action" else np.max(region,axis=2)>=170
        ink[key]=int(mask.sum())
    return ink


def main():
    result={"seats":{}}
    sheet=Image.new("RGB",(2*624,6*(265+25)),(27,35,39))
    draw=ImageDraw.Draw(sheet)
    labels=("首次三选一","P1 已提交","等待 P4")
    for seat in range(1,5):
        log,=ROOM.glob(f"lua_player{seat:02}_*.log")
        data=list(records(log))
        def rows(event,**fields):
            return [r for r in data if r["event"]==event and all(r.get(k)==str(v) for k,v in fields.items())]
        finish,=rows("ART_TEST_END")
        assert finish["owners"]=="4" and finish["failures"]=="0"
        assert result.setdefault("run",finish["run"])==finish["run"]
        s=result["seats"][seat]={"cases":int(finish["cases"]),"frames":{}}
        submits=rows("CHOICE_INPUT_SYNC",batch="r1.level2",accepted=1)
        assert [(r["source"],r["option"]) for r in submits]==[(str(n+1),option) for n,option in enumerate(PICKS)]
        s["submissions"]=[{k:r[k] for k in ("source","tick","reward","option","origin","accepted")} for r in submits]
        changes=rows("CHOICE_WORLD")
        s["world_pause"]=[{"tick":int(r["tick"]),"paused":int(r["paused"])} for r in changes]
        for label in LABELS:
            cap,=rows("ART_CAPTURE",label=label)
            path=ROOM/cap["file"]
            assert path.is_file()
            item=s["frames"][label]={"file":path.name,"tick":int(cap["tick"]),"sha256":hashlib.sha256(path.read_bytes()).hexdigest()}
            if label not in PANELS:
                continue
            local,=rows("ART_PARTY_CARDS",label=label,viewer=seat)
            assert local["tick"]==cap["tick"] and int(local["hidden_buttons"])==0
            item.update({k:local[k] for k in ("title","subtitle","members","reward","batch","visible","submitted")})
            cards=rows("ART_PARTY_CARD",label=label,viewer=seat)
            assert len(cards)==int(local["visible"])
            with Image.open(path) as im:
                assert im.size==(1280,720)
                item["cards"]=[]
                for card in cards:
                    line={k:card[k] for k in ("id","slot","name","caption","value","description")}
                    line["core_pixels"]=text_ink(im,card)
                    assert min(line["core_pixels"].values())>20
                    item["cards"].append(line)
                index=PANELS.index(label)
                col=(seat-1)%2
                row=index*2+(seat-1)//2
                x=col*624;y=row*290
                draw.text((x+6,y+1),f"P{seat}  ·  {labels[index]}  ·  第 {cap['tick']} 拍",font=FONT,fill=(237,240,241))
                sheet.paste(im.crop((328,232,952,497)),(x,y+25))
    sheet.save(ROOT/"四席原尺寸卡面.png")
    (ROOT/"逐席原图与选择.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
