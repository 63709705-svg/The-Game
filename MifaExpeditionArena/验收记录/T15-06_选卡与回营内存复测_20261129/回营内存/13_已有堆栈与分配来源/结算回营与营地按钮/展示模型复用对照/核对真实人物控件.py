"""Compare original native screenshots against the same local panel with its model hidden."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
from PIL import Image

here=Path(__file__).resolve().parent

def main(room,captures):
    out=here/'控件原图'
    out.mkdir(exist_ok=True)
    log,=room.glob('lua_player01_*.log')
    rows=[r for r in log.read_text(encoding='utf-8').splitlines() if f'run={room.name}' in r]
    entry,=[r for r in rows if 'event=CAMP_PORTRAIT_REGION ' in r]
    vals=dict(re.findall(r'\b(\w+)=([^\s]+)',entry))
    proof={};images={}
    for key in ('retained','fresh_reference','hidden_reference'):
        p=captures/f'campmodel_{room.name}_{key}.png'
        dst=out/p.name
        shutil.copyfile(p,dst)
        proof[key]=hashlib.sha256(dst.read_bytes()).hexdigest()
        images[key]=Image.open(dst).convert('RGB')
    dimensions={im.size for im in images.values()}
    assert len(dimensions)==1
    sw,sh=next(iter(dimensions))
    assert abs(sw/sh-float(vals['w'])/float(vals['h']))<.01
    # The project sets the showroom to 267 by 185 UI units, with a centered anchor.
    scale=sh/float(vals['resolution_y'])
    x=float(vals['x'])*sw/float(vals['w'])
    y=(1-float(vals['y'])/float(vals['h']))*sh
    box=tuple(round(v) for v in (x-267*scale/2,y-185*scale/2,x+267*scale/2,y+185*scale/2))
    assert 0<=box[0]<box[2]<=sw and 0<=box[1]<box[3]<=sh,box
    roi={k:list(im.crop(box).getdata()) for k,im in images.items()}
    baseline=roi['hidden_reference']
    def mask(data):return {i for i,(pixel,base) in enumerate(zip(data,baseline)) if max(abs(v-b) for v,b in zip(pixel,base))>=18}
    kept,fresh=mask(roi['retained']),mask(roi['fresh_reference'])
    total_union=len(kept|fresh)
    w=box[2]-box[0]
    def bounds(points):
        if not points:return None
        return [min(i%w for i in points),min(i//w for i in points),max(i%w for i in points),max(i//w for i in points)]
    report=dict(run=room.name,region_log=vals,image_size=(sw,sh),model_screen_box=box,rgb_max_channel_difference=18,
        area_px=w*(box[3]-box[1]),retained_visible_px=len(kept),fresh_visible_px=len(fresh),
        retained_shape_bounds=bounds(kept),fresh_shape_bounds=bounds(fresh),
        aligned_shape_jaccard=len(kept&fresh)/total_union if total_union else None,
        exact_same_rgb_px=sum(a==b for a,b in zip(roi['retained'],roi['fresh_reference'])),original_images=proof)
    assert len(fresh)>50,'Freshly bound native reference lacks a detectable portrait'
    (here/'人物控件原图与差分.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(box,len(kept),len(fresh),report['aligned_shape_jaccard'])

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('room',type=Path);cli.add_argument('captures',type=Path)
    args=cli.parse_args();main(args.room,args.captures)
