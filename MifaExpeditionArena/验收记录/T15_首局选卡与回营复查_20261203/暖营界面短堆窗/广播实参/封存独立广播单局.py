"""Bind and archive a closed standalone broadcast diagnostic using the usual supervised-room evidence copier."""
from pathlib import Path
import hashlib
import json
import re
import runpy
import shutil
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent.parent
digest=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))


def inputs(roomid):
    assert re.fullmatch('[a-f0-9]{32}',roomid)
    manifest=read(HERE/'隔离单局输入指纹.json')
    stage=Path(manifest['stage'])
    assert stage.resolve()==(ROOT.parents[2]/'.mifa_broadcast_camp_20261203').resolve()
    raw=stage/'maps/EntryMap/script/.log'/roomid
    launch=read(raw/'supervised_gameplay_launch.json')
    bound=read(raw/'performance/first-return-broadcast-target.json')
    owners=read(raw/'performance/seat_processes.json')
    assert roomid==launch['run']==bound['run']==owners['run'] and owners['players']==4
    opt={'lua_mifa_run@'+roomid,'lua_mifa_mode@manual','lua_mifa_boss@4','lua_mifa_natural_party@yes','lua_mifa_choice_wait@yes',
         'lua_mifa_independent_movement@yes','lua_mifa_expanded_spells@yes'}
    assert set(launch['gameplay_options'])==opt and bound['pid']==owners['seats']['1']['pid'] and bound['creation_filetime']==owners['seats']['1']['process_start_filetime']
    hashes={**manifest['source_untouched'],**manifest['changed_in_stage']}
    for rel,expected in hashes.items():assert digest(stage/rel)==expected,rel
    dst=ROOT/roomid
    dst.mkdir(exist_ok=True)
    record=dict(room=roomid,stage=str(stage),gameplay_options=launch['gameplay_options'],pid=bound['pid'],creation_filetime=bound['creation_filetime'],inputs=hashes)
    path=dst/'广播诊断受测输入.json'
    if path.exists():assert read(path)==record
    else:path.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    return stage,raw,dst


def archive(roomid):
    stage,raw,dst=inputs(roomid)
    assert read(raw/'performance/single-round-verified.json')['run']==roomid
    lib=runpy.run_path(str(ROOT/'封存已结束的实测.py'))
    archive_room=lib['archive']
    archive_room.__globals__['PROJECT']=stage
    archive_room(roomid)
    return dst


if __name__=='__main__':
    roomid=sys.argv[1]
    if len(sys.argv)==3 and sys.argv[2]=='--bind':print('Input fingerprints verified',inputs(roomid)[0])
    else:print('Sealed',archive(roomid))
