"""Create an isolated Y3 model probe from the project's native mesh and material formats."""
import argparse
import base64
import json
import math
import struct
import tempfile
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path


parser = argparse.ArgumentParser()
parser.add_argument('--carrier', choices=('model','deco','prop'), default='model')
parser.add_argument('--calibrated', action='store_true')
parser.add_argument('--composite', action='store_true',
                    help='Build the calibrated decoration beneath the complete, live-projected HUD.')
options=parser.parse_args()
carrier=options.carrier
if options.composite and (carrier!='deco' or not options.calibrated):
    parser.error('--composite requires --carrier deco --calibrated')
project = Path(__file__).resolve().parents[2]
out = Path(tempfile.gettempdir()) / {'model':'MifaWorldFanMesh','deco':'MifaWorldFanDeco','prop':'MifaWorldFanProp'}[carrier]
if options.calibrated: out=out.with_name(out.name+'Calibrated')
if options.composite: out=out.with_name(out.name+'Composite')
repository = Path('custom/CustomImportRepo.local')
key = 134298761
name = 'MifaWarningFan3'
package = f'custom_model/{key}'
ids = {t: str(uuid.uuid5(uuid.NAMESPACE_URL, f'mifa/fan3/{t}')) for t in ('Model', 'Mesh', 'Texture', 'Material')}
old = {t: next((project / repository / t).rglob('resource.xml')) for t in ('Model', 'Mesh', 'Material')}
palette_seed = next((project / repository / 'Texture' / '9f').rglob('texture'))
items = []


def part(t, resource_name, deps=()):
    ident = ids[t]
    directory = out / repository / t / ident[:2] / ('{' + ident + '}')
    directory.mkdir(parents=True, exist_ok=True)
    item = ET.Element('Item')
    for tag, value in [('Type', t), ('Flags', '256' if t == 'Texture' else '0'), ('GUID', ident),
                       ('Package', package), ('Class', 'Texture2D' if t == 'Texture' else t),
                       *(('Deps', x) for x in deps), ('Name', resource_name)]:
        ET.SubElement(item, tag).text = value
    annotation = ET.SubElement(item, 'Annotation')
    ET.SubElement(annotation, 'SourcePath')
    ET.SubElement(annotation, 'CreationTime').text = '0'
    (directory / 'resource.meta').write_bytes(ET.tostring(item, encoding='utf-8'))
    items.append(item)
    return directory


def save_xml(path, element):
    ET.indent(element, space='\t')
    ET.ElementTree(element).write(path, encoding='utf-8', xml_declaration=True)


def jsonfile(rel, data):
    path = out / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


