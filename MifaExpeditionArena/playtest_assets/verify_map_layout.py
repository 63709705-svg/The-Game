"""Check MP_001's baked scene against the map sources and flood-fill the playable ground."""
import argparse
from collections import Counter, deque
import hashlib
import json
import math
from pathlib import Path
import pickle
import re
import zlib

from y3_scene_pack import decompress, read_object, sections


def check(ok, message):
    if not ok:
        raise ValueError(message)


def table(text, name):
    start = re.search(r"\b" + name + r"\s*=\s*\{", text)
    check(start, "Missing layout table " + name)
    depth = 1
    for i in range(start.end(), len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start.end():i]
    raise ValueError("Unclosed layout table " + name)


def named_values(row):
    return {k: int(v) for k, v in re.findall(r"(\w+)\s*=\s*(-?\d+)", row)}


def pairs(row):
    return [(int(x), int(y)) for x, y in re.findall(r"\{\s*(-?\d+)\s*,\s*(-?\d+)\s*\}", row)]


def borders(edges):
    profiles = {}
    for label, axis, sign in (("north",0,1),("south",0,-1),("east",1,1),("west",1,-1)):
        depths = set()
        for stride in range(-4500,4501,100):
            crossings = [sign*a[axis] for a,b in edges if a[axis]==b[axis]
                         and min(a[1-axis],b[1-axis]) <= stride < max(a[1-axis],b[1-axis])]
            check(crossings, "Open wall on "+label)
            depths.add(max(crossings))
        check(len(depths)>=2, "Remaining straight side: "+label)
        profiles[label] = {"distinct_positions":len(depths),"inset_range_cm":max(depths)-min(depths)}
    return profiles


def grid_test(text):
    rim = pairs(table(text, "boundary"))
    check(len(rim) >= 12 and len(set(rim)) == len(rim), "Empty, rectangular or repeated outline")
    edges = list(zip(rim, rim[1:] + rim[:1]))
    check(all((a[0] == b[0]) != (a[1] == b[1]) for a, b in edges), "Unexpected diagonal or empty wall")
    circles, kinds = [], Counter()
    for row in re.findall(r"\{([^{}]+)\}", table(text, "obstacles")):
        v = named_values(row)
        circles.append((v["x"], v["y"], v["radius"]))
        kind = re.search(r"kind\s*=\s*'([^']+)'", row)
        kinds[kind[1] if kind else "rock"] += 1
    check(len(kinds) >= 3, "Expected mixed physical obstacles")
    half_wall = int(re.search(r"wall_thickness\s*=\s*(\d+)", text)[1]) / 2
    nav_padding = int(re.search(r"obstacle_nav_padding\s*=\s*(\d+)", text)[1])
    step, hero = 50, 50
    all_nodes = set()
    # Coordinates of the playable side of each horizontal scan line. No diagonal
    # links are used when walking the grid, including at the inward corners.
    for yi in range(math.ceil(min(y for _, y in rim)/step), math.floor(max(y for _, y in rim)/step)+1):
        y = yi * step
        crosses = sorted(a[0] for a,b in edges if a[0] == b[0] and min(a[1], b[1]) <= y < max(a[1], b[1]))
        check(len(crosses) % 2 == 0, "Broken perimeter")
        blocked = [(min(a[0],b[0])-half_wall-hero, max(a[0],b[0])+half_wall+hero) for a,b in edges
                   if min(a[1],b[1])-half_wall-hero <= y <= max(a[1],b[1])+half_wall+hero]
        for left, right in zip(crosses[::2], crosses[1::2]):
            for xi in range(math.ceil(left/step), math.floor(right/step)+1):
                x = xi * step
                if any((x-cx)**2 + (y-cy)**2 <= (r+nav_padding+hero)**2 for cx,cy,r in circles):
                    continue
                if any(west <= x <= east for west,east in blocked):
                    continue
                all_nodes.add((xi,yi))
    check((0,0) in all_nodes, "Spawn is blocked")
    seen, queue = {(0,0)}, deque([(0,0)])
    while queue:
        x,y = queue.popleft()
        for point in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
            if point in all_nodes and point not in seen:
                seen.add(point)
                queue.append(point)
    unreachable = all_nodes-seen
    check(not unreachable, f"Disconnected grid cells: {len(unreachable)}, sample (cm): "
          + str([(x*step,y*step) for x,y in sorted(unreachable)[:8]]))
    regions = {}
    for name,row in re.findall(r"(\w+)\s*=\s*\{([^{}]+)\}", table(text, "regions")):
        v = named_values(row)
        regions[name] = (round(v["x"]/step), round(v["y"]/step)) in seen
    check(regions and all(regions.values()), "Unreachable region centre")
    road_points = pairs(table(text, "roads"))
    check(road_points and all((round(x/step),round(y/step)) in seen for x,y in road_points), "Blocked road waypoints")
    return {"wall_vertices": len(rim), "wall_profiles":borders(edges), "collision_groups": kinds, "grid_spacing_cm": step,
            "hero_clearance_cm": hero, "obstacle_nav_padding_cm":nav_padding,
            "reachable_cells":len(seen), "walkable_cells":len(all_nodes),
            "regions_reached": regions, "road_waypoints_reached":len(road_points)}


def verify(project):
    from rebuild_mp001 import as_native
    from mifa_ground_recipe import MATERIALS
    from build_road_surface import PLAYABLE_TILES, playable_terrain_region
    folder = project / "maps/EntryMap"
    packed, = folder.glob("*.gmp")
    blob = packed.read_bytes()
    scene = sections(blob)
    source = pickle.loads(zlib.decompress((folder/"resourceobjectdata.data").read_bytes()))
    check(read_object(scene[0x72]) == as_native(source), "Packed prop data and editor source differ")
    terrain = (folder/"terrain.json").read_bytes()
    check(decompress(scene[0xc][0]) == terrain, "Packed terrain differs from editor source")
    check(decompress(scene[3][0]) == zlib.decompress((folder/"navimap.data").read_bytes()), "Navigation data mismatch")
    materials = pickle.loads(decompress(scene[0x5d][0]))
    width, x0, y0 = playable_terrain_region(terrain)
    vertex_stride = width + 1
    usage = Counter(materials[terrain[22+10*(y*vertex_stride+x)]]
                    for y in range(y0, y0+PLAYABLE_TILES+1)
                    for x in range(x0, x0+PLAYABLE_TILES+1))
    model_counts = Counter(obj["entity_id"] for obj in source["resource_object"][16777216])
    check(set(usage) == set(MATERIALS.values()), "Packed materials differ from the dark ground recipe")
    check(len(model_counts) >= 5, "Missing physical prop variety")
    metrics = grid_test((folder/"script/mifa_map_layout.lua").read_text(encoding="utf-8"))
    return {"gmp_sha256": hashlib.sha256(blob).hexdigest(), "terrain_vertex_counts": usage,
            "native_model_instances": model_counts, **metrics, "passed": True}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[1])
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    result = json.dumps(verify(args.project), ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(result+"\n", encoding="utf-8")
    print(result)
