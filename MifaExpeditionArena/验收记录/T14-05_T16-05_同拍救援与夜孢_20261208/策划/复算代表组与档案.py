"""Re-parse original, read-only room logs and physical account snapshots from the workspace."""
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

here=Path(__file__).resolve().parent
arena=here.parents[2]
root=arena.parent
assets=arena/'playtest_assets'
audit=arena/'验收记录'
sys.dont_write_bytecode=True
sys.path.insert(0,str(assets))
from verify_sealrelease import verify as verify_release
from verify_capacity_archive import verify as verify_capacity
from verify_peer_loss import verify as verify_peer, cold_replay
dll=Path(os.getenv('Y3_GAME_DIR','D:/Program Files/y3/games/2.0/game'))/'Engine/Binaries/Win64/lua54.dll'
runner=audit/'T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py'
def lua(name):
    scan=subprocess.run([sys.executable,'-X','utf8','-B',str(runner),str(arena),name,str(dll)],capture_output=True,check=True)
    return scan.stdout.decode('utf-8-sig').splitlines()
def logs(path):
    with path.open(encoding='utf-8-sig') as source:
        for line in source:
            if '[MIFA]' in line:
                yield dict(re.findall(r'(\w+)=([^\s]+)',line.split('[MIFA]',1)[1]))
def loc(p):return os.path.relpath(p,here).replace(os.sep,'/')
def archive(folder):
    rows=list(logs(next(folder.glob('lua_player01_*.log'))))
    return rows
seal_room=next((audit/'专属属性_封像放怪_重抽_20261206/封像').glob('129ced4*'))
release=verify_release(seal_room,2)
for f in seal_room.glob('lua_player*.log'):
    seq=list(logs(f))
    close,=[r for r in seq if r['event']=='CHOICE_CLOSE' and r['batch']=='r1.EV_002']
    final,=[r for r in seq if r['event']=='SEALRELEASE_CASE' and r['name']=='totals']
    assert int(final['tick'])>int(close['tick']) and final['pass']=='1'
release['last_ui_close_both']=int(close['tick']);release['continued_to_both']=int(final['tick'])
critical=audit/'封像判定与珠串连射_20261125/封像判定原生.log'
rows=list(logs(critical));ends=[r for r in rows if r['event']=='SEAL_END']
assert len(ends)==3 and [(r['outcome'],r['tick'],r['left']) for r in ends]==[('success','2200','0'),('round_ended','401','3'),('timeout','2200','1')]
assert len([r for r in rows if r['round']=='1' and r['tick']=='2200' and r['event']=='SEAL_BREAK' and r['left']=='0'])==1
assert not [r for r in rows if r['round']=='3' and r['event'] in ('SEAL_REWARD_QUEUED','CHOICE_APPLIED')]
spitter=audit/'T15_单人与四人短基线_20261202/单人/原始房间/23fe9ee48f4e40308929252c78f5dc82/lua_player01_test_account1.log'
flower=audit/'蓄运_20261206/单人性能基线/7e89f3dc038a412fb215ac28e2eb2a7e/lua_player01_test_account1.log'
mobs={}
for kind,f in [('EN_005',spitter),('EN_012',flower)]:
    rows=list(logs(f)); deaths=[r for r in rows if r['event']=='UNIT_ACTION' and r.get('kind')==kind and r.get('action')=='death']
    drops=[r for r in rows if r['event']=='XP_ORB_DROP' and r.get('kind')==kind]
    assert deaths and len(deaths)==len(drops) and len({r['id'] for r in drops})==len(drops)
    pairs=[]
    for r in deaths:
        orb,=[d for d in drops if d['id']==f"r{r['round']}.e{r['actor']}.l{r['life']}" and d['tick']==r['tick'] and d['amount']=='6']
        spawn=[s for s in rows if s['event']=='ENEMY_SPAWN' and s.get('kind')==kind and s['target']==r['actor'] and int(s['tick'])<=int(r['tick'])]
        assert spawn and spawn[-1]['reason']=='ok'
        pairs.append({'spawn_tick':spawn[-1]['tick'],'point':spawn[-1]['point'],'death_tick':r['tick'],'orb':orb['id'],'amount':6})
    mobs[kind]={'log':loc(f),'matched_deaths':pairs}
stage=audit/'任务奖励固定与旧档迁移_20261207/单人存档'
def find_room(prefix):return next(stage.glob(prefix+'*'))
capacity=verify_capacity(find_room('5230b62'),find_room('72b4648'),'ae444c3829b64f898172fe3074d69640',find_room('6d3981d'))
assert capacity['passed']
peers=[]
for sub,suite in [('升级选卡','dropchoice'),('封像奖励','dropevent')]:
    for mode in ['进程中断','主动原生离席']:
        rd=next((audit/'双人断线与结算重送_20261207'/(mode+'_'+sub)).iterdir())
        rec=verify_peer(suite,rd)
        assert rec['intervention']['outcome']==('process_exit_only' if mode=='进程中断' else 'voluntary_exit')
        replay=cold_replay(rd,dll)
        peers.append({'log_folder':loc(rd),'room':rec['room'],'real_transport_cut':rec['intervention']['transport_cut'],
                      'exit':rec['intervention']['outcome'],'settlement':rec['settlement'],'cold':replay})
checks={}
for name in ['test_account','test_capacity_migration_offline','test_seal_release_offline','test_flower_sentry_offline']:checks[name]=lua(name)
out={'selected_group':['EV_002','OB_009','EN_001'],'seals':release,'critical_original':loc(critical),'one_end_each':ends,
     'supplementary_enemy_originals':mobs,'copy_of_capacity_replay':capacity,'peer_rechecks':peers,'current_lua':checks}
(here/'主项与账号原件重算.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('PASS',release['run'],release['team_xp'],'xp, critical',[(r['round'],r['outcome'],r['tick']) for r in ends])
print('PASS enemy life/death/drops',[(k,len(v['matched_deaths'])) for k,v in mobs.items()])
print('PASS three native process archive phases, four two-seat account cold replays, current Lua',list(checks))
