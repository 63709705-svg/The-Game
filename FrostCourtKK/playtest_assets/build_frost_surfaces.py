"""Build the court's reusable low ice, frost and thorn meshes from native Y3 static-model templates."""
import base64
import copy
import json
import math
from pathlib import Path
import random
import struct
import uuid
import xml.etree.ElementTree as ET

PROJECT=Path(__file__).resolve().parents[1]
REPO=PROJECT/'custom/CustomImportRepo.local'
KEYS={'FrostPool':134298803,'FrostDrift':134298804,'FrostThorn':134298805}
COLORS=[(64,101,124),(86,142,171),(103,162,184),(124,183,197),(151,197,206),(184,214,221),
        (202,224,227),(217,233,235),(111,139,152),(140,161,172),(155,175,184),(175,192,199),
        (76,78,98),(104,98,123),(126,143,158),(182,204,213)]


def guid(kind):
    return str(uuid.uuid5(uuid.NAMESPACE_URL,'mifa/mp002/'+kind))


def xml(path,root):
    ET.indent(root,space='\t')
    ET.ElementTree(root).write(path,encoding='utf-8',xml_declaration=True)


def bake():
    repo_file=REPO/'resource.repository'
    catalog=ET.fromstring(repo_file.read_bytes())
    items=catalog.find('.//Items')
    templates={k:next(x for x in (REPO/k).rglob('resource.xml') if not ET.parse(x.with_name('resource.meta')).findtext('Name','').startswith('Frost'))
               for k in ('Material','Mesh','Model')}
    created={}
    def asset(kind,name,key,deps=()):
        mark=guid(name+kind)
        folder=REPO/kind/mark[:2]/('{'+mark+'}')
        folder.mkdir(parents=True,exist_ok=True)
        item=ET.Element('Item')
        for tag,value in [('Type',kind),('Flags','256' if kind=='Texture' else '0'),('GUID',mark),
                ('Package','custom_model/'+str(key)),('Class','Texture2D' if kind=='Texture' else kind),
                *(('Deps',dep) for dep in deps),('Name',name)]:
            ET.SubElement(item,tag).text=value
        ann=ET.SubElement(item,'Annotation');ET.SubElement(ann,'SourcePath');ET.SubElement(ann,'CreationTime').text='0'
        xml(folder/'resource.meta',item)
        for old in list(items):
            if old.findtext('GUID')==mark:items.remove(old)
        items.append(item)
        created[mark]=item
        return mark,folder
    tex,folder=asset('Texture','FrostCourtPalette',KEYS['FrostPool'])
    # The original native 16x16 single-mip RGBA template has an LZ4 payload.
    seed=next((REPO/'Texture/9f').rglob('texture')).read_bytes()
    rgba=bytes(v for _ in range(16) for rgb in COLORS for v in (*rgb,255))
    rest=len(rgba)-15
    payload=bytes([240])+bytes([255])*(rest//255)+bytes([rest%255])+rgba
    blob=bytearray(seed[:64]+payload)
    struct.pack_into('<I',blob,32,len(blob)-32);struct.pack_into('<I',blob,40,len(blob)-40)
    (folder/'texture').write_bytes(blob)
    mat=ET.parse(templates['Material']).getroot()
    shader=mat.find('.//LayerName').text
    # All three meshes share the original opaque, terrain-lit palette.
    material,folder=asset('Material','FrostCourtStone',KEYS['FrostPool'],[shader,tex])
    mat.find('.//Parameters/Element/Value').text=tex
    xml(folder/'resource.xml',mat)

    for name,key in KEYS.items():
        rng=random.Random(key)
        vertices=[];indices=[]
        def face(points,color):
            first=len(vertices)
            for x,z,h in points:vertices.append((x,h,z,128,255,128,0,(color+.5)/16,.5))
            for i in range(1,len(points)-1):indices.extend([first,first+i,first+i+1,first+i+1,first+i,first])
        def segment(a,b,width,col,height):
            dx,dz=b[0]-a[0],b[1]-a[1];d=math.hypot(dx,dz)
            nx,nz=-dz/d*width/2,dx/d*width/2
            face([(a[0]+nx,a[1]+nz,height),(b[0]+nx,b[1]+nz,height),(b[0]-nx,b[1]-nz,height),(a[0]-nx,a[1]-nz,height)],col)
        if name=='FrostPool':
            # Radius one metre is scaled to the actual world ellipse by the baked instance.
            n=60
            rings=[[(math.cos(i*math.tau/n)*s,math.sin(i*math.tau/n)*s,.035) for i in range(n)] for s in (.955,1.)]
            face(rings[0],2)
            for i in range(n):face([rings[0][i],rings[1][i],rings[1][(i+1)%n],rings[0][(i+1)%n]],4+i%3)
            # Short branching fractures on a continuous, readable blue sheet.
            for j in range(9):
                a=j*math.tau/9+rng.uniform(-.16,.16)
                def at(r,t):return (r*math.cos(t),r*math.sin(t))
                p=at(.94,a);q=at(.65,a+.16);r=at(.44,a-.02);s=at(rng.uniform(.12,.32),a+.12)
                for u,v in ((p,q),(q,r),(r,s),(q,at(.54,a+.38))):
                    segment(u,v,.012,0,.041);segment(u,v,.004,6,.044)
        elif name=='FrostDrift':
            # Thin irregular deposits leave enough bare masonry to read the bypass.
            for j in range(19):
                a=rng.random()*math.tau;r=rng.random()*.84
                x,z=r*math.cos(a),r*math.sin(a);sx,sz=rng.uniform(.10,.31),rng.uniform(.06,.18)
                side=[(x+sx*math.cos(i*math.tau/9),z+sz*math.sin(i*math.tau/9),.027+j*.00035) for i in range(9)]
                face(side,rng.choice((8,9,10,11,15)))
        else:
            # Branches taper from a shared low root into pointed, frost-tipped crystals.
            for j in range(13):
                a=j*math.tau/13
                x,z=rng.uniform(.28,.75)*math.cos(a),rng.uniform(.28,.75)*math.sin(a)
                h=rng.uniform(.26,.70);w=.055
                foot=[(x+w*math.cos(k*math.pi/2),z+w*math.sin(k*math.pi/2),.02) for k in range(4)]
                tip=(x*1.25,z*1.25,h)
                for k in range(4):face([foot[k],foot[(k+1)%4],tip],12+(k%4))
        mesh_id,folder=asset('Mesh',name+'Mesh',key)
        data=struct.pack('<'+'H'*len(indices),*indices)+b''.join(struct.pack('<3f4B2f',*v) for v in vertices)
        (folder/'resource.data').write_bytes(data)
        mesh=ET.parse(templates['Mesh']).getroot();ent=mesh.find('.//Entity')
        ent.find('VertexFormat/Element[@index="2"]').text='None'
        for tag,v in [('VertexCount',len(vertices)),('IndexCount',len(indices)),('Streams/Element[@index="0"]/StreamSize',len(vertices)*24),
                ('Streams/Element[@index="2"]/StreamSize',0),('Indices/StreamSize',len(indices)*2),
                ('Groups/Element/IndicesCount',len(indices)),('Groups/Element/VerticesCount',len(vertices))]:
            node=ent.find(tag)
            node.text=str(v)
        lo=[min(v[k] for v in vertices) for k in range(3)]
        hi=[max(v[k] for v in vertices) for k in range(3)]
        center=[(a+b)/2 for a,b in zip(lo,hi)];extent=[(b-a)/2 for a,b in zip(lo,hi)]
        for tag,values in [('BoundingBox',lo+hi),('BoundingVolume',center+extent+[math.sqrt(sum(v*v for v in extent))])]:
            for node in mesh.iter(tag):
                node.set('rawdata',base64.b64encode(struct.pack('<'+'f'*len(values),*values)).decode())
                node.text='('+','.join(f'{v:.8f}' for v in values)+')'
        xml(folder/'resource.xml',mesh)
        model_id,folder=asset('Model',name,key,[mesh_id,material])
        model=ET.parse(templates['Model']).getroot();model.find('.//BoundBox').text=mesh.find('.//BoundingBox').text
        model.find('.//NumVertices').text=str(len(vertices));model.find('.//NumFaces').text=str(len(indices)//3)
        xml(folder/'resource.xml',model)
        base=json.loads((PROJECT/'editor_table/editormodel/134234338.json').read_bytes())
        base.update(key=key,model_id=key,name=name,res_name=name,uid=key,describe=name)
        for category,obj in [('editormodel',base),('resmodel',dict(default_editor_id=key,describe=name,key=key,name=name,uid='res_model_'+str(key))),
                ('model',dict(custom=True,name=name,model_id=key,box={'__tuple__':True,'items':lo+hi},
                        meshes={'__tuple__':True,'items':['custom_model/'+str(key)+'/'+name]},physics_meshes=[],anims={},graph_info={}))]:
            (PROJECT/'editor_table'/category/(str(key)+'.json')).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    # Preserve all original formatting and the untouched repository entries.
    original=repo_file.read_bytes()
    new=original
    existing={i.findtext('GUID') for i in ET.fromstring(original).findall('.//Items/Item')}
    for mark,item in created.items():
        if mark not in existing:new=new.replace(b'</Items>',ET.tostring(item,encoding='utf-8')+b'\n</Items>',1)
    if new!=original:repo_file.write_bytes(new)


if __name__=='__main__':bake()
