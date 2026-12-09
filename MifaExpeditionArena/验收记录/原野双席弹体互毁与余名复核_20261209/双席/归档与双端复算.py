"""Recheck two independent Y3 raw logs, per-tick observations, original screenshots, and process cleanup."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import struct

HERE=Path(__file__).resolve().parent


def read_log(path,run,seat):
    rows=[]
    for line in path.read_text(encoding='utf-8',errors='replace').splitlines():
        if '[MIFA] ' not in line:
            continue
        r=dict(re.findall(r'([\w]+)=([^\s]+)',line.split('[MIFA] ',1)[1]))
        if r.get('run')==run and r.get('client')==str(seat):
            rows.append(r)
    return rows


def check_log(path,run,seat,baseline):
    rows=read_log(path,run,seat)
    def select(event,**kv):
        return [r for r in rows if r.get('event')==event and all(r.get(k)==str(v) for k,v in kv.items())]
    def one(event,**kv):
        found=select(event,**kv)
        assert len(found)==1,(seat,event,kv,len(found))
        return found[0]
    def pair(values):
        return [tuple(float(v) for v in val.split(',')) if val!='gone' else None for val in values]
    ready=one('READY')
    one('CROSS_CONFIG',baseline=int(baseline))
    end=one('CROSS_END',owners=2,failures=0)
    assert int(end['cases'])==len(select('CROSS_CASE',**{'pass':1}))
    result={}
    for label,other,offset in [('head','EN_012',0),('offset','EN_012',72),('same','EN_005',0)]:
        spawn=one('CROSS_CASE',name=label+'_spawn',**{'pass':1})
        ks=[spawn['a'],spawn['b']]
        assert ks[0]!=ks[1] and [spawn['kind1'],spawn['kind2']]==['EN_005',other]
        actors=[spawn['actor1'],spawn['actor2']]
        assert [one('ENEMY_CREATED',target=a)['kind'] for a in actors]==['EN_005',other]
        warns=[one('SPIT_WARN',key=k) for k in ks]
        fires=[one('SPIT_FIRE',key=k) for k in ks]
        ends=[one('SPIT_END',key=k) for k in ks]
        assert [r['source'] for r in fires]==actors and [r['target'] for r in fires]==['1','2']
        assert all(int(f['tick'])==int(w['tick'])+20 for f,w in zip(fires,warns))
        first=int(fires[0]['tick'])
        horizon=int(fires[0]['expires'])
        assert all(int(r['tick'])==first and int(r['expires'])==first+56 for r in fires)
        assert horizon==first+56 and float(fires[0]['dx'])>.999 and float(fires[1]['dx'])<-.999
        by_tick={}
        for r in select('CROSS_FRAME',stage=label):
            dt=int(r['dt'])
            assert r['a']==ks[0] and r['b']==ks[1] and int(r['tick'])==first+dt and dt not in by_tick
            by_tick[dt]=(pair([r['apos'],r['bpos']]),[float(r['hp1']),float(r['hp2'])])
        assert sorted(by_tick)==list(range(57)),(label,sorted(by_tick))
        start_hp=[float(spawn['hp1']),float(spawn['hp2'])]
        stop_hp=by_tick[56][1]
        marks={n:by_tick[n][0] for n in (0,5,7,8,9,12,24,25,56)}
        assert math.isclose(marks[0][1][0]-marks[0][0][0],384,abs_tol=.05)
        assert math.isclose(abs(marks[7][0][1]-marks[7][1][1]),offset*2,abs_tol=.05)
        assert math.isclose(marks[7][1][0]-marks[7][0][0],48,abs_tol=.05)
        impacts=[(float(e['x']),float(e['y'])) for e in ends]
        if not baseline and label=='head':
            assert [r['reason'] for r in ends]==['clash','clash']
            assert [r['detail'] for r in ends]==[ks[1],ks[0]] and all(r['hit']=='0' for r in ends)
            assert all(int(e['tick'])==first+8 for e in ends)
            assert math.isclose(math.dist(*impacts),24,abs_tol=.05)
            assert all(by_tick[dt][0]==[None,None] for dt in range(8,57))
            assert all(by_tick[dt][1]==start_hp for dt in range(57))
            assert not any(select('DAMAGE_APPLIED',key=k) for k in ks)
        else:
            assert marks[8][0][0]==marks[8][1][0] and marks[9][0][0]>marks[9][1][0]
            assert all(b is not None for b in marks[24]) and marks[25]==[None,None]
            for i,(k,e) in enumerate(zip(ks,ends)):
                assert e['reason']=='hit' and int(e['tick'])==first+25 and int(e['hit'])==i+1
                hit=one('DAMAGE_APPLIED',key=k)
                assert math.isclose(start_hp[i]-stop_hp[i],float(hit['hp_loss']),abs_tol=.02) and float(hit['hp_loss'])==8
                assert float(hit['hp_before'])==start_hp[i] and float(hit['hp_after'])==stop_hp[i]
        one('CROSS_CASE',name=label+'_result',**{'pass':1})
        receipt=one('CROSS_OWNER',stage=label,viewer=seat)
        assert float(receipt['hp'])==stop_hp[seat-1] and receipt['live']=='0'
        result[label]={'actor_ids':actors,'kinds':['EN_005',other],'shot_ids':ks,'warn_tick':int(warns[0]['tick']),
            'fire_tick':first,'original_expiry_tick':horizon,'end_tick':[int(r['tick']) for r in ends],
            'reason':[r['reason'] for r in ends],'detail':[r['detail'] for r in ends],'impact_positions':impacts,
            'hp_before':start_hp,'hp_at_expiry':stop_hp,'flight_samples':marks,'samples':len(by_tick)}
    return {'cases':int(end['cases']),'session':ready['session'],'scenarios':result}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('logs',type=Path)
    p.add_argument('captures',type=Path)
    p.add_argument('mode',choices=['baseline','production'])
    args=p.parse_args()
    logs=args.logs
    run=logs.name
    assert re.fullmatch('[0-9a-f]{32}',run)
    players=[]
    files=[]
    for i in (1,2):
        path,=logs.glob(f'lua_player{i:02}_*.log')
        assert path.name.endswith(f'_test_account{i}.log')
        result=check_log(path,run,i,args.mode=='baseline')
        players.append(result)
        files.append(path)
    assert players[0]==players[1],'clients disagree'
    for s in (1,2):
        for label in ('head','offset','same'):
            for stage in ('inbound','after'):
                path=args.captures/f'cross_{run}_p{s}_{label}_{stage}.png'
                with path.open('rb') as f:
                    assert f.read(8)==b'\x89PNG\r\n\x1a\n';f.seek(16)
                    assert struct.unpack('>II',f.read(8))==(1280,720);f.seek(-8,2)
                    assert f.read()==b'IEND\xaeB\x60\x82'
                files.append(path)
    cleanup=logs/'cleanup.json'
    status=json.loads(cleanup.read_bytes())
    assert status['remaining']==0 and status['verified_after_supervisor_cleanup'] and status['run']==run
    files.extend([cleanup,logs/'playtest-supervisor.log'])
    dest=HERE/('修前' if args.mode=='baseline' else '修后')/run
    dest.mkdir(parents=True,exist_ok=True)
    for file in files:
        shutil.copy2(file,dest/file.name)
    hashes={f.name:hashlib.sha256((dest/f.name).read_bytes()).hexdigest() for f in files}
    summary={'mode':args.mode,'run':run,'session':players[0]['session'],'accounts':['test_account1','test_account2'],'checks_each':[q['cases'] for q in players],
             'clients_agree':True,'scenarios':players[0]['scenarios'],'sha256':hashes}
    (dest/'实测复算.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf8')
    print(run,args.mode,summary['checks_each'],len(files))


if __name__=='__main__':
    main()

