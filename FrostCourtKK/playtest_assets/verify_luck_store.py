"""Reconstruct RL_006 from native owner submissions, paid rerolls, physical chests and the actual luck used by rarity draws."""
import argparse
import json
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, ordered, require
from verify_omen import tier
from verify_relic_catalog import catalog
from verify_relic_chests import native_pick

SHARED=set("""LUCK_STORE_CATALOG LUCK_STORE_STATE LUCK_STORE_CHEST READY ROLE_SELECT XP_TEAM XP_LEVEL XP_REWARD_QUEUED
RELIC_POOL RELIC_ACQUIRED RELIC_SAVED_LUCK CHOICE_APPLIED CHOICE_REROLLED CHOICE_REROLL_SYNC CHOICE_INPUT_SYNC
COMMON_CARD_OFFER SPELL_UPGRADE_QUEUED TRAINING_PHASE TRAINING_LOCK""".split())


def check_chests(rows,viewer,size):
    items=['RL_006','RL_020'] if viewer==1 else ['RL_014','RL_004']
    owned=set()
    for index,(label,item) in enumerate(zip(('item','omen'),items),1):
        chest=f'ob014_{index}'
        spawned=one(rows,'CHEST_SPAWN',id=chest,source='natural')
        seeded=one(rows,'LUCK_STORE_CHEST',stage=label,chest=chest)
        opened=one(rows,'CHEST_END',id=chest,source='natural',outcome='opened',opener=1)
        pool=one(rows,'RELIC_POOL',player=viewer,chest=chest,seats=size,source='natural')
        legal=catalog(rows,'LUCK_STORE_CATALOG',15,size)-owned
        require(set(pool['pool'].split(','))==legal and item in legal, 'Incorrect ordinary chest eligibility')
        seen=one(rows,'LUCK_STORE_PANEL',seat=viewer,kind='relic',stage=label,reward=pool['reward'])
        require(seen['cards']==pool['options'] and item in seen['cards'].split(','),'Native chest panel lost the selected item')
        picked=native_pick(rows,viewer,pool['reward'])
        require(picked['option']==item,'Unexpected ordinary chest selection')
        acquired=one(rows,'RELIC_ACQUIRED',player=viewer,chest=chest,option=item,origin='choice')
        ordered(spawned,seeded,opened,pool,seen,picked,acquired)
        owned.add(item)
    require(len(events(rows,'CHEST_SPAWN'))==2 and len(events(rows,'RELIC_ACQUIRED'))==2*size,'Unexpected chest or award')


