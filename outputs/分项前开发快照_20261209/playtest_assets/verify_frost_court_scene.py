"""Reconcile MP_002 gameplay, native ground, clearance and the separate archive."""
import argparse
from collections import Counter,deque
import hashlib
import json
import math
from pathlib import Path
import pickle
import re
import sys
import struct
import zlib

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from build_frost_court_scene import read_plan
from mifa_ground_native import decode_layers
from verify_map_layout import named_values,table
from y3_scene_pack import decompress,read_object,sections


def verify():
    scene=HERE.parent/'maps/EntryMap'
    dst=HERE/'mp_002_scene'
    text=(scene/'script/mifa_frost_layout.lua').read_text(encoding='utf8')
    ring,roads,rocks,ice,thorns,springs=read_plan(text)
    base,=scene.glob('*.gmp');file=dst/base.name
    original=sections(base.read_bytes());blocks=sections(file.read_bytes())
    assert original.keys()==blocks.keys()
    changed={k for k in blocks if blocks[k]!=original[k]}
    assert changed=={0x3,0xc,0x1f,0x72},changed
    ground=decompress(blocks[0xc][0])
    assert ground==(dst/'terrain.json').read_bytes()
    assert decompress(blocks[3][0])==zlib.decompress((dst/'navimap.data').read_bytes())
    assert blocks[0x1f][0]==(dst/'minimapimage.png').read_bytes()
    native=read_object(blocks[0x72])['resource_object'][16777216]
    editable=pickle.loads(zlib.decompress((dst/'resourceobjectdata.data').read_bytes()))['resource_object'][16777216]
    assert [(v['id'],v['entity_id'],v['name']) for v in editable]==[(v['id'],v['entity_id'],v['name']) for v in native]
    assert not any('原野' in p['name'] for p in native)
    assert all(any(p['name'].endswith(z['id']) and p['pos'][0]==z['x']/100 and p['pos'][2]==z['y']/100 for p in native) for z in rocks)
    palette=pickle.loads(decompress(blocks[0x5d][0]))
    heights,other,weights,splats=decode_layers(ground)
    assert max(heights)==min(heights)==max(other)==min(other)==0
    assert min(weights)==max(weights)==255
    sw=math.isqrt(len(splats))
    for zones,mat in ((ice,231),(thorns,228),(springs,230)):
        for z in zones:
            idx=(round(z['y']/50)+sw//2)*sw+round(z['x']/50)+sw//2
            assert palette[splats[idx]]==mat,z
    for z in ice:
        model=next(o for o in editable if o['name']=='凝霜冰壳 '+z['id'])
        assert model['entity_id']==134298803 and model['pos']==(z['x']/100,.08,z['y']/100)
        assert model['scale']==(z['rx']/100,1,z['ry']/100)
    edges=list(zip(ring,ring[1:]+ring[:1]))
    walkable=set()
    for y in range(-4700,4701,50):
        cuts=sorted(a[0] for a,b in edges if a[0]==b[0] and ((a[1]>y)!=(b[1]>y)))
        for lo,hi in zip(cuts[::2],cuts[1::2]):
            for x in range(lo+50,hi,50):
                # Includes 50cm hero clearance and the actual 50cm native obstacle padding.
                if any(min(a[0],b[0])-82<=x<=max(a[0],b[0])+82 and min(a[1],b[1])-82<=y<=max(a[1],b[1])+82 for a,b in edges):continue
                if any((z['x']-x)**2+(z['y']-y)**2<=(z['radius']+100)**2 for z in rocks):continue
                walkable.add((x,y))
    reached={(0,0)};q=deque(reached)
    while q:
        x,y=q.popleft()
        for p in ((x+50,y),(x-50,y),(x,y+50),(x,y-50)):
            if p in walkable and p not in reached:q.append(p);reached.add(p)
    assert reached==walkable
    centres={}
    for k,r in re.findall(r'(\w+)\s*=\s*\{([^{}]+)\}',table(text,'regions')):
        z=named_values(r);centres[k]=(z['x'],z['y'])
    for r in re.findall(r'\{([^{}]+)\}',table(text,'enemy_spawn_points')):
        z=named_values(r);centres[re.search(r"id='(\w+)'",r)[1]]=(z['x'],z['y'])
    for z in ice+thorns+springs:centres[z['id']]=(z['x'],z['y'])
    road_vertices=[p for road in roads for p in road]
    for x,y in [*centres.values(),*road_vertices]:
        assert (round(x/50)*50,round(y/50)*50) in reached,(x,y)
    # All three gameplay regions can also be bypassed while remaining on the same walkable component.
    safe={p for p in reached if not any(((p[0]-z['x'])/(z.get('rx') or z['radius']+50))**2+
            ((p[1]-z['y'])/(z.get('ry') or z['radius']+50))**2<=1 for z in ice+thorns+springs)}
    # The boss centre is 290 cm from its spring, qualifying using the 260 cm actual pulse.
    goals={'event_west','event_east','boss'}
    q=deque([(0,0)]);seen=set(q)
    while q:
        x,y=q.popleft()
        for p in ((x+50,y),(x-50,y),(x,y+50),(x,y-50)):
            if p in safe and p not in seen:q.append(p);seen.add(p)
    for k in goals:
        x,y=centres[k]
        assert min((px-x)**2+(py-y)**2 for px,py in seen)<=100**2,k
    return dict(map='MP_002',native_sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
                source_sections_changed=sorted(hex(k) for k in changed),decorations=len(native),
                wall_segments=len(ring),colliders=len(rocks),grid_cm=50,hero_radius_cm=50,
                accessible_cells=len(reached),all_walkable_cells=len(walkable),all_anchors=centres,
                road_vertices=len(road_vertices),bypass_reached=sorted(goals),
                native_material_samples={str(palette[k]):v for k,v in sorted(Counter(splats).items())})


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--out',type=Path)
    args=ap.parse_args();value=verify()
    if args.out:args.out.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')
    print('MP_002',value['accessible_cells'],'walkable cells connected;',len(value['all_anchors']),
          'anchors;',value['road_vertices'],'route vertices;',value['decorations'],'native props.')
