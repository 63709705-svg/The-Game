"""Bake the native MP_001 scene from the Lua layout and a Y3-saved terrain.

After editing script/mifa_map_layout.lua, open a copy of the project in Y3 Editor.
Run paint_mp001.py --editor-project <copy>, then run this script with --terrain-project
<copy> while the destination project is closed. Only scene-source/geometry sections
are replaced in the destination. The playtest launcher installs the native assets.
"""
import argparse
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import pickle
import re
import struct
import tempfile
import zlib

from y3_scene_pack import decompress, object_section, pack_scene, read_object, sections
from mifa_ground_recipe import MATERIALS, RECIPE_VERSION, surfaces
from mp001_perimeter import PREFIX as PERIMETER_PREFIX, perimeter_props


BOSS_SOUND_OBJECTS = (134299890, 134299891)
FEEDBACK_AUDIO = json.loads((Path(__file__).parent/"feedback_audio/manifest.json").read_bytes())
PROJECT_SOUND_OBJECTS = (*BOSS_SOUND_OBJECTS, *map(int, FEEDBACK_AUDIO["objects"]))
PROJECT_SOUND_SOURCES = {100007, 100026, *FEEDBACK_AUDIO["sound_id"]}


def boss_sound_section(folder, parts):
    """Y3 stores both editable JSON and a compiled integer-keyed sound table."""
    text = read_object(parts)
    primary = json.loads(text)
    runtime = read_object(parts[1:])
    changed = False
    for key in PROJECT_SOUND_OBJECTS:
        item = json.loads((folder/"editor_table/soundall"/f"{key}.json").read_bytes())
        if item["key"] != key:
            raise ValueError(f"Invalid project sound definition {key}")
        compiled = copy.deepcopy(item)
        compiled["tags"] = list(item["tags"]["items"])
        if primary.get(str(key)) != item or runtime.get(key) != compiled:
            primary[str(key)] = item
            runtime[key] = compiled
            changed = True
    if not changed:
        return parts
    editor = json.dumps(primary, indent=4, ensure_ascii=False)
    if isinstance(text, bytes):
        editor = editor.encode("utf8")
    return [object_section(editor)[0], object_section(runtime)[0]]


def layout(project):
    text = (project / "maps/EntryMap/script/mifa_map_layout.lua").read_text(encoding="utf8")
    def numbers(part):
        return {k: int(v) for k, v in re.findall(r"(\w+)\s*=\s*(-?\d+)", part)}
    bounds = numbers(re.search(r"\bbounds\s*=\s*{([^}]+)}", text)[1])
    thickness = int(re.search(r"\bwall_thickness\s*=\s*(\d+)", text)[1])
    half_width = int(re.search(r"\broad_half_width\s*=\s*(\d+)", text)[1])
    groups = [(name, int(x), int(y), int(r)) for name, x, y, r in re.findall(
        r"id\s*=\s*'(\w+)',\s*x\s*=\s*(-?\d+),\s*y\s*=\s*(-?\d+),\s*radius\s*=\s*(\d+)\s*}", text)]
    road_text = text.split("roads = {", 1)[1].split("regions", 1)[0]
    roads = [[(int(x), int(y)) for x, y in re.findall(r"{\s*(-?\d+),\s*(-?\d+)\s*}", line)]
             for line in re.findall(r"{\s*{.*?}\s*}", road_text, re.S)]
    if len(bounds) != 4 or not groups or not roads or len({g[0] for g in groups}) != len(groups):
        raise ValueError("Invalid layout declarations")
    return bounds, thickness, groups, half_width, roads


def landmarks(project):
    text = (project / 'maps/EntryMap/script/mifa_map_layout.lua').read_text(encoding='utf8')
    outline = text.split('boundary = {',1)[1].split('obstacles = {',1)[0]
    boundary = [(int(x),int(y)) for x,y in re.findall(r'{\s*(-?\d+),\s*(-?\d+)\s*}', outline)]
    small = [(name,int(x),int(y),int(r),kind) for name,x,y,r,kind in re.findall(
        r"id\s*=\s*'(\w+)',\s*x\s*=\s*(-?\d+),\s*y\s*=\s*(-?\d+),\s*radius\s*=\s*(\d+),\s*kind\s*=\s*'(\w+)'",text)]
    if len(boundary)<4 or len(set(boundary))!=len(boundary) or not small:
        raise ValueError('Invalid ground landmarks or wall centreline')
    return boundary,small


