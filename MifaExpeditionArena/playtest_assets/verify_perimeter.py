"""Verify editable and packaged exterior terrain, props, and playable-core parity."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import pickle
import struct
import zlib

from PIL import Image
from mifa_ground_native import SIZE, decode_layers, navigation_heights
from mp001_perimeter import PREFIX, SIZES
from rebuild_mp001 import as_native
from y3_scene_pack import decompress, read_object, sections


def core(data, width, span):
    offset=(width-span)//2
    return [val for y in range(offset,offset+span)
            for val in data[y*width+offset:y*width+offset+span]]


def verify(project, reference=None):
    folder=project/"maps/EntryMap"
    gmp,=folder.glob("*.gmp")
    data=gmp.read_bytes()
    native=sections(data)
    source=pickle.loads(zlib.decompress((folder/"resourceobjectdata.data").read_bytes()))
    assert read_object(native[0x72])==as_native(source)
    props=[p for p in source["resource_object"][16777216] if p["name"].startswith(PREFIX)]
    by_layer=Counter(p["name"].split()[1] for p in props)
    ids=Counter(p["entity_id"] for p in props)
    assert set(ids).issubset(read_object(native[0x74])["editor_model"])
    manifest=json.loads((project/"playtest_assets/mp_001_scenery/manifest.json").read_bytes())
    for key,(md5,size) in manifest["files"].items():
        payload=(project/"playtest_assets/mp_001_scenery"/key).read_bytes()
        assert (hashlib.md5(payload).hexdigest(),len(payload))==(md5,size)
    max_width=max(2*SIZES[p["entity_id"]][0]*p["scale"][0] for p in props)
    max_depth=max(2*SIZES[p["entity_id"]][2]*p["scale"][2] for p in props)
    assert max(max_width,max_depth)<8
    assert not set(by_layer).intersection({"深层岩床","风化台地","苔顶岩床"})

    terrain=(folder/"terrain.json").read_bytes()
    assert decompress(native[0xc][0])==terrain and struct.unpack_from("<ii",terrain)==(SIZE,SIZE)
    vertex_width=SIZE+1
    subcells=4*SIZE
    h,aux,w,index=decode_layers(terrain)
    nav=zlib.decompress((folder/"navimap.data").read_bytes())
    assert decompress(native[3][0])==nav
    assert struct.unpack_from("<7i",nav,8)==(-10*SIZE,-10*SIZE,10*SIZE,10*SIZE,5,subcells,subcells)
    nav_h=struct.unpack_from(f"<{subcells**2}h",nav,96)
    assert tuple(navigation_heights(h))==nav_h
    grid=pickle.loads(zlib.decompress((folder/"grid.data").read_bytes()))
    assert len(grid)==subcells**2 and not any(grid)
    image=Image.open(folder/"minimapimage.png")
    assert native[0x1f][0]==(folder/"minimapimage.png").read_bytes() and image.size==(SIZE*3,SIZE*3)
    records=[terrain[21+i*10:31+i*10] for i in range(vertex_width**2)]
    palette=pickle.loads(decompress(native[0x5d][0]))
    ext=Counter(palette[rec[1]] for i,rec in enumerate(records)
                if max(abs(i%vertex_width-SIZE//2),abs(i//vertex_width-SIZE//2))>32)
    assert set(ext)=={2,72,172}
    report={
        "gmp_sha256":hashlib.sha256(data).hexdigest(),
        "terrain_sha256":hashlib.sha256(terrain).hexdigest(),
        "native_terrain_cells":[SIZE,SIZE],"native_world_bounds_m":[-SIZE,-SIZE,SIZE,SIZE],
        "playable_core_original_world_bounds_m":[-64,-64,64,64],
        "outer_native_terrain_material_vertices":dict(ext),
        "outer_native_height_samples":sum(ext.values()),"terrain_height_vertices":len(h),
        "navigation_dimensions":[subcells,subcells],"minimap_dimensions_px":image.size,
        "scenery_instances":len(props),"by_layer":dict(by_layer),"by_model":dict(ids),
        "widest_prop_m":round(max_width,2),"deepest_prop_m":round(max_depth,2),
        "new_official_model_ids":manifest["model_id"],"verified_new_bundle_files":len(manifest["files"]),
        "editable_and_compiled_terrain_and_props_equal":True,
        "scope":"原生地形材质、导航、物件及可玩地图静态回读，实际镜头另见本次实机图。"
    }
    if reference:
        base=reference/"maps/EntryMap"
        old=(base/"terrain.json").read_bytes()
        assert struct.unpack_from("<ii",old)==(64,64)
        old_records=[old[21+i*10:31+i*10] for i in range(65*65)]
        assert old_records==core(records,vertex_width,65)
        for old_layer,new_layer,old_span,new_span in zip(decode_layers(old),(h,aux,w,index),
                                                         (65,256,256,256),(vertex_width,subcells,subcells,subcells)):
            assert old_layer==core(new_layer,new_span,old_span)
        old_nav=zlib.decompress((base/"navimap.data").read_bytes())
        assert list(struct.unpack_from("<65536h",old_nav,96))==core(nav_h,subcells,256)
        old_grid=pickle.loads(zlib.decompress((base/"grid.data").read_bytes()))
        assert list(old_grid)==core(grid,subcells,256)
        old_image=Image.open(base/"minimapimage.png")
        pad=(image.width-old_image.width)//2
        assert old_image.tobytes()==image.crop((pad,pad,image.width-pad,image.height-pad)).tobytes()
        report["original_core_differences"]={"terrain_vertex_records":0,"height_vertices":0,
            "auxiliary_cells":0,"material_weights":0,"material_indices":0,"navigation_heights":0,
            "editor_grid_cells":0,"centred_minimap_pixels":0}
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--reference-64",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    report=json.dumps(verify(args.project.resolve(),args.reference_64),ensure_ascii=False,indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True,exist_ok=True)
        args.out.write_text(report+"\n",encoding="utf8")
    print(report)
