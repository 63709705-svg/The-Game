"""Bake the separate MP_002 native scene overlay from its production collision and environment layout."""
import copy
import io
import json
import math
from pathlib import Path
import pickle
import re
import struct
import sys
import zlib
from PIL import Image, ImageDraw

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from mifa_ground_native import encoded_layers, navigation_heights
from mifa_ground_recipe import segment_distance
from rebuild_mp001 import as_native
from verify_map_layout import table, named_values, pairs
from y3_scene_pack import compressed, decompress, object_section, pack_scene, sections


def read_plan(text):
    def zones(name):
        return [dict(id=re.search(r"id='(\w+)'",r)[1],**named_values(r)) for r in re.findall(r'\{([^{}]+)\}',table(text,name))]
    ring=pairs(table(text,'boundary'))
    roads=[pairs(r) for r in re.findall(r'\{\s*\{.*?\}\s*\}',table(text,'roads'),re.S)]
    return ring,roads,zones('obstacles'),zones('ice'),zones('thorns'),zones('springs')


def build():
    scene=HERE.parent/'maps/EntryMap'
    dest=HERE/'mp_002_scene'
    dest.mkdir(exist_ok=True)
    ring,roads,rocks,ice,thorns,springs=read_plan((scene/'script/mifa_frost_layout.lua').read_text(encoding='utf8'))
    gmp,=scene.glob('*.gmp')
    original=gmp.read_bytes()
    blocks=sections(original)
    terrain=decompress(blocks[0xc][0])
    size,=struct.unpack_from('<i',terrain)
    width=size*4
    pixels=width**2
    pal=pickle.loads(decompress(blocks[0x5d][0]))
    # Existing playable offline resource bundles contain these distinct native ground materials.
    materials={'pavement':157,'stone':172,'ice':231,'snow':2,'thorns':228,'spring':230}
    slots={k:pal.index(v) for k,v in materials.items()}
    colors={'pavement':(129,147,160),'stone':(79,98,118),'ice':(111,203,228),
            'snow':(186,202,214),'thorns':(114,90,124),'spring':(118,185,175)}
    # Draw at native 50 cm splat resolution. Preview and native data use this same map.
    field=Image.new('L',(width,width),slots['snow'])
    draw=ImageDraw.Draw(field)
    def px(x,y):return (round(x/50+width/2),round(y/50+width/2))
    def ellipse(z,rx,ry,key):
        draw.ellipse([px(z['x']-rx,z['y']-ry),px(z['x']+rx,z['y']+ry)],fill=slots[key])
    draw.polygon([px(*v) for v in ring],fill=slots['stone'])
    for road in roads:
        draw.line([px(*v) for v in road],fill=slots['pavement'],width=10,joint='curve')
    for x,y in ((-2600,-2350),(200,-3200),(-3000,1300),(3150,2500),(2100,-2200)):
        ellipse(dict(x=x,y=y),350,220,'snow')
    for z in ice:ellipse(z,z['rx'],z['ry'],'ice')
    for z in thorns:ellipse(z,z['radius'],z['radius'],'thorns')
    for z in springs:ellipse(z,z['radius'],z['radius'],'spring')
    ids=field.tobytes()
    prefix=bytearray(terrain[:21+(size+1)**2*10])
    for j in range(size+1):
        for i in range(size+1):
            prefix[22+(j*(size+1)+i)*10]=ids[min(width-1,j*4)*width+min(width-1,i*4)]
    flat=[0]*(size+1)**2
    raw=bytes(prefix)+encoded_layers((flat,[0]*pixels,[255]*pixels,ids))
    nav=decompress(blocks[3][0])
    ground=bytes(nav[:96])+struct.pack(f'<{pixels}h',*navigation_heights(flat))+bytes(4*pixels)
    props=pickle.loads(zlib.decompress((scene/'resourceobjectdata.data').read_bytes()))
    prev=props['resource_object'][16777216]
    proto=next(p for p in prev if p['entity_id']==100491)
    out=[]
    def place(name,model,x,y,height,scale,yaw=0):
        p=copy.deepcopy(proto)
        p.update(id=1001+len(out),name=name,entity_id=model,pos=(x/100,height/100,y/100),scale=scale,yaw=yaw)
        out.append(p)
    for i,(a,b) in enumerate(zip(ring,ring[1:]+ring[:1])):
        dx,dy=b[0]-a[0],b[1]-a[1]
        length=math.hypot(dx,dy);count=math.ceil(length/420)
        for j in range(count):
            f=(j+.5)/count
            place(f'荒庭矮垣 {i+1}.{j+1}',100491,a[0]+dx*f,a[1]+dy*f,0,(length/count/495.83,.48,.55),math.atan2(dy,dx))
    for i,z in enumerate(rocks):
        r=z['radius']/100
        if z['id'] in ('sunken_ice','crypt_sill','gallery_ridge'):
            model,scale=40116,(r/1.14,.85*r/1.08,r/1.57)
        else:model,scale=100477,(r/.55,1.25*r/1.04,r/.46)
        place('凝光碑廊 '+z['id'],model,z['x'],z['y'],0,scale,i*math.pi/4)
    for z in springs:
        # Low stones encircle the native release radius without creating invisible blockers.
        for j in range(12):
            phi=j*math.tau/12
            place('硫息泉石环 '+z['id']+'.'+str(j+1),40116,z['x']+z['radius']*math.cos(phi),
                  z['y']+z['radius']*math.sin(phi),-8,(.18,.24,.25),phi)
    for z in ice:
        # Top is 10 cm above the flat native ground to keep distant camera depth stable.
        place('凝霜冰壳 '+z['id'],134298803,z['x'],z['y'],8,(z['rx']/100,1,z['ry']/100))
    for z in thorns:
        place('霜枝根座 '+z['id'],134298805,z['x'],z['y'],4,(1.1,.4,1.1))
    # Scatter low pale frost over plain stone; keep the coloured ice sheets, pavement and spring rims distinct.
    for row,y in enumerate(range(-4250,4251,550)):
        for col,x0 in enumerate(range(-4250,4251,550)):
            x=x0+(row%2)*225
            slot=ids[(round(y/50)+width//2)*width+round(x/50)+width//2]
            if slot not in (slots['stone'],slots['snow']):continue
            turn=row*1.73+col*.67
            place('积霜石面 '+str(row)+'.'+str(col),134298804,x,y,6,(2.7+.45*math.cos(turn),1,2.25),turn)
    # Distinct low ice ridges outside the playable court, clear of top-down sightlines.
    for i,(a,b) in enumerate(zip(ring,ring[1:]+ring[:1])):
        x,y=(a[0]+b[0])/2,(a[1]+b[1])/2
        length=math.hypot(x,y)
        for j in range(3):
            offset=650+j*730
            place('荒庭外冰脊 '+str(i+1)+'.'+str(j+1),40116,x+x/length*offset,y+y/length*offset,
                  -16,(2.5+j,1.15+.3*j,2.1+j),i*.72+j)
    props['resource_object'][16777216]=out
    mini=field.convert('P')
    palette=[0]*768
    for key,index in slots.items():palette[index*3:index*3+3]=colors[key]
    mini.putpalette(palette)
    map_img=mini.convert('RGBA').resize((size*3,size*3),Image.Resampling.LANCZOS)
    buf=io.BytesIO();map_img.save(buf,format='PNG')
    blocks[0xc]=[compressed(raw)];blocks[3]=[compressed(ground)]
    blocks[0x72]=object_section(as_native(props));blocks[0x1f]=[buf.getvalue()]
    outputs={'terrain.json':raw,'navimap.data':zlib.compress(ground),'resourceobjectdata.data':zlib.compress(pickle.dumps(props,protocol=5)),
             'minimapimage.png':buf.getvalue(),gmp.name:pack_scene(original,blocks)}
    dep=json.loads((scene/'manualdependence.json').read_bytes())
    dep['editor_model']=sorted(set(dep['editor_model'])|{134298803,134298804,134298805})
    outputs['manualdependence.json']=json.dumps(dep,indent=2).encode('utf8')
    for k,v in outputs.items():(dest/k).write_bytes(v)
    assert sections(outputs[gmp.name])==blocks
    print('MP_002 native scene',len(out),'decorations',len(ring),'wall segments',width,'x',width,'surface cells')


if __name__=='__main__':
    build()
