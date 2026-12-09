"""Archive and reconcile the ordinary one-seat run by native timeline, award identifier and screenshot."""
import argparse
import hashlib
import json
import math
import re
import shutil
import struct
from pathlib import Path


def verify(folder, captures, control_until_return=False):
    run=folder.name
    log,=folder.glob('lua_player*.log')
    raw=log.read_text(encoding='utf-8-sig',errors='replace')
    assert '[MIFA_ACCESS] entry=ordinary reason=no_test_request' in raw
    assert 'stack traceback:' not in raw and '[error]' not in raw.lower()
    rows=[]
    for line in raw.splitlines():
        if '[MIFA] ' in line:
            row=dict(re.findall(r'(\w+)=([^\s]+)',line.partition('[MIFA] ')[2]))
            assert row['run']==run and row['client']=='1'
            rows.append(row)
    def select(event,**fields):
        return [r for r in rows if r['event']==event and all(r.get(k)==str(v) for k,v in fields.items())]
    def one(event,**fields):
        copy=select(event,**fields)
        assert len(copy)==1,(event,fields,len(copy))
        return copy[0]
    a=one('READY',round=1,mode='manual',players=1,roster=1)
    assert select('META_NATIVE_PROBE',action='CH_001',player=1,round=1)
    one('ROUND_INPUT_SYNC',action='start',origin='ui',source=1,accepted=1,round=1)
    if not control_until_return:
        assert a['session']==one('READY',round=2,mode='manual',players=1,roster=1)['session']
        one('ROUND_INPUT_SYNC',action='start',origin='ui',source=1,accepted=1,round=2)
    samples=[int(r['sample']) for r in select('RITE_SOLO_CLOCK')]
    seeks=select('RITE_SOLO_FIXTURE_SEEK')
    deadline=bool(select('RITE_SOLO_ARMED'))
    if seeks:
        assert len(seeks)==(2 if deadline else 1) and all(r['to']=='7990' and int(r['from'])<120 for r in seeks) and samples==[8000]
    else:
        assert samples==list(range(1000,8001,1000))
    op=one('FIRE_RITE_OPEN',round=1,tick=8000,total=2,participants=1,radius=300,deadline=9200)
    center=[float(op['x']),float(op['y'])]
    kills=select('FIRE_RITE_KILL',round=1)
    assert [r['collected'] for r in kills]==['1','2'] and len(select('FIRE_RITE_END'))==(2 if deadline else 1)
    result=one('FIRE_RITE_END',outcome='success',total=2,collected=2)
    deaths=[]
    for row in [r for r in select('FIRESOLO_CASE',round=1) if r['name'].startswith('corpse_') or r['name']=='last_death_success']:
        one('UNIT_DIED',round=1,source=1,target=row['target'],team='enemy',tick=row['death_tick'])
        difference=int(row['after'])-int(row['before'])
        assert len(select('FIRE_RITE_KILL',round=1,target=row['target'],tick=row['death_tick']))==difference
        radius=math.dist(center,[float(row['x']),float(row['y'])])
        assert abs(radius-float(row['radius']))<.002
        deaths.append({k:row[k] for k in ('target','x','y','radius','before','after','death_tick')})
    assert len(deaths)==3 and abs(float(deaths[0]['radius'])-301)<.002 and abs(float(deaths[1]['radius'])-300)<.002
    assert [(r['before'],r['after']) for r in deaths]==[('0','0'),('0','1'),('1','2')]
    timing=[]
    if deadline:
        one('FIRE_RITE_OPEN',round=2,tick=8000,total=2,participants=1,deadline=9200)
        for n,radius,status,after in [(1,275,'success',2),(2,301,'timeout',1)]:
            armed=one('RITE_SOLO_ARMED',round=n,tick=9199,radius=radius,source=1,collected=1)
            cast=one('CAST_COMMITTED',round=n,tick=9199,source=1,target=armed['target'],key=armed['key'])
            death=one('UNIT_DIED',round=n,tick=9200,source=1,target=armed['target'],team='enemy')
            local=one('FIRESOLO_CASE',round=n,tick=9200,name='last_death_'+status,target=armed['target'])
            assert abs(float(local['radius'])-radius)<.002 and int(local['after'])==after
            assert len(select('FIRE_RITE_KILL',round=n,tick=9200,target=armed['target']))==int(n==1)
            one('FIRE_RITE_END',round=n,tick=9200,outcome=status,collected=after,total=2)
            timing.append({'round':n,'target':armed['target'],'cast':cast['key'],'spell':cast['spell'],'cast_tick':9199,
                'death_tick':int(death['tick']),'death_point':[float(local['x']),float(local['y'])],'distance_cm':float(local['radius']),
                'before':1,'after':after,'outcome':status})
        assert not select('FIRE_RITE_REWARD_QUEUED',round=2) and not select('CHOICE_APPLIED',round=2)
        one('FIRESOLO_CASE',round=2,name='outside_at_deadline_no_award')
    award=one('FIRE_RITE_REWARD_QUEUED',round=1,player=1,tick=result['tick'])
    assert len(select('FIRE_RITE_REWARD_QUEUED'))==1 and len(select('CHOICE_APPLIED',reward=award['reward']))==1
    received=one('CHOICE_APPLIED',origin='ui',reward=award['reward'],player=1)
    own=one('CHOICE_NATIVE_PROBE',reward=award['reward'],source=1)
    assert own['button']==own['resolved']
    one('FIRESOLO_CASE',name='no_second_award',reward=award['reward'])
    if control_until_return:
        assert not seeks and 'owner_timeout' not in raw
        error=one('FIRESOLO_ERROR')
        assert 'camp_2_P1' in error['detail'] and not select('READY',round=2)
        one('FIRESOLO_CASE',name='old_ring_retired')
    else:
        one('FIRESOLO_CASE',name='reopen_clear',round=2)
        back=one('FIRESOLO_CASE',name='back')
        if back['via']=='native_button':
            one('ROUND_INPUT_SYNC',action='return',origin='ui',accepted=1,round=1)
        else:
            one('RITE_SOLO_RETURN_FALLBACK',accepted='true')
    ending=one('FIRESOLO_END',owners=1,failures=int(control_until_return))
    cases=select('FIRESOLO_CASE')
    assert len(cases)==int(ending['cases']) and all(r['pass']=='1' for r in cases)
    cleanup=json.loads((folder/'cleanup.json').read_text(encoding='utf-8-sig'))
    assert cleanup['run']==run and cleanup['verified_after_supervisor_cleanup'] and cleanup['remaining']==0
    files=[log,folder/'cleanup.json',folder/'playtest-supervisor.log']
    dimensions={}
    geometry={}
    labels=('open','rim','awards') if control_until_return else ('open','rim','awards','restart')
    if seeks:
        labels += ('far','after')
        one('FIRESOLO_CASE',name='success_retires_ring')
        for stage in ('open','far'):
            projection=one('RITE_RING_PROJECTED',stage=stage)
            assert len(projection['points'].split('|'))==48 and min(float(projection[k]) for k in ('rx','ry'))>0
            geometry[stage]={'origin':'bottom_left','viewport':list(map(int,projection['viewport'].split('x'))),
                             'center':[float(projection['cx']),float(projection['cy'])],
                             'half_extents':[float(projection['rx']),float(projection['ry'])],
                             'vertices':[list(map(float,point.split(','))) for point in projection['points'].split('|')]}
    if deadline:
        labels+=('timeout',)
    for label in labels:
        png=captures/f'firesolo_{run}_p1_{label}.png'
        data=png.read_bytes()
        assert data[:8]==b'\x89PNG\r\n\x1a\n' and data[-8:]==b'IEND\xaeB\x60\x82'
        dimensions[label]=struct.unpack('>II',data[16:24])
        assert min(dimensions[label])>0
        files.append(png)
    dest=Path(__file__).resolve().parent/run
    dest.mkdir(exist_ok=True)
    for p in files:
        shutil.copy2(p,dest/p.name)
    evidence={'run':run,'entry':'ordinary','participants':1,'clock':samples,'clock_seek':seeks,'return_and_reopen':not control_until_return,'center':center,'deaths':deaths,
              'success_tick':result['tick'],'award':{k:received[k] for k in ('player','batch','reward','option','origin','before','after')},
              'cases':len(cases),'return_route':None if control_until_return else back['via'],
              'captures':dimensions,'projected_ring':geometry,'deadline_pair':timing,'sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
    (dest/'solo_results.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    return evidence


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('captures',type=Path)
    p.add_argument('--control-until-return',action='store_true',help='archive the natural control only through the confirmed first native reward')
    a=p.parse_args()
    print(json.dumps(verify(a.folder,a.captures,a.control_until_return),ensure_ascii=False,indent=2))
