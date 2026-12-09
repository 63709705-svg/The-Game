from pathlib import Path
from hashlib import sha256
import json,os,sys,zlib,pickle
here=Path(__file__).resolve().parent
project=here.parents[2]
sys.path.insert(0,str(project/'playtest_assets'));sys.path.insert(0,str(project))
from verify_scene_art import packages
from verify_map_layout import verify
scene=project/'maps/EntryMap';native=scene/'resourceobjectdata.data'
inventory=pickle.loads(zlib.decompress(native.read_bytes()))['resource_object'][16777216]
names=['原野折墙 01.01','原野折墙 18.01','原野折墙 36.01']
picks=[next(r for r in inventory if r['name']==n) for n in names]
assert len({r['id'] for r in picks})==3 and len({tuple(r['pos']) for r in picks})==3 and all(r['entity_id']==100491 for r in picks)
layout=verify(project);packs=packages()
assert layout['passed'] and (layout['reachable_cells']==layout['walkable_cells'])
assert packs['stone_rail_100491']['model_id']==100491 and packs['stone_rail_100491']['verified_dependencies']==8
ground=scene/'terrain.json';game,=scene.glob('*.gmp')
out={'three_independent_instances':[{k:r[k] for k in ('id','name','entity_id','pos')} for r in picks],
     'native_layout':layout,'verified_manifests':packs,'same_model_count':sum(x['entity_id']==100491 for x in inventory),
     'ground_and_boundary_sources':{p.relative_to(project).as_posix():{'bytes':p.stat().st_size,'sha256':sha256(p.read_bytes()).hexdigest()} for p in (ground,native,game)},
     'physical_file_count_scope':'terrain.json是编辑端地表文件，GMP是打包后场景；resourceobjectdata.data是实体摆放记录。共享资产依赖按各随包清单复核，本体、依赖与摆放次数分开。'}
(here/'首轮场景文件与三座折墙.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
print([r['id'] for r in picks],out['same_model_count'],layout['reachable_cells'],{k:v['verified_dependencies'] for k,v in packs.items()})
