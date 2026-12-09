"""Paint MP_001's stone paths and low hills using the Y3 Editor's native tools.

Open a disposable copy of this project in Y3 Editor. Run:
  python -B playtest_assets/paint_mp001.py --editor-project <copy>
  python -B playtest_assets/rebuild_mp001.py --terrain-project <copy>

For the reproducible classic-terrain build without an open editor, pass
--offline --editor-project <staging-folder>. This requires Pillow.

Both steps read the original project's script/mifa_map_layout.lua. The first
writes only the opened editor copy. The second updates the destination map.
Use --port when the staged editor serves MCP on a non-default port.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen

from mifa_ground_recipe import MATERIALS, RECIPE_VERSION, surfaces
from rebuild_mp001 import landmarks, layout
from y3_scene_pack import decompress, sections

PORT = 8765


def editor(name, **arguments):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": arguments}}).encode()
    request = Request(f"http://127.0.0.1:{PORT}/mcp", data=body, headers={
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    with urlopen(request, timeout=90) as response:
        for line in response:
            if line.startswith(b"data: "):
                answer = json.loads(line[6:])
                if "error" in answer or answer["result"].get("isError"):
                    raise RuntimeError(answer)
                text = answer["result"]["content"][0]["text"]
                if text.startswith("Error:"):
                    raise RuntimeError(f"{name}: {text}")
                try:
                    return json.loads(text)
                except ValueError:
                    return text
    raise RuntimeError(f"Y3 did not return a result for {name}")


def read_cells(wanted):
    actual = []
    for start in range(0,len(wanted),450):
        batch = wanted[start:start+450]
        values = editor("terrain_get_block",cells=[{"x":i,"z":j} for i,j,_,_ in batch])
        if len(batch)!=len(values):
            raise RuntimeError("Editor omitted terrain cells")
        actual.extend(values)
    return actual


def apply_cells(name, cells, **kwargs):
    size = 100 if name=="terrain_draw_texture_block" else 300
    for start in range(0,len(cells),size):
        batch = cells[start:start+size]
        reply = editor(name,cells=batch,**kwargs)
        if reply["applied"]!=len(batch) or reply["errors"]:
            raise RuntimeError(reply)


def paint(project, editor_project):
    current = editor("get_map_info")
    if Path(current["project_path"]).resolve()!=editor_project or current["map_name"]!="EntryMap":
        raise RuntimeError("Open the specified project copy and its EntryMap first")
    from mifa_ground_native import EXTERIOR_RECIPE, SIZE, whole_ground
    dimension=current["width"]
    if project==editor_project or dimension!=current["height"] or dimension not in (65,SIZE+1):
        raise ValueError("Expected a separate supported square terrain editor copy")
    missing = editor("ensure_terrain_textures",texture_ids=list(MATERIALS.values()))
    if missing["failed"] or missing["not_downloaded"]:
        raise RuntimeError(missing)
    _,_,rocks,half_width,roads = layout(project)
    core = surfaces(rocks,half_width,roads,landmarks(project)[0])
    wanted = list(whole_ground(core,dimension-1))
    heights = []
    for (i,j,material,height), cell in zip(wanted,read_cells(wanted)):
        if (cell["x"],cell["z"])!=(i,j):
            raise RuntimeError("Unexpected native terrain cell order")
        if cell["detail_height"]!=height:
            heights.append({"x":i,"z":j,"detail_height":height,"radius":1})
    folder=editor_project/"maps/EntryMap"
    receipt_path=editor_project/"playtest_assets/mp_001/terrain_paint.json"
    recipe=hashlib.sha256(json.dumps(core).encode("ascii")).hexdigest()
    def receipt():
        value={"blend_recipe_version":RECIPE_VERSION,"materials":MATERIALS,"recipe_sha256":recipe,
               "terrain_sha256":hashlib.sha256((folder/"terrain.json").read_bytes()).hexdigest()}
        if dimension==SIZE+1:
            value.update(exterior_recipe_version=EXTERIOR_RECIPE,terrain_cells=SIZE)
        return value
    previous=json.loads(receipt_path.read_bytes()) if receipt_path.is_file() else {}
    repaint=receipt()!=previous
    if repaint:
        # In overlay mode cover slots drive the minimap. Native splat weights
        # separately drive the visible ground; paint base, shoulders, then paths.
        broad_base=[{"x":i,"z":j,"texture_type":MATERIALS["base"],"radius":4,"strength":10,"attenuation":1}
                    for i in range(0,dimension,3) for j in range(0,dimension,3)]
        apply_cells("terrain_draw_texture_block",broad_base)
        for chosen in (MATERIALS["moss"],MATERIALS["scree"],MATERIALS["road"]):
            layer=[{"x":i,"z":j,"texture_type":chosen,"radius":1,"strength":10,"attenuation":1}
                   for i,j,material,_ in wanted if material==chosen]
            apply_cells("terrain_draw_texture_block",layer)
    changes=[{"x":i,"z":j,"texture_type":m,"power":1.0,"radius":1}
             for (i,j,m,_),v in zip(wanted,read_cells(wanted)) if v["texture_id"]!=m or v["use_grass"]]
    apply_cells("terrain_cover_draw_block",changes,with_foliage=False)
    apply_cells("terrain_hill_flat_block",heights)
    for (_,_,material,height),cell in zip(wanted,read_cells(wanted)):
        if cell["texture_id"]!=material or cell["detail_height"]!=height or cell["use_grass"]:
            raise RuntimeError(f"Terrain verification failed at {cell}")
    if changes or heights or repaint:
        gmp,=folder.glob("*.gmp")
        old_stamp=gmp.stat().st_mtime_ns
        editor("save_editor")
        for attempt in range(90):
            time.sleep(0.5)
            try:
                packed=sections(gmp.read_bytes())
                if (gmp.stat().st_mtime_ns!=old_stamp
                        and decompress(packed[0xc][0])==(folder/"terrain.json").read_bytes()
                        and packed[0x1f][0]==(folder/"minimapimage.png").read_bytes()):
                    break
            except (OSError,ValueError):
                continue
        else:
            raise TimeoutError("Wait until native Y3 saving completes before baking")
        receipt_path.parent.mkdir(parents=True,exist_ok=True)
        receipt_path.write_text(json.dumps(receipt(),indent=2)+"\n",encoding="utf8")
    print(f"Verified all {len(wanted)} vertices:",dict(Counter(v[2] for v in wanted)))
    print(f"Changed {len(changes)} materials and {len(heights)} height samples.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editor-project",required=True,type=Path)
    parser.add_argument("--project",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--port",type=int,default=PORT)
    parser.add_argument("--offline",action="store_true",help="Build native classic-terrain layers and navigation in a staging directory.")
    args=parser.parse_args()
    PORT=args.port
    if args.offline:
        from mifa_ground_native import write_stage
        write_stage(args.project.resolve(),args.editor_project.resolve())
    else:
        paint(args.project.resolve(),args.editor_project.resolve())