def prop_list(template, thickness, groups, boundary, small):
    props = []
    def place(name, model, x, y, z, scale, yaw):
        item = copy.deepcopy(template)
        item.update(id=1001 + len(props), name=name, entity_id=model, pos=(x/100, z/100, y/100),
                    scale=tuple(scale), yaw=yaw, is_whole_level_visible=True, load_type=5)
        props.append(item)
    # The model's native bounding box at its official 0.1 scale, in map metres.
    wall_length, wall_height, wall_depth = 4.9583, 1.3095, 1.1659
    for i, ((x0,y0),(x1,y1)) in enumerate(zip(boundary,boundary[1:]+boundary[:1]),1):
        if (x0==x1)==(y0==y1):
            raise ValueError(f'Wall segment {i} must have one non-zero axis')
        distance = abs(x1-x0)+abs(y1-y0)
        count = math.ceil(distance/400)
        length = distance/count
        dx,dy=(x1-x0)/distance,(y1-y0)/distance
        height = .38 if x0< -4500 and x1< -4500 else .46
        for n in range(count):
            along=(n+.5)*length
            place(f"原野折墙 {i:02}.{n+1:02}",100491,x0+dx*along,y0+dy*along,0,
                  ((length+2)/100/wall_length,height/wall_height,thickness/100/wall_depth),math.atan2(dy,dx))
    walls = len(props)
    for i in (2,6,8,15,19,23,28,32,36,41,45,48):
        x,y=boundary[i-1]
        place(f"折墙石墩 {i:02}",100477,x,y,0,(.83,1.43,.92),0)
    # Tapered moss rock / low boulder, normalized against the shipped FBX half-extents.
    specs = {40115: (1.50, 3.28, 1.03), 40116: (1.14, 1.08, 1.57)}
    for index, (name, x, y, radius) in enumerate(groups):
        yaw = ((index*137+23) % 360) * math.pi/180
        def boulder(part, model, cx, cy, cover, height, turn):
            half_x, h, half_z = specs[model]
            place(f"首图岩组 {name} {part}", model, cx, cy, 0,
                  (cover/100/half_x, height/100/h, cover/100/half_z), turn)
        if radius <= 220:
            boulder(1, 40116 if index % 3 else 40115, x, y, radius*0.90, radius*0.72, yaw)
            continue
        boulder(1, 40116, x, y, radius*0.91, radius*0.60, yaw)
        boulder(2, 40115, x+radius*0.19*math.cos(yaw), y+radius*0.19*math.sin(yaw),
                radius*0.55, radius*(1.02 if radius>=425 else 0.86), yaw+0.55)
        if radius>=360:
            boulder(3, 40116, x-radius*0.50*math.cos(yaw), y-radius*0.50*math.sin(yaw),
                    radius*0.37, radius*0.46, yaw-0.8)
    # Official FBX dimensions times the editor's native model size, in metres.
    for i,(name,x,y,radius,kind) in enumerate(small):
        r=radius/100
        yaw=math.radians((i*137+17)%360)
        if kind=='pillar':
            place(f"残柱 {name}",100477,x,y,0,(.79*r/.5478,1.64*r/1.0401,.79*r/.4611),yaw)
        elif kind=='stump':
            place(f"枯木根 {name}",40310,x,y,0,(.76*r/.7642,1.15*r/1.3071,.92*r/1.2404),yaw)
        else:
            raise ValueError(f'Unknown native landmark {kind}')
    perimeter_props(place, boundary)
    return props, walls


def as_native(value):
    if isinstance(value, tuple):
        return [*(as_native(v) for v in value), b"\x11"]
    if isinstance(value, list):
        return [as_native(v) for v in value]
    if isinstance(value, dict):
        return {k:as_native(v) for k,v in value.items()}
    return value


