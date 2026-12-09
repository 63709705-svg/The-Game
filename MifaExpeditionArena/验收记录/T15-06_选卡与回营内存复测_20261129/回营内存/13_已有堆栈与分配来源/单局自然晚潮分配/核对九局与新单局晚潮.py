"""Compare native workload receipts and process-private endpoints at the prespecified late-wave window."""
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
import argparse
import csv
import json
from pathlib import Path
import re
from statistics import median

OUT=Path(__file__).resolve().parent
RAW=OUT.parents[1]/'11_西北预放单位修正后十局'/'第二轮中断_第十局野外'
EVENTS={b'READY',b'SOAK30_SAMPLE',b'PACE_SAMPLE',b'ENEMY_CREATED',b'CAST_COMMITTED',b'AREA_CAST',
        b'CHOICE_APPLIED',b'AREA_PULSE',b'XP_PICKUP',b'UNIT_DIED',b'SOAK30_FIELD_STAGE',b'SOAK30_COMPARISON'}


def obs(source,rounds):
    with (source/'performance/process.csv').open(encoding='utf-8-sig') as f:
        samples=[(float(r['qpc_s']),int(r['private_B'])/1048576) for r in csv.DictReader(f)]
    sample_qpc=[q for q,p in samples]
    def sample(lo,hi):
        data=samples[bisect_left(sample_qpc,lo):bisect_right(sample_qpc,hi)]
        return median(v for q,v in data)
    identity=json.loads((source/'performance/target.json').read_text(encoding='utf-8-sig'))
    global_info={}
    events=defaultdict(list)
    with next(source.glob('lua_player01_*.log')).open('rb') as f:
        for line in f:
            if b' event=' not in line:continue
            kind=line.split(b' event=',1)[1].split(b' ',1)[0]
            if kind not in EVENTS:continue
            rec=dict(re.findall(rb'(\w+)=([^\s]+)',line.split(b'[MIFA] ',1)[1]))
            assert rec[b'run'].decode()==identity['run'] and rec[b'client']==b'1'
            if kind==b'READY':
                global_info['hero_key']=rec[b'hero_key'].decode()
                global_info['players']=rec[b'players'].decode()
            if kind==b'SOAK30_COMPARISON':
                global_info['seed']=rec[b'seed'].decode()
                global_info['enemy_models']=rec[b'enemy_models'].decode()
                global_info['shard_labels']=rec[b'shard_labels'].decode()
            r=int(rec[b'round'])
            if r in rounds:events[r].append(rec)
    assert global_info['seed']=='150628' and global_info['players']=='1'
    result=[]
    for r in rounds:
        rows=events[r]
        marks=[(i,int(v[b'counter_ns'])/1e9,int(v[b'tick']),v[b'phase']) for i,v in enumerate(rows) if v[b'event']==b'SOAK30_SAMPLE']
        source_i,at,start_tick,phase=next(m for m in marks if m[2]>=8520 and m[3]==b'field')
        finish_i,stop,stop_tick,last_phase=next(m for m in marks if m[1]>=at+20)
        # Count only native receipts actually lying between the two observer-delivered SOAK30_SAMPLE log entries.
        block=rows[source_i+1:finish_i]
        group=lambda k:[v for v in block if v[b'event']==k]
        def ints(rows,name):return [int(v[name]) for v in rows]
        def histogram(items):return dict(sorted(Counter(items).items()))
        starts=group(b'ENEMY_CREATED')
        casts=group(b'CAST_COMMITTED')+group(b'AREA_CAST')
        movement=group(b'PACE_SAMPLE')
        counted=group(b'SOAK30_SAMPLE')
        known_picks=[v[b'option'].decode() for v in rows[:source_i] if v[b'event']==b'CHOICE_APPLIED']
        pos=lambda k:[round(float(m[k]),2) for m in (movement[0],movement[-1])] if movement else []
        before=sample(at+1,at+5);after=sample(at+16,at+20)
        phases=histogram(v[b'phase'].decode() for v in counted)
        result.append(dict(run=identity['run'],pid=identity['pid'],round=r,**global_info,
            from_battle_tick=start_tick,to_battle_tick=stop_tick,native_from_qpc_s=at,native_to_qpc_s=stop,
            before_private_MiB=before,after_private_MiB=after,delta_private_MiB=after-before,
            native_phase_counts=phases,prior_choices=known_picks,
            native_enemy_spawns=histogram((v[b'model']+b'/'+v[b'model_path']+b'/reused='+v[b'reused']).decode() for v in starts),
            spells=histogram(v[b'spell'].decode() for v in casts), native_pickups=len(group(b'XP_PICKUP')),
            entered_choices=len(group(b'CHOICE_APPLIED')),unit_deaths=len(group(b'UNIT_DIED')),
            movement_modes=histogram(v[b'mode'].decode() for v in movement),
            player_x_first_last=pos(b'x'),player_y_first_last=pos(b'y'),
            enemies_minmax=[min(ints(counted,b'enemies')),max(ints(counted,b'enemies'))],
            projectiles_minmax=[min(ints(counted,b'projectiles')),max(ints(counted,b'projectiles'))],
            particles_minmax=[min(ints(counted,b'particles')),max(ints(counted,b'particles'))]))
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('current',type=Path,nargs='?')
    args=parser.parse_args()
    rows=obs(RAW,[1,7,8,9])
    if args.current:rows+=obs(args.current,[1])
    (OUT/'同拍角色怪潮术式与原生走位.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n','utf8')
    for r in rows:print(r['run'][:4],r['round'],r['from_battle_tick'],r['to_battle_tick'],r['enemies_minmax'],r['native_enemy_spawns'],r['spells'],r['delta_private_MiB'])
