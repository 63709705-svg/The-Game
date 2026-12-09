"""Locate the pale core and copper rim of each missile in the two unmodified local flight screenshots."""
import argparse
import json
import math
from pathlib import Path
from PIL import Image

CORE=(255,227,119)
RIM=(149,53,13)


def close(pixel,rgb):
    return max(abs(a-b) for a,b in zip(pixel,rgb))<=20


def near_marker(im,px,py):
    area=28
    xlo,xhi=max(0,math.floor(px)-area),min(im.width,math.ceil(px)+area+1)
    ylo,yhi=max(0,math.floor(py)-area),min(im.height,math.ceil(py)+area+1)
    active={(x,y) for x in range(xlo,xhi) for y in range(ylo,yhi) if close(im.getpixel((x,y)),CORE)}
    found=[]
    while active:
        origin=active.pop()
        parts=[origin]
        i=0
        while i<len(parts):
            x,y=parts[i];i+=1
            for dx,dy in [(0,1),(0,-1),(1,0),(-1,0)]:
                pos=(x+dx,y+dy)
                if pos in active:
                    active.remove(pos);parts.append(pos)
        if not 9<=len(parts)<=100: continue
        x0,x1=min(x for x,y in parts),max(x for x,y in parts)
        y0,y1=min(y for x,y in parts),max(y for x,y in parts)
        if not(3<=x1-x0<=15 and 3<=y1-y0<=15): continue
        rim=sum(close(im.getpixel((x,y)),RIM) for x in range(max(0,x0-4),min(im.width,x1+5))
            for y in range(max(0,y0-4),min(im.height,y1+5)))
        if rim<7: continue
        rx=sum(x for x,y in parts)/len(parts)
        ry=sum(y for x,y in parts)/len(parts)
        found.append({'rendered_xy':[round(rx,2),round(ry,2)],'core_pixels':len(parts),'rim_pixels_near_core':rim,
            'distance_to_projected_px':round(math.hypot(rx-px,ry-py),2)})
    return min(found,key=lambda q:q['distance_to_projected_px'],default=None)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('room',type=Path)
    args=p.parse_args()
    packet=json.loads((args.room/'双端独立复算.json').read_bytes())
    frames={}
    for rec in packet['projections']:
        if rec['mark'] not in ('fan_fire','fan_air_late'):continue
        file,=args.room.glob('*_p'+rec['seat']+'_'+rec['mark']+'.png')
        with Image.open(file) as source:
            im=source.convert('RGB')
        x,y,_,_=map(float,rec['points'].split('|')[0].split(','))
        projected=[round(x*im.width/int(rec['width']),2),round(im.height-y*im.height/int(rec['height']),2)]
        candidate=near_marker(im,*projected)
        frames.setdefault(file.name,{})[rec['key']]={'tick':int(rec['tick']),'world_xy':[float(rec['x']),float(rec['y'])],
            'projected_xy':projected,'marker':candidate}
    assert len(frames)==4 and all(len(p)==3 for p in frames.values())
    print(json.dumps({'rgb_core':CORE,'rgb_rim':RIM,'samples':12,'matched':sum(
        item['marker'] is not None for frame in frames.values() for item in frame.values()),'frames':frames},indent=2))


if __name__=='__main__':main()