# Native 16x16 RGBA texture with one raw LZ4 literal block. The two UVs sample
# the middle of each solid half, so no texture border or glyph fading affects endpoints.
rgba = b''.join(bytes((255, 158, 44, 255) if x < 8 else (30, 22, 32, 255)) for _ in range(16) for x in range(16))
remaining = len(rgba) - 15
block = bytes([240]) + bytes([255]) * (remaining // 255) + bytes([remaining % 255]) + rgba
blob = bytearray(palette_seed.read_bytes()[:64] + block)
struct.pack_into('<I', blob, 32, len(blob) - 32)
struct.pack_into('<I', blob, 40, len(blob) - 40)
(part('Texture', name + 'Palette') / 'texture').write_bytes(blob)

material = ET.parse(old['Material']).getroot()
shader = material.find('.//LayerName').text
material.find(".//Parameters/Element/Value").text = ids['Texture']
save_xml(part('Material', name + 'Mat', [shader, ids['Texture']]) / 'resource.xml', material)

vertices, indices = [], []


def quad(points, height, orange):
    first = len(vertices)
    # Y is up in the native mesh, with the local forward along +Z.
    for sideways, forward in points:
        vertices.append((sideways / 100, height / 100, forward / 100, 128, 255, 128, 0, .25 if orange else .75, .5))
    indices.extend(first + i for i in (0, 1, 2, 0, 2, 3, 2, 1, 0, 3, 2, 0))


def lane(angle, stroke, orange):
    angle = math.radians(angle)
    dx, dz = math.sin(angle), math.cos(angle)
    nx, nz = -dz, dx

    def position(t, side):
        return (t * dx + side * nx, t * dz + side * nz)

    height = 3.2 if orange else 3
    half = stroke / 2
    quad([position(0, -half), position(1830, -half), position(1830, half), position(0, half)], height, orange)
    for side in (-47, 47):
        quad([position(0, side - half), position(1830, side - half), position(1830, side + half), position(0, side + half)], height, orange)
    for t, start in [(0, 90), (1830, -90)]:
        # The projected HUD uses four chords per semicircle. Share those
        # exact cap vertices in the layered candidate, including both tips.
        arcs = 4 if options.composite else 16
        for j in range(arcs):
            a = math.radians(start + j * 180 / arcs)
            b = math.radians(start + (j + 1) * 180 / arcs)
            ring = [(t + r * math.cos(phi), r * math.sin(phi)) for r, phi in
                    [(47-half, a), (47+half, a), (47+half, b), (47-half, b)]]
            quad([position(*point) for point in ring], height, orange)


for stroke, orange in ([(14,False),(8,True)] if options.calibrated else [(13,False),(6,True)]):
    for angle in (-24, 0, 24):
        lane(angle, stroke, orange)

mesh_dir = part('Mesh', name + 'Mesh')
data = struct.pack('<' + 'H'*len(indices), *indices)
data += b''.join(struct.pack('<3f4B2f', *v) for v in vertices)
(mesh_dir / 'resource.data').write_bytes(data)
mesh = ET.parse(old['Mesh']).getroot()
ent = mesh.find('.//Entity')
ent.find('VertexFormat/Element[@index="2"]').text = 'None'
ent.find('VertexCount').text = str(len(vertices))
ent.find('IndexCount').text = str(len(indices))
ent.find('Streams/Element[@index="0"]/StreamSize').text = str(24 * len(vertices))
ent.find('Streams/Element[@index="2"]/StreamSize').text = '0'
ent.find('Indices/StreamSize').text = str(2 * len(indices))
ent.find('Groups/Element/IndicesCount').text = str(len(indices))
ent.find('Groups/Element/VerticesCount').text = str(len(vertices))
lo = [min(v[k] for v in vertices) for k in range(3)]
hi = [max(v[k] for v in vertices) for k in range(3)]
center = [(a+b)/2 for a,b in zip(lo,hi)]
extents = [(b-a)/2 for a,b in zip(lo,hi)]
for tag, values in [('BoundingBox',lo+hi), ('BoundingVolume',center+extents+[math.sqrt(sum(x*x for x in extents))])]:
    for node in mesh.iter(tag):
        node.set('rawdata',base64.b64encode(struct.pack('<'+'f'*len(values),*values)).decode())
        node.text = '('+','.join(f'{v:.8f}' for v in values)+')'
save_xml(mesh_dir/'resource.xml', mesh)

model = ET.parse(old['Model']).getroot()
model.find('.//BoundBox').text = mesh.find('.//BoundingBox').text
model.find('.//NumVertices').text = str(len(vertices))
model.find('.//NumFaces').text = str(len(indices)//3)
save_xml(part('Model',name,[ids['Mesh'],ids['Material']])/'resource.xml',model)
repfile = repository / 'resource.repository'
original = (project/repfile).read_bytes()
extras = b'\n'.join(ET.tostring(i,encoding='utf-8') for i in items) + b'\n'
(out/repfile).write_bytes(original.replace(b'</Items>',extras+b'</Items>',1))

base = json.loads((project/'editor_table/editormodel/134234338.json').read_text(encoding='utf-8'))
base.update(key=key,model_id=key,name=name,res_name=name,uid=key,describe=name)
jsonfile(f'editor_table/editormodel/{key}.json',base)
jsonfile(f'editor_table/resmodel/{key}.json',dict(default_editor_id=key,describe=name,key=key,name=name,uid='res_model_'+str(key)))
jsonfile(f'editor_table/model/{key}.json',dict(custom=True,name=name,model_id=key,
         box={'__tuple__':True,'items':lo+hi},meshes={'__tuple__':True,'items':[package+'/'+name]},
         physics_meshes=[],anims={},graph_info={}))
deps = Path('maps/EntryMap/manualdependence.json')
manual = json.loads((project/deps).read_text(encoding='utf-8'))
manual['editor_model'].append(key)
jsonfile(deps,manual)
quads_per_lane = 11 if options.composite else 35
assert len(vertices)==4*6*quads_per_lane and len(indices)==12*6*quads_per_lane
assert len(data)==len(indices)*2+len(vertices)*24

viewpath = Path('maps/EntryMap/script/mifa_boss_attacks_view.lua')
view = (project/viewpath).read_text(encoding='utf-8')
view = view.replace('    local partial\n','    local partial\n    local fan_lanes,world_mesh={},nil\n')
view = view.replace('    function api.reveal_fan()\n','''    function api.reveal_fan()
        local lanes=fan_lanes
        fan_lanes={}
        if #lanes==3 and lanes[1].stage==1 and not omit then
            local full=true
            for _,s in ipairs(lanes) do
                if math.abs(s.span-1830)>.001 or s.radius~=47 then full=false end
            end
            if full then
                local mid=lanes[2]
                local angle=math.deg(math.atan(mid.dy,mid.dx))
                local ok,mesh=pcall(GameAPI.create_model_on_point,134298761,world.point(mid.x,mid.y).handle,angle)
                world.record('BOSS_FAN_WORLD',('group=%d model=134298761 face=%.6f native=%d result=%s')
                    :format(mid.group,angle,ok and mesh and 1 or 0,diagnostic(ok,mesh)))
                if ok and mesh then
                    world_mesh=mesh
                    for _,s in ipairs(lanes) do s.fan_world_mesh=mesh end
                    return
                end
            end
        end
''')
view = view.replace('    function api.warning(s)\n','''    function api.warning(s)
        if s.kind=='barrage' then fan_lanes[#fan_lanes+1]=s end
''')
view = view.replace('    function api.release_warning(s)\n','''    function api.release_warning(s)
        if world_mesh and s.fan_world_mesh==world_mesh then
            GameAPI.delete_model_entity(world_mesh)
            world_mesh=nil
        end
        s.fan_world_mesh=nil
''')
view = view.replace('    function api.clear_warning_pool()\n','''    function api.clear_warning_pool()
        fan_lanes={}
        if world_mesh then GameAPI.delete_model_entity(world_mesh);world_mesh=nil end
''')
assert view.count('function api.reveal_fan()')==1 and 'BOSS_FAN_WORLD' in view
if carrier=='deco':
    deco_key=201398761
    template=Path('maps/EntryMap/editor_table/editordecoration/201367371.json')
    deco=json.loads((project/template).read_text(encoding='utf-8'))
    deco.update(_ref_=deco_key,key=deco_key,uid=str(deco_key),name=name,model=key,scale=1.0,model_opacity=1.0,
                use_physics=False,enable_camera_collision=False,enable_occlusion_perspective=False,cast_shadow=False)
    for prop in ('collision_box','collision_points','collision_height'): deco[prop]={'__tuple__':True,'items':[]}
    jsonfile(template.parent/f'{deco_key}.json',deco)
    view=view.replace('pcall(GameAPI.create_model_on_point,134298761,world.point(mid.x,mid.y).handle,angle)',
                      'pcall(GameAPI.create_deco,world.point(mid.x,mid.y).handle,201398761,Fix32(angle),Fix32(0))')
    if options.calibrated: view=view.replace('201398761,Fix32(angle),','201398761,Fix32(angle-90),')
    view=view.replace('GameAPI.delete_model_entity(world_mesh)','GameAPI.delete_deco(world_mesh)')
    view=view.replace('model=134298761 face=', 'model=134298761 carrier=deco face=')
    view=view.replace('if ok and mesh then','if ok and mesh and mesh~=0 and mesh~=-1 then')
elif carrier=='prop':
    prop_key=201398762
    template=Path('maps/EntryMap/editor_table/editordestructible/201359127.json')
    prop=json.loads((project/template).read_text(encoding='utf-8'))
    prop.update(_ref_=prop_key,key=prop_key,uid=str(prop_key),name=name,model=key,body_size=1.0,model_opacity=1.0,
                passable=True,is_ability_target=False,is_attacked=False,is_collected=False,is_selected=False,
                show_on_mini_map=False,enable_occlusion_perspective=False,die_on_source_run_out=False,
                source_nums_init=0,source_nums_max=0,source_refresh_count=0)
    for field in ('collision_points_alive','collision_points_dead'):
        prop[field]={'__tuple__':True,'items':[[0,0],[1,1],[0],1.0]}
    prop['collision_box']={'__tuple__':True,'items':[[0,0]]*4}
    for field in ('alive_height_box_data','dead_height_box_data','source_item','source_player_prop','die_effect_list',
                  'effect_list','sound_event_list'):
        if isinstance(prop.get(field),dict) and 'items' in prop[field]: prop[field]['items']=[]
    jsonfile(template.parent/f'{prop_key}.json',prop)
    view=view.replace('pcall(GameAPI.create_model_on_point,134298761,world.point(mid.x,mid.y).handle,angle)',
                      'pcall(y3.destructible.create_destructible,201398762,world.point(mid.x,mid.y),angle,1,1,1,0)')
    view=view.replace('GameAPI.delete_model_entity(world_mesh)','world_mesh:remove()')
    view=view.replace('model=134298761 face=','model=134298761 carrier=prop face=')
    view=view.replace('                if ok and mesh then','''                if ok and mesh then
                    if mesh:can_be_attacked() or mesh:can_be_ability_target() or mesh:can_be_selected() or mesh:can_be_collected() then
                        mesh:remove()
                        mesh=nil
                    end
                end
                if ok and mesh then''')
dest = out/viewpath
dest.parent.mkdir(parents=True,exist_ok=True)
if options.composite:
    # Minimal additive hooks. All official drawing, taps, pooling, visibility,
    # identity layers and camera reprojection stay active for the full warning.
    view=(project/viewpath).read_text(encoding='utf-8')
    hooks=[
        ('    local partial\n',"    local partial\n    local world_fan=require('mifa_boss_fan_world').new(world)\n"),
        ('    function api.warning(s)\n',"    function api.warning(s)\n        if not omit then world_fan.stage(s) end\n"),
        ('    function api.reveal_fan()\n','    function api.reveal_fan()\n        world_fan.present()\n'),
        ('    function api.release_warning(s)\n','    function api.release_warning(s)\n        world_fan.release(s)\n'),
        ('    function api.clear_warning_pool()\n','    function api.clear_warning_pool()\n        world_fan.clear()\n'),
    ]
    for needle,replacement in hooks:
        assert view.count(needle)==1,needle
        view=view.replace(needle,replacement)
    (dest.parent/'mifa_boss_fan_world.lua').write_bytes((Path(__file__).parent/'隔离复合整扇.lua').read_bytes())
dest.write_text(view,encoding='utf-8')
print('Native mesh',key,'vertices',len(vertices),'triangles',len(indices)//3,'bounds',lo,hi,'isolated overlay',out)
