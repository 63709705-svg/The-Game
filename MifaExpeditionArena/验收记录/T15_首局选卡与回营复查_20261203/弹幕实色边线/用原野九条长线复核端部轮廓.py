"""Estimate the ground-plane projection from nine straight real tracks and hold the start caps out for evaluation."""
from pathlib import Path
import json
import math
import sys
import numpy as np
from PIL import Image,ImageFilter


HERE=Path(__file__).resolve().parent
def project(H,pt):
    q=H@np.r_[pt,1.0];return np.array([650,245])+100*q[:2]/q[2]


def model(data,geom):
    normals=[];world=[];sign=-1
    # The screen camera is looking toward positive world x; mirrored y assignments are equivalent under reflection.
    for i,g in enumerate(geom):
        u=np.array([g['dx'],g['dy']]);n=np.array([-u[1],u[0]])
        for lane,j in enumerate([1,0,2]):
            z=data['lines'][3*i+j];m=z['dx_per_y'];intercept=z['x_at_y462']-m*462
            line=np.array([1,-m,(650-m*245-intercept)/100])
            # one unit is the native 47 cm radius
            offset=[0,sign,-sign][lane]*n
            for pt in (offset,offset+10*u):
                normals.append(np.outer(line,np.r_[pt,1]).ravel())
            world.append((line,u,offset))
    _,_,vh=np.linalg.svd(normals,full_matrices=False)
    H=vh[-1].reshape(3,3);H/=H[2,2]
    mid=project(H,[0,0]);far=project(H,[-5,0])
    if far[1]<mid[1]:
        # Reversing all side labels changes the sign of range; preserve line equations and select the physical ray.
        H[:,0:2]*=-1
    residual=[]
    for z in data['lines']:
        pass
    edges=[]
    for g in geom:
        u=np.array([g['dx'],g['dy']]);n=np.array([-u[1],u[0]])
        x=np.zeros(2);end=u*g['span']/g['radius']
        world_edges=[(x,end,2),(x+n,end+n,4),(x-n,end-n,4)]
        ang=math.atan2(u[1],u[0])
        for center,start in ((x,ang+math.pi/2),(end,ang-math.pi/2)):
            points=[center+np.array([math.cos(start+k*math.pi/4),math.sin(start+k*math.pi/4)]) for k in range(5)]
            world_edges.extend((a,b,3) for a,b in zip(points,points[1:]))
        for a,b,th in world_edges:
            edges.append((project(H,a),project(H,b),th))
    return H,edges


def build(edges,params):
    h,w=695,1280
    overall=np.zeros((h,w),bool);caps=np.zeros_like(overall)
    for i,(a,b,th) in enumerate(edges):
        v=b-a;l=np.linalg.norm(v);uv=v/l;n=np.array([-uv[1],uv[0]])
        thick=th*h/1080
        mi=np.maximum(np.floor(np.minimum(a,b)-l*.22-6).astype(int),[0,0])
        mx=np.minimum(np.ceil(np.maximum(a,b)+l*.22+6).astype(int),[w-1,h-1])
        if np.any(mi>mx):continue
        yy,xx=np.mgrid[mi[1]:mx[1]+1,mi[0]:mx[0]+1];dx,dy=xx+.5-a[0],yy+.5-a[1]
        along=(dx*uv[0]+dy*uv[1])/l;o=(dx*n[0]+dy*n[1])/thick
        a0,a1,b0,b1=params
        shape=(along>=a0)&(along<=a1)&(o>=b0)&(o<=b1)
        overall[yy,xx]|=shape
        if i%11>=3:caps[yy,xx]|=shape
    return overall,caps


def metric(pred,gold,roi):
    a=pred&roi;b=gold&roi
    if not a.any() or not b.any():return {}
    def dilation(m):return np.asarray(Image.fromarray(m.astype(np.uint8)).filter(ImageFilter.MaxFilter(3)),bool)
    return dict(native_core=int(b.sum()),rectangle_pixels=int(a.sum()),iou=float((a&b).sum()/(a|b).sum()),
                native_within_one_px=float((b&dilation(a)).sum()/b.sum()),
                rectangle_within_one_px=float((a&dilation(b)).sum()/a.sum()))


def main(dest):
    dataset=json.loads((HERE/'六张原图橙线的宽度及软边.json').read_text('utf-8'))
    native_fit=json.loads((HERE/'四席原投影与矩形墨迹.json').read_text('utf-8'))
    all_rooms={}
    for room,shots in dataset.items():
        geo=json.loads((HERE.parent/room/'首领边界原生回执.json').read_text('utf-8'))['shots']['barrage']['geom']
        group={}
        for sample,z in shots.items():
            im=np.asarray(Image.open(HERE.parent/room/z['file']).convert('RGB'),int)
            gold=np.max(abs(im-[255,158,44]),axis=2)<=3;h,w=gold.shape;yy,xx=np.ogrid[:h,:w]
            H,edges=model(z,geo)
            cum={}
            for label,params in [('nominal',[0,1,-.5,.5]),('calibrated',native_fit['params_start_end_normalmin_normalmax'])]:
                rect,cap=build(edges,params)
                cum[label]=dict(center=metric(rect,gold,(xx>350)&(xx<940)&(yy>390)&(yy<540)),
                    heldout_origin_and_caps=metric(rect,gold,(xx>580)&(xx<730)&(yy>211)&(yy<305)))
            group[sample]=dict(homography=H.tolist(),origin_screen=project(H,[0,0]).tolist(),metrics=cum)
        all_rooms[room]=group
    dest.write_text(json.dumps(all_rooms,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for s,k in all_rooms.items():
        q=k['barrage']; print(s[:4],q['origin_screen'],q['metrics'])


if __name__=='__main__': main(Path(sys.argv[1]))