def inspect(rows,seat,size):
    last=7 if size==2 else 17
    redraw_level=4 if size==2 else 16
    benefits={}
    ordinary=events(rows,'XP_REWARD_QUEUED',player=seat)
    require([(int(r['round']),int(r['level'])) for r in ordinary]==[(1,n) for n in range(2,last+1)]+([(2,2)] if size==2 else []),
            'Unexpected team upgrade order')
    lucky=seat==1
    charged=1
    balance=charged
    confirmed=[]
    levels={}
    for reward in ordinary:
        level,round_id=int(reward['level']),int(reward['round'])
        rid=reward['reward']
        label='restart_level' if round_id==2 else 'pre_item' if level==2 else f'level{level}'
        if round_id==2:
            balance=charged
        expected_redraw=round_id==1 and level==redraw_level and lucky
        held=lucky and round_id==1 and level>=3
        initial=one(rows,'LUCK_STORE_PANEL',stage=label,seat=seat,reward=rid,kind='level',rev=1,rerolls=balance)
        hand=initial
        if round_id==1 and level==redraw_level:
            if lucky:
                balance-=1
                paid=one(rows,'CHOICE_REROLLED',player=seat,reward=rid,revision=2,before=1,after=0)
                ack=one(rows,'CHOICE_REROLL_SYNC',source=seat,reward=rid,reason='rerolled',accepted=1)
                stale=one(rows,'CHOICE_INPUT_SYNC',source=seat,reward=rid,reason='stale_offer',accepted=0)
                ordered(initial,paid,ack,stale)
            hand=one(rows,'LUCK_STORE_PANEL',stage='redrawn',seat=seat,reward=rid,kind='level',rev=1+int(lucky),rerolls=balance)
            if not lucky:
                require(hand['cards']==initial['cards'] and hand['rev']==initial['rev'],'Paid redraw changed teammate hand')
        picked=native_pick(rows,seat,rid)
        require(picked['batch']==reward['batch'] and picked['option'] in hand['cards'].split(',') and picked['option'] not in ('UG_013','UG_012'),
                'Wrong hand or uncontrolled luck/XP upgrade')
        ordered(reward,initial,picked)
        if held:
            confirmed.append(rid)
        benefits[rid]=(held,balance,int(expected_redraw))
        levels[(round_id,level)]=rid
    receipts=events(rows,'RELIC_SAVED_LUCK',player=seat)
    require([r['reward'] for r in receipts]==confirmed,'Duplicate, missing, early, child, or cross-round stack calculation')
    require(len(events(rows,'CHOICE_REROLLED'))==1,'Unexpected reroll count')
    if size==1:
        unchanged=one(rows,'CHOICE_REROLL_SYNC',source=1,reward=levels[1,14],reason='no_alternative',accepted=0)
        ordered(unchanged,one(rows,'LUCK_STORE_STATE',stage='unspent',seat=1,saved=10))
        one(rows,'RELIC_SAVED_LUCK',player=1,reward=levels[1,14],redraw=0,rerolls=1)
    require(not any(r['origin']!='ui' for r in events(rows,'CHOICE_APPLIED')),'A choice timed out or bypassed native UI')
    replayed=one(rows,'XP_REWARD_QUEUED',player=1,round=1,level=3)
    one(rows,'CHOICE_INPUT_SYNC',source=1,accepted=1,reason='already_submitted',reward=replayed['reward'])
    excludes=events(rows,'SPELL_UPGRADE_QUEUED',player=seat)
    require(any(r['parent']==levels[1,5] for r in excludes),'No real new-spell follow-up at level five')
    for child in excludes:
        native_pick(rows,seat,child['reward'])
    held=omen=False
    stored=0
    before_omen_rolls,after_omen_rolls=[],[]
    have_committed=set()
    snapshots={}
    for row in rows:
        event=row['event']
        if event=='TRAINING_PHASE' and row['phase']=='prepare':
            held=omen=False
            stored=0
        elif event=='RELIC_ACQUIRED' and int(row['player'])==seat:
            held=held or row['option']=='RL_006'
            omen=omen or row['option']=='RL_020'
        elif event=='CHOICE_APPLIED' and int(row['player'])==seat:
            rid=row['reward']
            require(rid not in have_committed,'Same award applied twice')
            have_committed.add(rid)
        elif event=='RELIC_SAVED_LUCK' and int(row['player'])==seat:
            rid=row['reward']
            eligible,remaining,used=benefits[rid]
            require(held and eligible and row['origin']=='ui' and rid in have_committed and int(row['before'])==stored,
                    'Stack before initial commit or incorrect previous state')
            require(int(row['rerolls'])==remaining and int(row['redraw'])==used,'Wrong paid reroll state')
            stored=min(10,stored+int(remaining>0 and used==0))
            require(int(row['after'])==stored and float(row['raw_luck'])==2+stored and float(row['luck'])==(0 if omen else 2+stored),
                    'Stored or effective luck differs from a replay of original, unredrawn upgrades')
        elif event=='COMMON_CARD_OFFER' and int(row['player'])==seat:
            expected=0 if omen else 2+stored
            roll=int(row['roll'])
            require(float(row['luck'])==expected and int(row['tier'])==tier(expected,roll),'Actual card rarity used the wrong luck')
            (after_omen_rolls if omen else before_omen_rolls).append(expected)
        elif event=='LUCK_STORE_STATE' and int(row['seat'])==seat:
            require((int(row['saved']),int(row['held']),int(row['omen']),float(row['raw']),float(row['luck']),int(row['allowance']))==
                    (stored,int(held),int(omen),2+stored,0 if omen else 2+stored,charged),'Build snapshot disagrees with native award history at '+row['stage'])
            snapshots[row['stage']]={'stored':stored,'raw':int(float(row['raw'])),'effective':int(float(row['luck']))}
    if lucky:
        require(snapshots['item']['stored']==0 and snapshots['accepted_once']['stored']==snapshots['duplicate']['stored']==1,'Acquisition or replay gave luck')
        require(snapshots['level5']==snapshots['level5_child1'],'A non-level reward counted twice')
        require([snapshots[f'level{lv}']['stored'] for lv in range(3,last+1)]==
                ([1,1,1,1,1] if size==2 else [1,2,3,4,5,6,7,8,9,10,10,10,10,10,10]),'Missing cap or spent-reroll stage')
        require(snapshots['omen']['stored']==(1 if size==2 else 5) and snapshots['omen']['effective']==0,'Acquiring RL_020 damaged stored luck')
        require(max(before_omen_rolls)>2 and after_omen_rolls and set(after_omen_rolls)=={0},
                'Missing natural offers demonstrating stored luck and clamped effective luck')
    else:
        require(all(s=={'stored':0,'raw':2,'effective':2} for s in snapshots.values()),'Teammate luck changed')
    if size==2:
        result=one(rows,'TRAINING_LOCK',round=1,outcome='loss',reason='all_down')
        restart=one(rows,'LUCK_STORE_STATE',stage='restart',seat=seat,round=2,held=0,omen=0,saved=0)
        ordered(result,restart,one(rows,'LUCK_STORE_STATE',stage='restart_level',seat=seat,round=2,held=0,omen=0,saved=0))
    return {'stages':snapshots,'relic_decisions':len(receipts),'independent_child_choices':len(excludes),
            'luck_used_by_natural_offers_before_omen':sorted(set(before_omen_rolls)),
            'luck_used_by_natural_offers_after_omen':sorted(set(after_omen_rolls))}


