"""Calibrate the visible square-glyph footprint against archived per-edge screen endpoints and four genuine screenshots."""
from pathlib import Path
import json
import re
import sys
import numpy as np
from PIL import Image,ImageFilter

HERE=Path(__file__).resolve().parent
RID='708467e1212d4766990aad73200cf6dd'
OLD=HERE.parents[1]/'T15-06_四席卡顿内存与拾取_20261128/四席帧时间'


def prep(seat,registration=(0,0)):
    log=OLD/RID/f'lua_player0{seat}_test_account{seat}.log'
    file=OLD/'首次五路预警像素'/f't1506_fan_{RID}_p{seat}.png'
    image=np.asarray(Image.open(file).convert('RGB'),int)
    h,w=image.shape[:2]
    mask=np.max(np.abs(image-[255,158,44]),axis=2)<=3
    ui=np.zeros((h,w),bool)
    ui[110:h-45,round(w*.16):round(w*.84)]=True
    parts=[];union=[]
    for line in log.open('rb'):
        if b' event=OVERLAP_FAN_PIXELS ' not in line:continue
        f=dict(re.findall(rb'\b(\w+)=([^\s]+)',line))
        assert f[b'run'].decode()==RID and int(f[b'seat'])==seat and f[b'hud_visible']==b'1'
        sx=w/int(f[b'width']);sy=h/int(f[b'height'])
        for i,seg in enumerate(f[b'points'].split(b'|')):
            x,y,u,v=[float(n) for n in seg.split(b',')]
            a=np.array([x*sx,h-y*sy])+registration;b=np.array([u*sx,h-v*sy])+registration
            vector=b-a;l=np.linalg.norm(vector);axis=vector/l;n=np.array([-axis[1],axis[0]])
            thick=(2 if i==0 else 4 if i<3 else 3)*h/1080
            mn=np.maximum(np.floor(np.minimum(a-.22*vector,b+.22*vector)-9).astype(int),0)
            mx=np.minimum(np.ceil(np.maximum(a-.22*vector,b+.22*vector)+9).astype(int),[w-1,h-1])
            if any(mx<mn):continue
            yy,xx=np.mgrid[mn[1]:mx[1]+1,mn[0]:mx[0]+1]
            dx,dy=xx+.5-a[0],yy+.5-a[1]
            t=(dx*axis[0]+dy*axis[1])/l;o=dx*n[0]+dy*n[1]
            good=(t>=-.21)&(t<=1.21)&(abs(o)<=8)&ui[yy,xx]
            idx=(yy*w+xx)[good]
            if not len(idx):continue
            parts.append([idx,t[good].astype(np.float32),o[good].astype(np.float32),l,thick])
            union.append(idx)
    all_idx=np.unique(np.concatenate(union))
    for p in parts:p[0]=np.searchsorted(all_idx,p[0])
    return parts,mask.ravel()[all_idx],len(all_idx),all_idx,(h,w)


def evaluate(ds,p,details=False):
    # Dimensions are ratios of projected length or original thickness. Horizontal/vertical
    # subpixels use screenshot-pixel coordinates; the native texture sampler is not simulated.
    start,end,upper,lower=p
    totals=np.zeros(3,dtype=int)
    one=np.zeros(4,dtype=int)
    for parts,truth,n,indices,shape in ds:
        predicted=np.zeros(n,bool)
        for idx,t,o,length,thickness in parts:
            eligible=(t>=start)&(t<=end)&(o>=upper*thickness)&(o<=lower*thickness)
            predicted[idx[eligible]]=True
        totals+=[np.sum(predicted&truth),np.sum(predicted&~truth),np.sum(~predicted&truth)]
        if details:
            base=np.zeros(shape,dtype=np.uint8);cand=np.zeros_like(base)
            base.ravel()[indices]=truth;cand.ravel()[indices]=predicted
            dbase=np.asarray(Image.fromarray(base).filter(ImageFilter.MaxFilter(3))).astype(bool)
            dcand=np.asarray(Image.fromarray(cand).filter(ImageFilter.MaxFilter(3))).astype(bool)
            one+=[np.sum(truth&dcand.ravel()[indices]),np.sum(predicted&dbase.ravel()[indices]),np.sum(truth),np.sum(predicted)]
    tp,fp,fn=totals.tolist()
    outcome=dict(tp=tp,fp=fp,fn=fn,iou=tp/(tp+fp+fn),precision=tp/(tp+fp),recall=tp/(tp+fn))
    if details:outcome.update(recall_within_1px=one[0]/one[2],precision_within_1px=one[1]/one[3])
    return outcome


def fit(ds):
    p=[0,1,-.5,.5]
    best=evaluate(ds,p)['iou']
    for step_t,step_n in [(0.025,.08),(.0125,.04),(.005,.02),(.002,.01)]:
        for turn in range(4):
            changed=False
            for j in range(4):
                v=p.copy()
                for step in (-2,-1,1,2):
                    trial=p.copy();trial[j]+=step*(step_t if j<2 else step_n)
                    score=evaluate(ds,trial)['iou']
                    if score>best:
                        v=trial;best=score;changed=True
                p=v
            if not changed:break
    return p


def registration(seat):
    file=OLD/'首次五路预警像素'/f't1506_fan_{RID}_p{seat}.png'
    img=np.asarray(Image.open(file).convert('RGB'),int)
    h,w=img.shape[:2];mask=np.max(abs(img-[255,158,44]),2)<=3
    train=[]
    for line in (OLD/RID/f'lua_player0{seat}_test_account{seat}.log').open('rb'):
        if b' event=OVERLAP_FAN_PIXELS ' not in line:continue
        f=dict(re.findall(rb'\b(\w+)=([^\s]+)',line))
        for seg in f[b'points'].split(b'|')[:3:2]:
            x,y,u,v=map(float,seg.split(b','))
            for t in np.linspace(.15,.8,135):
                xx=(x+(u-x)*t)*w/int(f[b'width']);yy=h-(y+(v-y)*t)*h/int(f[b'height'])
                if w*.18<xx<w*.82 and h*.2<yy<h*.90:train.append((xx,yy))
    pp=np.asarray(train);scores=[]
    for dy in range(-12,13):
        for dx in range(-12,13):
            x,y=(pp+[dx,dy]).astype(int).T
            scores.append((int(mask[y,x].sum()),-abs(dx)-abs(dy),dx,dy))
    best=max(scores)
    return (best[2],best[3])


def main(dest):
    data=[prep(i) for i in range(1,5)]
    shifts=[registration(i) for i in range(1,5)]
    registered=[prep(i,shifts[i-1]) for i in range(1,5)]
    param=fit(registered[:2])
    out=dict(run=RID,screen_input='Native OVERLAP_FAN_PIXELS per-lane endpoints; four separate 1280x720 screenshots',
             params_start_end_normalmin_normalmax=param,nominal=[evaluate([d],[0,1,-.5,.5]) for d in data],
             calibrated=[evaluate([d],param) for d in data],registration_per_seat_px=shifts,
             calibrated_after_registration=[evaluate([d],param,True) for d in registered],
             training_seats=[1,2],independent_seats=[3,4])
    dest.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(param, 'nominal', [round(v['iou'],3) for v in out['nominal']],'calibrated',[round(v['iou'],3) for v in out['calibrated']])


if __name__=='__main__':main(Path(sys.argv[1]))

