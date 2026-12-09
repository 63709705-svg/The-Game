"""Write the native terrain and navigation in a separate staging directory."""
from array import array
from collections import defaultdict
import hashlib
import io
import itertools
import json
import math
from pathlib import Path
import pickle
import struct
import zlib

from PIL import Image
from mifa_ground_recipe import MATERIALS, RECIPE_VERSION, surfaces
from rebuild_mp001 import landmarks, layout
from y3_scene_pack import compressed, decompress, pack_scene, sections


SIZE = 128
EXTERIOR_RECIPE = 1
# Sampled from the four official diffuse atlases; minimap uses one colour per cell.
MINIMAP_RGB = {2:(47,50,55), 72:(45,56,35), 172:(56,55,55), 157:(80,77,73)}


def decode_layers(raw):
    n,m=struct.unpack_from('<ii',raw)
    if n!=m or n not in (64,SIZE):
        raise ValueError("Unsupported MP_001 terrain dimensions")
    vertices,pixels=(n+1)**2,(4*n)**2
    words = [value for value,count in struct.iter_unpack('<IB',raw[21+10*vertices:])
             for _ in range(count)]
    if len(words)!=vertices+3*pixels:
        raise ValueError("Unsupported Y3 terrain layer sizes")
    return (words[:vertices],words[vertices:vertices+pixels],
            words[vertices+pixels:vertices+2*pixels],words[-pixels:])


def encoded_layers(layers):
    source = itertools.chain.from_iterable(layers)
    result = bytearray()
    for value,group in itertools.groupby(source):
        count = sum(1 for _ in group)
        while count:
            step = min(255,count)
            result.extend(struct.pack('<IB',value,step))
            count -= step
    return bytes(result)


def corners(x,y,width):
    i,j = int(x),int(y)
    dx,dy = x-i,y-j
    p = j*width+i
    return ((p,(1-dx)*(1-dy)), (p+1,dx*(1-dy)), (p+width,(1-dx)*dy), (p+width+1,dx*dy))


def navigation_heights(heights):
    # Y3 stores navigation in x-major order, on subcell centres, in decimetres.
    width=math.isqrt(len(heights))
    return [400+int(sum(heights[p]*factor for p,factor in
                        corners((x+.5)/4,(y+.5)/4,width))/10)
            for x in range((width-1)*4) for y in range((width-1)*4)]


def blend_layers(cover):
    weights,indices = [],[]
    width=math.isqrt(len(cover))
    for y in range((width-1)*4):
        for x in range((width-1)*4):
            contributions = defaultdict(float)
            for p,amount in corners(x/4,y/4,width):
                if amount:
                    contributions[cover[p]] += amount
            # The native terrain stores per-pixel material slot indices next to
            # the packed byte weights. Use the strongest two to match its brushes.
            pair = sorted(sorted(contributions,key=lambda slot:(-contributions[slot],slot))[:2])
            if len(pair)==1:
                weights.append(255)
                indices.append(pair[0])
            else:
                a,b = pair
                w = round(255*contributions[a]/(contributions[a]+contributions[b]))
                weights.append(w | ((255-w)<<8))
                indices.append(a | (b<<8))
    return weights,indices


def exterior_ground(x,y):
    """Continue the scree shoulder in grass-earth clearings with shallow rises."""
    distance=max(abs(x),abs(y))-64
    field=(math.sin(x/9+y/14)+.72*math.cos(y/7-x/17)+.34*math.sin((x-y)/4))
    # The same scree slot crosses the former edge before gradually mixing to moss.
    material=172 if distance<1.5 or field<.55-min(distance,17)*.085 else 72
    if distance>8 and field<-1.05:
        material=2
    height=round(min(1,max(0,(distance-3)/24))*(17+14*math.sin(x/12+y/17)+3*math.cos(y/7)))
    return material,height


def whole_ground(core,size):
    for j in range(size+1):
        for i in range(size+1):
            a,b=i-size//2,j-size//2
            if abs(a)<=32 and abs(b)<=32:
                _,_,material,height=core[(b+32)*65+a+32]
            else:
                material,height=exterior_ground(2*a,2*b)
            yield i,j,material,height


