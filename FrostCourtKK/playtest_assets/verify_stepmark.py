"""Recalculate the double-client step-mark room from the original Y3 event streams."""
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts
from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL='SP_005'
PICKS={
    1:['UG_008','SP_006','UG_008','SP_006','SP_011','SP_011','UG_008','SP_011','SP_006',SPELL,'UG_008',SPELL,'AU_072'],
    2:['UG_008','SP_006','UG_008','SP_003','SP_003','SP_007','UG_008','SP_006','SP_007','SP_006','UG_008','SP_003','AU_007'],
}

def read(path,run):
    rows=read_native_rows(path,run)
    def select(event,**fields):
        return [r for r in rows if r['event']==event and all(r.get(k)==str(v) for k,v in fields.items())]
    end=select('STEPMARK_END',owners=2,failures=0,cases=25)
    require(len(end)==1 and not select('STEPMARK_ERROR'),'Incomplete native room')
    seat=int(end[0]['client'])
    ready=select('READY',players=2,roster='1,2')
    require(ready and len({r['session'] for r in ready})==1,'No native session')
    cases=select('STEPMARK_CASE',**{'pass':1})
    named={r['name']:r for r in cases}
    require(len(cases)==len(named)==25,'Incomplete case set')
    require(len(select('STEPMARK_SEEK',to=2999))==1 and len(select('SEAL_OPEN',id='EV_002',count=3))==1
            and len(select('SEAL_END',id='EV_002',outcome='success',left=0))==1 and len(select('SEAL_SPAWN'))==3,'Normal seal event missing')
    for owner,expected in PICKS.items():
        applied=select('CHOICE_APPLIED',player=owner)
        require([x['option'] for x in applied]==expected and all(x['origin']=='ui' for x in applied),'Incorrect progression')
        offers=select('CHOICE_OFFER',player=owner,kind='imprint')
        require(len(offers)==1 and ('AU_072' in offers[0]['options'].split(','))==(owner==1),'Imprint ownership filter failed')
    clicks=select('CHOICE_NATIVE_PROBE',source=seat)
    require(len(clicks)==13 and all(x['button']==x['resolved'] and x['touch']=='0' for x in clicks),'Missing native card input')
    source=named['owner_walks_on_mark']
    inner,outer=source['inner'],source['outer']
    require(inner!=outer and float(source['owner_distance'])<=75.02 and float(named['peer_and_enemy_cannot_trigger']['peer_distance'])<=75.02,'Observed bodies never reached the trigger')
    require(named['return_same_mark']['pulses']=='1' and named['ordinary_expiry']['lifetime']=='40'
            and named['small_aftershock']['lifetime']=='40' and named['activated_mark_has_no_aftershock']['pulses']=='1','Wrong one-shot or expiry timing')
    revisited=named['return_same_mark']
    for leg,field in (('out','out_samples'),('back','back_samples')):
        walk=select('STEPMARK_WALK',leg=leg,area=source['area'])
        distances=[float(r['distance']) for r in walk]
        ticks=[int(r['tick']) for r in walk]
        require(len(walk)==int(revisited[field]) and len(walk)>=3 and ticks==list(range(ticks[0],ticks[-1]+1)),
                'Missing native movement samples')
        require(all(abs(float(r[k])-780)<.03 for r in walk for k in ('inner_hp','outer_hp')), 'Repeat visit caused damage')
        require(all((b-a)*(1 if leg=='out' else -1)>=-.03 for a,b in zip(distances,distances[1:])), 'Unexpected travel reversal')
        require((distances[0]<=75 and distances[-1]>=145) if leg=='out' else (distances[0]>=145 and distances[-1]<=55),
                'Native return did not cross the original mark')
    casts=select('AREA_CAST',spell=SPELL)
    expected=[('owner_contact',20,0,170,[inner,outer],[780,780]),
              ('expired',20,0,0,[],[]),('aftershock',22,85,85,[inner],[758]),
              ('owner_contact',22,85,170,[inner,outer],[736,758])]
    require(len(casts)==4,'Wrong number of marks')
    keys=[]
    for c,(reason,damage,stored,blast,targets,health) in zip(casts,expected):
        aid=c['id']
        require(c['source']=='1' and float(c['damage'])==damage and float(c['aftershock_radius'])==stored
                and float(c['trigger'])==75 and float(c['radius'])==170 and int(c['expires'])-int(c['tick'])==40,'Wrong cast snapshot')
        pulses=select('AREA_PULSE',spell=SPELL,id=aid)
        closes=select('AREA_END',spell=SPELL,id=aid,reason=reason)
        require(len(closes)==1 and len(pulses)==(reason!='expired'),'Repeated or missing explosion')
        if pulses:
            pulse=pulses[0]
            require(pulse['reason']==reason and pulse['pulse']=='1' and float(pulse['radius'])==blast
                    and pulse['activator']==('1' if reason=='owner_contact' else '0'),'Wrong blast source or size')
        hits=select('DAMAGE_APPLIED',spell=SPELL,cast=aid)
        require([x['target'] for x in hits]==targets,'Incorrect victims, order or repeat hit')
        for h,hp in zip(hits,health):
            require(h['relation']=='enemy' and h['source']=='1' and abs(float(h['actual'])-hp)<.03
                    and abs(float(h['amount'])-damage)<.03,'Incorrect enemy HP in native receipt')
            keys.append(h['key'])
    require(len(keys)==len(set(keys))==5,'Duplicate damage receipt')
    tracked={'STEPMARK_CASE','STEPMARK_WALK','STEPMARK_SEEK','XP_TEAM','XP_PICKUP','CHOICE_OFFER','CHOICE_APPLIED','AREA_CAST',
             'AREA_PULSE','AREA_END','DAMAGE_APPLIED','HIT_RESOLVED','SEAL_OPEN','SEAL_END'}
    timeline=[tuple(sorted((k,v) for k,v in r.items() if k!='client')) for r in rows if r['event'] in tracked]
    return seat,ready[0]['session'],timeline

@include_native_input_counts
def verify(folder,seats):
    folder=Path(folder)
    paths=sorted(folder.glob('lua_player*.log'))
    require(seats==len(paths)==2,'Expected two native client logs')
    clients=[read(p,folder.name) for p in paths]
    require({r[0] for r in clients}=={1,2} and clients[0][1:]==clients[1][1:],'Different session, ordering, battle tick or health')
    return {'run':folder.name,'seats':2,'cases_per_client':25,'matching_events_per_client':len(clients[0][2]),
            'native_card_inputs_per_client':13,'marks_per_client':4,'blasts_per_client':3,'enemy_damage_receipts':5,
            'unaugmented_expiry_damage':0,'owner_trigger_radius_cm':75,'contact_blast_radius_cm':170,'aftershock_radius_cm':85}

