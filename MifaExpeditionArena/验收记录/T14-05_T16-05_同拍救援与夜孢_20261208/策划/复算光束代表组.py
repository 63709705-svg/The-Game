"""Re-open original Y3 evidence for the T16-03 sample chosen in T16-01."""
from hashlib import sha256
from pathlib import Path
import json
import os
import subprocess
import sys

folder=Path(__file__).resolve().parent
arena=folder.parents[2]
assets=arena/'playtest_assets'
audit=arena/'验收记录'
sys.dont_write_bytecode=True
sys.path.insert(0,str(assets))
from verify_beam import verify as normal
from verify_forkbeam import verify as fork
from verify_beamaura import verify as aura
cases=[('SP_001',normal,'T16-03_引灯束锁敌与断束_20261130','aaa2e75c'),
       ('AU_002',fork,'T16-03_岔光束分摊与独立锁定_20261130','7cde5b82'),
       ('AU_062',aura,'T16-03_束域断束双端复测_20261202','ab3378ca')]
out={'selected':['SP_001','AU_002'],'reuse_control':'AU_062','native':{},'current_lua':{}}
for id,func,name,short in cases:
    original=next((audit/name).glob(short+'*'))
    r=func(original,2)
    inputs={os.path.relpath(p,folder).replace(os.sep,'/'):sha256(p.read_bytes()).hexdigest() for p in original.glob('lua_player*.log')}
    assert len(inputs)==2
    out['native'][id]={'room':r,'raw_inputs':inputs}
dll=Path(os.getenv('Y3_GAME_DIR','D:/Program Files/y3/games/2.0/game'))/'Engine/Binaries/Win64/lua54.dll'
runner=audit/'T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py'
for ref in ['test_beam_edges_offline','test_fork_beam_edges_offline','光束两靶暂停与重开.lua']:
    cmd=[sys.executable,'-B','-X','utf8',str(runner),str(arena),ref,str(dll)]
    if ref.endswith('.lua'):
        cmd[6]='beam_rank_restart'
        cmd+=['--external',str(folder/ref)]
    res=subprocess.run(cmd,capture_output=True,check=True)
    out['current_lua'][ref]=res.stdout.decode('utf-8-sig').splitlines()
    assert out['current_lua'][ref]
(folder/'光束代表组原件重算.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
for id,rec in out['native'].items():
    checked=rec['room']
    events=next(checked[k] for k in ('matching_events_per_client','synchronized_events','matching_events') if k in checked)
    print(id,events,checked['cases_per_client'])