def replace(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(data)
        temporary = Path(temp.name)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def bake(project, terrain_project):
    folder = project / "maps/EntryMap"
    terrain = terrain_project / "maps/EntryMap"
    gmp, = folder.glob("*.gmp")
    terrain_gmp, = terrain.glob("*.gmp")
    original = gmp.read_bytes()
    current = sections(original)
    generated = sections(terrain_gmp.read_bytes())
    source = pickle.loads(zlib.decompress((folder/"resourceobjectdata.data").read_bytes()))
    existing = source["resource_object"][16777216]
    template = next(v for v in existing if v["entity_id"]==100491)
    bounds, thickness, groups, half_width, roads = layout(project)
    boundary,small = landmarks(project)
    props, walls = prop_list(template, thickness, groups, boundary, small)
    generated_names = ("首图石栏","首图岩组 ","原野折墙 ","折墙石墩 ","残柱 ","枯木根 ",PERIMETER_PREFIX)
    preserved = [v for v in existing if not v["name"].startswith(generated_names)]
    reserved = {v["id"] for v in preserved}
    next_id = 1001
    for prop in props:
        while next_id in reserved:
            next_id += 1
        prop["id"] = next_id
        next_id += 1
    scene_props = preserved + props
    source["resource_object"][16777216] = scene_props
    geometry = current.copy()
    geometry[0x72] = object_section(as_native(source))
    # Native editor writes the height field, pathing data and minimap together.
    for key in (0x3, 0xc, 0x1f, 0x5d):
        geometry[key] = generated[key]
    for key in (0x5e, 0x57):
        if key in generated:
            geometry[key] = generated[key]
        else:
            geometry.pop(key, None)
    texture_ids = pickle.loads(decompress(geometry[0x5d][0]))
    terrain_raw = decompress(geometry[0xc][0])
    receipt_path = Path("playtest_assets/mp_001/terrain_paint.json")
    receipt = json.loads((terrain_project/receipt_path).read_bytes())
    expected_recipe = hashlib.sha256(json.dumps(surfaces(groups,half_width,roads,boundary)).encode("ascii")).hexdigest()
    if (receipt.get("blend_recipe_version")!=RECIPE_VERSION or receipt.get("recipe_sha256")!=expected_recipe
            or receipt.get("terrain_sha256")!=hashlib.sha256(terrain_raw).hexdigest()):
        raise ValueError("Terrain blend layers do not match their native paint receipt")
    from mifa_ground_native import SIZE, EXTERIOR_RECIPE
    if struct.unpack_from('<ii',terrain_raw)==(64,64):
        from mifa_ground_native import write_stage
        with tempfile.TemporaryDirectory(prefix="mifa_perimeter_") as stage:
            write_stage(project,Path(stage),terrain_project)
            return bake(project,Path(stage))
    if (struct.unpack_from('<ii',terrain_raw)!=(SIZE,SIZE)
            or receipt.get("exterior_recipe_version")!=EXTERIOR_RECIPE):
        raise ValueError("Expected a native terrain with the MP_001 exterior")
    # Classic terrain vertices store the texture slot as byte 1.
    # Validate again at source, so rebuilding from an unpainted map cannot silently pass.
    slots = {terrain_raw[22+i*10] for i in range((SIZE+1)**2)}
    if {texture_ids[i] for i in slots}!=set(MATERIALS.values()):
        raise ValueError("Run paint_mp001.py and save the native terrain before baking")
    assert terrain_raw==(terrain/"terrain.json").read_bytes()
    assert decompress(geometry[3][0])==zlib.decompress((terrain/"navimap.data").read_bytes())
    assert geometry[0x1f][0]==(terrain/"minimapimage.png").read_bytes()
    dep_path = folder/"cloudresdependence.json"
    dep_src = json.loads(dep_path.read_bytes())
    dep = read_object(current[0x74])
    models = {v["entity_id"] for v in props} | {100065, 100786}  # EV_002 and BS_001 spawn at runtime.
    model_ids = sorted(set(dep_src["editor_model"]["items"]) | models)
    dep_src["editor_model"]["items"] = model_ids
    dep["editor_model"] = [*model_ids, b"\x11"]
    sounds = sorted((set(dep_src["editor_sound"]["items"]) - set(PROJECT_SOUND_OBJECTS)) | PROJECT_SOUND_SOURCES)
    dep_src["editor_sound"]["items"] = sounds
    dep["editor_sound"] = [*sounds, b"\x11"]
    terrain_ids = sorted(set(dep_src["editor_terrain"]["items"]) | set(texture_ids))
    dep_src["editor_terrain"]["items"] = terrain_ids
    dep["editor_terrain"] = [*terrain_ids, b"\x11"]
    geometry[0x74] = object_section(dep)
    geometry[0xdb34] = boss_sound_section(folder,current[0xdb34])
    catalogue = folder/"editor/existingmodelinfo.json"
    listing = [v for v in json.loads(catalogue.read_bytes()) if v['items'][2]!=16777216]
    listing.extend({"__tuple__":True,"items":[v['id'],v['name'],16777216]} for v in scene_props)
    blob = pack_scene(original,geometry)
    assert sections(blob)==geometry
    updates = {folder/name: (terrain/name).read_bytes() for name in (
        "terrain.json","texture.json","navimap.data","grid.data","minimapimage.png","terrainedit.json","foliage.json")}
    updates.update({folder/"resourceobjectdata.data":zlib.compress(pickle.dumps(source,protocol=5)),
                    dep_path:json.dumps(dep_src,indent=4).encode("utf8"),
                    catalogue:json.dumps(listing,indent=1).encode("utf8"),gmp:blob})
    updates[project/receipt_path]=(terrain_project/receipt_path).read_bytes()
    from build_road_surface import build as build_road_surface
    updates[folder/"script/mifa_road_surface.lua"]=build_road_surface(terrain_project).encode("utf8")
    previous = {path:(path.read_bytes() if path.exists() else None) for path in updates}
    changed = []
    try:
        for path, data in updates.items():
            if data != previous[path]:
                replace(path,data)
                changed.append(path)
        for path, expected in updates.items():
            if path.read_bytes()!=expected:
                raise OSError(f"Scene write verification failed: {path}")
    except BaseException:
        for path in reversed(changed):
            if previous[path] is None:
                path.unlink(missing_ok=True)
            else:
                replace(path,previous[path])
        raise
    print(f"MP_001 baked: {walls} rails on {len(boundary)} faces, {len(groups)} outcrops, {len(small)} small obstacles.")
    print(f"GMP SHA256 {hashlib.sha256(blob).hexdigest()}")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terrain-project",required=True,type=Path)
    parser.add_argument("--project",type=Path,default=Path(__file__).resolve().parents[1])
    args=parser.parse_args()
    bake(args.project.resolve(),args.terrain_project.resolve())

