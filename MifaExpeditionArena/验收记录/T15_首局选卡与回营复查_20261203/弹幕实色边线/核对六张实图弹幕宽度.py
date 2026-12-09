"""Measure the nine visible real strips in six boss images using local colour interpolation and independent rows."""
import hashlib
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image

ORANGE=np.array([255,158,44],dtype=float)
HERE=Path(__file__).resolve().parent
ROOMS=('cccfc0fb34584bd28a59023aa9c4537b','11651a106abd4d63ae86c71c88074931')


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def runs(x):
    return np.split(x,np.flatnonzero(np.diff(x)>1)+1)


def sample(file):
    im=np.asarray(Image.open(file).convert('RGB'),dtype=float)
    assert im.shape==(695,1280,3)
    r,g,b=im.transpose(2,0,1)
    strongest=(r-b>120)&(r-g>35)&(g-b>65)&(r>167)
    centers=[]
    for y in range(395,541):
        x=np.flatnonzero(strongest[y,345:960])+345
        stripes=[pts for pts in runs(x) if 0<len(pts)<=6]
        if len(stripes)==9 and all(v[0]-u[-1]>=8 for u,v in zip(stripes,stripes[1:])):
            centers.append((y,[pts.mean() for pts in stripes]))
    assert len(centers)>65
    y=np.asarray([z[0] for z in centers]);x=np.asarray([z[1] for z in centers])
    lines=[]
    for i in range(9):
        slope,x0=np.polyfit(y[::2]-462,x[::2,i],1)
        # Hold out every other image row from the centre fit.
        residual=x[1::2,i]-(x0+slope*(y[1::2]-462))
        samples=[];soft=[];half=[];cores=[]
        for yy in range(397,539):
            mid=x0+slope*(yy-462);xx=np.arange(round(mid)-6,round(mid)+7)
            rgb=im[yy,xx];bg=(np.median(rgb[:2],axis=0)+np.median(rgb[-2:],axis=0))/2
            delta=ORANGE-bg
            alpha=np.clip((rgb-bg)@delta/(delta@delta),0,1)
            use=np.abs(xx-mid)<=3.8
            exposed=alpha[use]
            samples.append(float(exposed.sum()/np.hypot(1,slope)))
            half.append(float(np.sum(exposed>=.5)/np.hypot(1,slope)))
            soft.append(int(np.sum((exposed>.10)&(exposed<.90))))
            cores.append(int(np.sum(np.max(np.abs(rgb[use]-ORANGE),axis=1)<=3)))
        def stats(v):
            return [round(float(q),4) for q in np.percentile(v,[10,50,90])]
        lines.append(dict(index=i+1,thickness_arg=2 if i%3==1 else 4,
            x_at_y462=float(x0),dx_per_y=float(slope),heldout_center_residual_abs_P90_px=float(np.percentile(abs(residual),90)),
            effective_alpha_width_P10_P50_P90_px=stats(samples),half_alpha_normal_width_P10_P50_P90_px=stats(half),
            partially_covered_pixel_count_P10_P50_P90=stats(soft),
            exact_core_pixel_count_P10_P50_P90=stats(cores)))
    return dict(file=file.name,sha256=digest(file),used_rows=len(centers),lines=lines)


def main(out):
    docs={}
    for rid in ROOMS:
        folder=HERE.parent/rid
        receipt=json.loads((folder/'首领边界原生回执.json').read_text('utf-8'))
        group={}
        for tag,obj in receipt['shots']['barrage']['repeats'].items():
            if obj.get('sha256'):
                p=folder/obj['file'];assert digest(p)==obj['sha256']
                group[tag]=sample(p)
        docs[rid]=group
    out.write_text(json.dumps(docs,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for rid,grp in docs.items():
        for label,row in grp.items():
            print(rid[:4],label,[(th,round(float(np.median([z['effective_alpha_width_P10_P50_P90_px'][1] for z in row['lines'] if z['thickness_arg']==th])),3)) for th in (2,4)])


if __name__=='__main__':main(Path(sys.argv[1]))