def verify(folder,suite):
    folder=Path(folder)
    size={'luckstoresolo':1,'luckstorepair':2}[suite]
    logs=sorted(folder.glob('lua_player??_*.log'))
    require(len(logs)==size,'Wrong client log count')
    owners,previous={},None
    for seat,path in enumerate(logs,1):
        rows=load(path,suite.upper())
        end=one(rows,suite.upper()+'_END',failures=0,owners=size)
        rows=[r for r in rows if r['_index']<=end['_index']]
        require(rows[0]['client']==str(seat) and rows[0]['run']==folder.name and not events(rows,'CHEST_FIXTURE_POOL'),'Wrong run or test-only relic pool')
        check_chests(rows,seat,size)
        owners[seat]=inspect(rows,seat,size)
        cases=events(rows,suite.upper()+'_CASE')
        require(len(cases)==int(end['cases']) and all(r['pass']=='1' for r in cases),'Native scenario failed')
        comparable=[{k:v for k,v in r.items() if k not in ('_index','client')} for r in rows if r['event'] in SHARED]
        require(previous is None or previous==comparable,'Authoritative events differ between clients')
        previous=comparable
    return {'passed':True,'suite':suite,'room':folder.name,'cases_per_seat':len(cases),'shared_events':len(previous),'owners':owners}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('suite',choices=('luckstoresolo','luckstorepair'))
    parser.add_argument('folder',type=Path)
    parser.add_argument('--out',type=Path)
    args=parser.parse_args()
    report=json.dumps(verify(args.folder,args.suite),ensure_ascii=False,indent=2)
    if args.out: args.out.write_text(report+'\n',encoding='utf8')
    print(report)
