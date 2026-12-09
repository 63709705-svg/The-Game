"""Re-read original one- and four-seat evidence and replay the present combat implementation."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
ARCHIVE=PROJECT/'验收记录'
sys.path.insert(0,str(PROJECT/'playtest_assets'))
import verify_element_states
import verify_element_combat
import verify_dice
import verify_tremor
import verify_buzzsaw

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    dll=Path(sys.argv[1]).resolve()
    traces={}
    source=ARCHIVE/'灼相凝相与霜烬_20261126'
    for variant,expected in (('调律单人',1),('调律四端',4)):
        paths=sorted(source.glob(variant+'P*.log'))
        assert len(paths)==expected
        with tempfile.TemporaryDirectory() as temp:
            stage=Path(temp)
            for p in paths:shutil.copyfile(p,stage/p.name)
            states=verify_element_states.verify(stage)
        impacts=verify_element_combat.verify(paths)
        assert states['run']==impacts['run'] and states['owners']==expected
        traces[variant]={'states':states,'impacts':impacts,'original_log_sha256':{p.name:sha(p) for p in paths}}
    rooms={}
    items=('AU_005','AU_044')
    for folder in (ARCHIVE/'第三第四术式槽等级门槛_20261206').iterdir():
        if not folder.is_dir():continue
        records={}
        for p in sorted(folder.glob('lua_player*.log')):
            rows=[dict(re.findall(r'(\w+)=([^\s]+)',r)) for r in p.read_text(encoding='utf-8-sig').splitlines() if '[MIFA]' in r]
            index,row=next((i,r) for i,r in enumerate(rows) if r.get('event')=='CHOICE_APPLIED' and r.get('option') in items)
            offers=[r for r in rows[:index] if r.get('event')=='CHOICE_OFFER' and r.get('reward')==row['reward'] and r.get('player')==row['player']]
            assert len(offers)==1 and row['option'] in offers[0]['options'].split(',') and row['origin']=='ui'
            records[p.name]={'sha256':sha(p),'offer':offers[0],'awarded':row,'native_damage_after_award':sum(r.get('event')=='DAMAGE_APPLIED' for r in rows[index+1:])}
        assert len(records)==2
        rooms[folder.name]=records
    late={}
    for spell,engine,room_id in (
            ('SP_023',verify_dice,'e7a1a3d212ec4b2c96a9b3cfbfe56768'),
            ('SP_024',verify_tremor,'e71a2ce902cf406b8d885e71c6762dd2'),
            ('SP_025',verify_buzzsaw,'6dc4e68717fa4613808f5f507d659dbe')):
        folder,=ARCHIVE.glob('T16*/'+room_id)
        result=engine.verify(folder,2)
        late[spell]={'room':folder.relative_to(PROJECT).as_posix(),'result':result,
                     'native_sha256':{p.name:sha(p) for p in sorted(folder.glob('lua_player*.log'))}}
    runner=ARCHIVE/'T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py'
    base=[sys.executable,'-B','-X','utf8',str(runner),str(PROJECT)]
    current={}
    for suite,fixture in [('test_attune_relic_offline',None),('test_stationary_blades_offline',None),('test_lamp_guard_offline',None),
                           ('current_affinity',HERE/'灼烧刷新与霜烬击退.lua'),
                           ('current_pools',HERE/'空档与进度档三种后期术.lua')]:
        call=base+[suite,str(dll)]
        if fixture:call+=['--external',str(fixture)]
        text=subprocess.run(call,capture_output=True,encoding='utf8',check=True).stdout
        current[suite]=text.splitlines()
    report={'native':traces,'seal_awards':rooms,'three_late_spells':late,'current':current,
            'hashes':{k:sha(PROJECT/'maps/EntryMap/script'/k) for k in
            ('mifa_elements.lua','mifa_combat.lua','mifa_spell_build.lua','mifa_progression.lua','mifa_arena.lua',
             'mifa_account.lua','mifa_account_session.lua')},'lua_dll':sha(dll)}
    (HERE/'相性与刻印原房重算.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')

if __name__=='__main__':main()
