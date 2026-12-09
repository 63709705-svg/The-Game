"""Archive a completed native four-seat supplementary comparison without touching game inputs."""
import argparse,csv,hashlib,importlib.util,json,re,shutil,sys
from collections import Counter
from pathlib import Path

def read_native(path):
    with path.open(encoding='utf-8-sig',errors='replace') as f:
        for line in f:
            if '[MIFA]' in line:
                yield dict(re.findall(r'(\w+)=([^\s]+)',line.split('[MIFA]',1)[1]))

def fields(event, keys):
    return [event.get(key) for key in keys.split()]

def horde_receipts(path):
    phases, exposure, setup, events, coords, births, files={},[],[],[],[],[],{}
    for r in read_native(path):
        e=r.get('event')
        if e.startswith('HORDE_PRIME_'):
            phases[e.removeprefix('HORDE_PRIME_')]=dict(r)
        if r.get('round')=='1' and e in ('EXPEDITION_SPAWN','CAST_COMMITTED','AREA_CAST','AREA_PULSE','XP_TEAM','HERO_REVIVED','UNIT_DIED','TRAINING_SAVE','TRAINING_PHASE'):
            exposure.append((e,r.get('selected'),r.get('result') or r.get('status')))
        if r.get('round')=='2':
            if e=='OVERLAP_BUILD':
                setup.append(fields(r,'seat orb mark vortex element max_hp'))
            if e=='OVERLAP_WAVE':
                files['wave']=fields(r,'tick x y ordinary_alive')
            if e=='READY':
                files['ready']=fields(r,'players roster hero_key')
            if e=='OVERLAP_CONFIG':
                files['config']=fields(r,'seats speed director hp witness_hp card_visible_ticks measure_active')
            tick=int(r['tick'])
            if 7199<=tick<=7358:
                if e=='ENEMY_SPAWN':
                    coords.append(fields(r,'tick point x y nearest alive cap kind'))
                if e=='EXPEDITION_SPAWN' and r.get('result')=='ok':
                    births.append(fields(r,'tick point alive_before selected online living cap slot pack ranged_alive'))
                if e in ('UNIT_DIED','XP_ORB_DROP','XP_ATTRACT','XP_TEAM'):
                    events.append(fields(r,'event tick'))
    return dict(prime=phases,first_actions=dict(Counter(e for e,_,_ in exposure)),
                first_kinds=dict(Counter(k for e,k,status in exposure if e=='EXPEDITION_SPAWN' and status=='ok')),
                saved=sum(e=='TRAINING_SAVE' and status=='saved' for e,k,status in exposure),
                measured_setup=setup,measured_wave=files['wave'],ready=files['ready'],measured_config=files['config'],
                spawned_before_7359=births,coordinates_before_7359=coords,death_or_xp_before_7359=events)

def archive(run, root):
    source=run.resolve()
    key=source.name
    assert re.fullmatch('[0-9a-f]{32}',key)
    raw=root/key
    report=json.loads((source/'performance/overlap-performance.json').read_text(encoding='utf8'))
    assert report['run']==key and report['players']==4
    exits=json.loads((source/'performance/seat_exits.json').read_text(encoding='utf8'))['seats']
    assert set(exits)=={'1','2','3','4'}
    assert all(s['code_before_job_cleanup']==s['code_after_job_cleanup']==0 for s in exits.values())
    assert len(list(source.glob('lua_player??_*.log')))==4
    raw.mkdir(parents=True,exist_ok=True)
    for p in list(source.glob('lua_player??_*.log'))+[source/'gpu.csv',source/'playtest-supervisor.log']+list((source/'performance').rglob('*')):
        if not p.is_file():continue
        dest=raw/p.relative_to(source);dest.parent.mkdir(parents=True,exist_ok=True)
        if not dest.is_file() or dest.stat().st_size!=p.stat().st_size or dest.read_bytes()!=p.read_bytes():
            shutil.copy2(p,dest)
    receipts={str(i):horde_receipts(p) for i,p in enumerate(sorted(raw.glob('lua_player??_*.log')),1)}
    base=receipts['1']
    for s in receipts.values():
        assert s['saved']==4 and all(s[k]==base[k] for k in ['first_actions','first_kinds','measured_setup','measured_wave','ready','measured_config','spawned_before_7359','coordinates_before_7359','death_or_xp_before_7359'])
    output=dict(run=key,exit_code=[s['code_before_job_cleanup'] for s in exits.values()],
                room=base,per_seat_prime={s:v['prime'] for s,v in receipts.items()})
    (root/(key+'-原生核对.json')).write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    game=Path.cwd()/'MifaExpeditionArena'
    sys.path[:0]=[str(game/'playtest_assets'),str(game)]
    import verify_multiplayer_overlap
    result=verify_multiplayer_overlap.verify(raw,4)
    (root/(key+'-完整玩法复核.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(key, base['prime']['BEGIN']['group'],base['first_actions'],base['first_kinds'],'second wave',base['measured_wave'],'4 exits')
    return raw

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room',type=Path);parser.add_argument('out',type=Path)
    args=parser.parse_args();archive(args.room,args.out)