def write_stage(project, stage, terrain_project=None):
    src = (terrain_project or project)/'maps/EntryMap'
    dest = stage/'maps/EntryMap'
    if src.resolve()==dest.resolve():
        raise ValueError("Use a separate staging directory")
    dest.mkdir(parents=True,exist_ok=True)
    gmp, = src.glob('*.gmp')
    original = gmp.read_bytes()
    blocks = sections(original)
    terrain = decompress(blocks[0xc][0])
    nav = decompress(blocks[3][0])
    if terrain!=(src/'terrain.json').read_bytes() or nav!=zlib.decompress((src/'navimap.data').read_bytes()):
        raise ValueError("Source scene disagrees with terrain or navigation sidecar")
    old_size, = struct.unpack_from('<i',terrain)
    old_pixels=(4*old_size)**2
    old_heights,old_other,_,_ = decode_layers(terrain)
    if (len(nav)!=96+6*old_pixels or any(old_other) or
            tuple(navigation_heights(old_heights))!=struct.unpack_from(f'<{old_pixels}h',nav,96)
            or any(nav[96+old_pixels*2:])):
        raise ValueError("Unsupported Y3 navigation elevation grid")
    bounds,thickness,rocks,half_width,roads = layout(project)
    boundary,_ = landmarks(project)
    wanted = surfaces(rocks,half_width,roads,boundary)
    slots = pickle.loads(decompress(blocks[0x5d][0]))
    if slots!=pickle.loads(zlib.decompress((src/'texture.json').read_bytes())):
        raise ValueError("Source scene disagrees with terrain palette")
    slots.extend(material for material in MATERIALS.values() if material not in slots)
    if len(slots)>32:
        raise ValueError("Y3 terrain palette exceeds 32 slots")
    vertices,pixels=(SIZE+1)**2,(4*SIZE)**2
    prefix=bytearray(terrain[:21])
    struct.pack_into('<ii',prefix,0,SIZE,SIZE)
    if struct.unpack_from('<I',terrain,13)[0]!=12*((old_size+1)**2+old_pixels):
        raise ValueError("Unsupported logical terrain size")
    struct.pack_into('<I',prefix,13,12*(vertices+pixels))
    cover,heights=[],[]
    for i,j,material,height in whole_ground(wanted,SIZE):
        a,b=i-SIZE//2,j-SIZE//2
        # Preserve editor vertex flags and rotation of each original tile.
        # For new cells tile the native variation already present in the core.
        ax=a if -32<=a<=32 else (a+32)%64-32
        by=b if -32<=b<=32 else (b+32)%64-32
        old_index=(by+old_size//2)*(old_size+1)+ax+old_size//2
        rec=bytearray(terrain[21+10*old_index:31+10*old_index])
        rec[1]=slots.index(material)
        prefix.extend(rec)
        cover.append(rec[1])
        heights.append(int(height))
    layers = (heights,[0]*pixels,*blend_layers(cover))
    new_terrain = bytes(prefix)+encoded_layers(layers)
    if decode_layers(new_terrain)!=layers:
        raise ValueError("Terrain layer read-back failed")
    nav_header=bytearray(nav[:96])
    struct.pack_into('<7i',nav_header,8,-SIZE*10,-SIZE*10,SIZE*10,SIZE*10,5,SIZE*4,SIZE*4)
    nav=bytes(nav_header)+struct.pack(f'<{pixels}h',*navigation_heights(heights))+bytes(4*pixels)
    palette = pickle.dumps(slots,protocol=5)
    image = Image.new('RGBA',(SIZE*3,SIZE*3))
    image.putdata([(*MINIMAP_RGB[slots[cover[int(x/3+.5)+(SIZE+1)*int(y/3+.5)]]],255)
                   for y in range(SIZE*3) for x in range(SIZE*3)])
    png = io.BytesIO()
    image.save(png,format='PNG')
    sidecars = {'terrain.json':new_terrain,'navimap.data':zlib.compress(nav),
                'texture.json':zlib.compress(palette),'minimapimage.png':png.getvalue()}
    for key,blob in {0x3:compressed(bytes(nav)),0xc:compressed(new_terrain),
                     0x5d:compressed(palette),0x1f:png.getvalue()}.items():
        blocks[key]=[blob]
    scene = pack_scene(original,blocks)
    if sections(scene)!=blocks:
        raise ValueError("Native scene failed section verification")
    old_grid=pickle.loads(zlib.decompress((src/'grid.data').read_bytes()))
    if old_grid.typecode!='i' or len(old_grid)!=old_pixels or any(old_grid):
        raise ValueError("Unsupported non-empty editor pathing grid")
    sidecars['grid.data']=zlib.compress(pickle.dumps(array('i',[0])*pixels,protocol=5))
    for name in ('terrainedit.json','foliage.json'):
        sidecars[name]=(src/name).read_bytes()
    for name,blob in {**sidecars,gmp.name:scene}.items():
        (dest/name).write_bytes(blob)
    receipt = {'blend_recipe_version':RECIPE_VERSION,'exterior_recipe_version':EXTERIOR_RECIPE,
               'terrain_cells':SIZE,'materials':MATERIALS,
               'recipe_sha256':hashlib.sha256(json.dumps(wanted).encode('ascii')).hexdigest(),
               'terrain_sha256':hashlib.sha256(new_terrain).hexdigest()}
    output = stage/'playtest_assets/mp_001/terrain_paint.json'
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf8')
    print(f"{dest}: {vertices} cover/height vertices, {pixels} blends and {pixels} navigation heights verified.")
