"""Reconcile real shard awards, same-tick merges, native pickup particles and choice pauses."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re

HEADER=re.compile(r'\[MIFA\] client=(\d+) round=(\d+) mode=\S+ tick=(\d+) event=(\w+)')
FIELDS=re.compile(r'\b(\w+)=([^\s]+)')


def summary(rows):
    named=Counter()
    for r in rows:
        if r['removed']:
            branch='removed_alive'
        elif r['exists']:
            branch='skipped_already_retired_generation'
        else:
            branch='skipped_no_live_handle'
        named[branch]+=1
        group='with_pause' if r['menu_ticks'] else 'without_pause'
        named[group+'_'+branch]+=1
        named['reason_'+r['reason']]+=1
        if r['born_handle'] is not None:
            if not r['born_handle']: named['missing_handle_at_birth']+=1
            elif not r['born_live']: named['handle_not_live_at_birth']+=1
            if not r['retire_handle']: named['missing_handle_at_retire']+=1
            if r['born_live'] and not r['exists']:named['confirmed_live_at_birth_then_unavailable']+=1
    return {'groups':len(rows),'shards':sum(len(r['ids']) for r in rows),'branches':dict(named)}


def seat_data(path,run):
    awards=defaultdict(list); physical=set(); births={}; retired={}; pauses=[]; open_menu=None
    flags={}; results=[]; selected_run=False; first_round=None
    for line_no,line in enumerate(path.open(encoding='utf-8-sig',errors='replace'),1):
        m=HEADER.search(line)
        if not m:continue
        seat,round_id,tick,event=m.groups(); round_id=int(round_id); tick=int(tick)
        if event not in ('XP_PICKUP','PICKUP_FX_BORN','PICKUP_FX_RETIRE','CHOICE_WORLD','NATURAL_MARK','NATURAL_RESULT','NATURAL_ACCOUNT','TRAINING_LOCK','NATURAL_END') and not event.endswith('_END'):continue
        f=dict(FIELDS.findall(line))
        if f.get('run')!=run:raise ValueError(f'foreign run: {path.name}:{line_no}')
        selected_run=True
        if event=='XP_PICKUP':
            first_round=round_id if first_round is None else first_round
            key=(round_id,tick,int(f['player']))
            if (round_id,f['id']) in physical:raise ValueError('a shard was awarded twice')
            physical.add((round_id,f['id'])); awards[key].append((line_no,f['id']))
        elif event in ('PICKUP_FX_RETIRE','PICKUP_FX_BORN'):
            player,born=int(f['player']),int(f['born'])
            key=(round_id,born,player)
            if key not in awards:
                # Some test paths reset the round marker before clearing the old view.
                older=[k for k in awards if k[0]<round_id and k[1:]==(born,player) and k not in retired]
                if len(older)!=1:raise ValueError(f'no unique pickup group for {event} {path.name}:{line_no}')
                key=older[0]
            target=retired if event=='PICKUP_FX_RETIRE' else births
            if key in target:raise ValueError('duplicate '+event+' '+str(key))
            target[key]=(line_no,round_id,tick,f)
        elif event=='CHOICE_WORLD':
            if f['paused']=='1':
                if open_menu:raise ValueError('nested world pause')
                open_menu={'tick':tick,'round':round_id,'open_line':line_no}
                pauses.append(open_menu)
            else:
                if not open_menu or (open_menu['round'],open_menu['tick'])!=(round_id,tick):raise ValueError('pause mismatch')
                open_menu['close_line']=line_no;open_menu=None
        elif event=='NATURAL_MARK' and f.get('source_event')=='CHOICE_WORLD':
            if not pauses or pauses[-1]['tick']!=tick:raise ValueError('unpaired QPC pause marker')
            side='open' if f['paused']=='1' else 'close'
            pauses[-1][side+'_qpc']=int(f['counter_ns'])/1e9
        elif event=='TRAINING_LOCK':
            results.append({k:f[k] for k in ('tick','outcome','reason','level','kills') if k in f})
        elif event=='NATURAL_ACCOUNT' and f.get('seat')==seat:flags['own_account_readback']=f.get('balance')
        elif event=='NATURAL_RESULT' and f.get('seat')==seat:flags['own_result']=f.get('outcome')
        elif event.endswith('_END') and 'failures' in f:flags[event]=f['failures']
    if not selected_run or not retired or open_menu:raise ValueError('incomplete trace or missing audit')
    if set(retired)!=set(awards):raise ValueError(f'unretired groups {set(awards)-set(retired)}')
    if births and set(births)!=set(awards):raise ValueError('missing diagnostic birth')
    rows=[]
    for key,(line_no,round_id,tick,f) in retired.items():
        round_born,born,player=key
        award_line=awards[key][0][0]; own_birth=births.get(key); birth_line=own_birth[0] if own_birth else award_line
        if not award_line<=birth_line<line_no:raise ValueError('out-of-order lifecycle')
        if f['battle_tick']!=str(tick):raise ValueError('retire tick mismatch')
        exists=int(f['native_exists']);removed=int(f['removed']);reason=f['reason']
        if exists not in (0,1) or removed not in (0,1) or removed>exists or reason not in ('age','reset'):raise ValueError('invalid release result')
        if reason=='age' and (round_born!=round_id or tick%2 or tick-born not in (20,21)):raise ValueError('unexpected age retirement')
        cross=[p for p in pauses if p['round']==round_born and birth_line<p['open_line'] and p['close_line']<line_no]
        total_pause=sum(p['close_qpc']-p['open_qpc'] for p in cross) if all('close_qpc' in p and 'open_qpc' in p for p in cross) else None
        bh=bl=rh=None
        if own_birth:
            bh,bl,rh=(int(f[name]) for name in ('born_handle','born_live','retire_handle'))
            if (bh,bl)!=(int(own_birth[3]['born_handle']),int(own_birth[3]['born_live'])) or bl>bh or exists>rh:raise ValueError('inconsistent lifetime observations')
        rows.append(dict(round=round_born,retire_round=round_id,born=born,player=player,retire=tick,reason=reason,
              exists=exists,removed=removed,born_handle=bh,born_live=bl,retire_handle=rh,
              ids=[v for _,v in awards[key]],pickup_line=award_line,birth_line=own_birth[0] if own_birth else None,retire_line=line_no,
              menu_ticks=[p['tick'] for p in cross],menu_already_releasing_same_tick=[p['tick'] for p in pauses if p['round']==round_id and p['tick']==tick and line_no<p['open_line']],
              pause_ms=round(total_pause*1000,3) if total_pause is not None else None))
    rows.sort(key=lambda r:(r['round'],r['born'],r['player']))
    prefix=[r for r in rows if r['round']==first_round and r['retire_round']==first_round and r['retire']<=1960]
    born_prefix=[r for r in rows if r['round']==first_round and r['born']<=1960]
    return {'source_log':path.name,'flags':flags,'results':results,'row_count':len(rows),'physical_shards':len(physical),
            'merged_shard_awards':len(physical)-len(rows),'schema':'birth_and_retire' if births else 'retire_only',
            'pause_windows':pauses,'full':summary(rows),'retired_through_tick_1960':summary(prefix),
            'born_through_tick_1960':summary(born_prefix),'rows':rows}


def main(room,out):
    seats={p.name[10:12]:seat_data(p,room.name) for p in sorted(room.glob('lua_player??_*.log'))}
    if set(seats) not in ({'01'},{'01','02','03','04'}):raise ValueError(f'unexpected seats {list(seats)}')
    ref=next(iter(seats.values())); timeline=lambda data:[(r['round'],r['born'],r['player'],r['ids'],r['retire_round'],r['retire'],r['reason'],r['menu_ticks']) for r in data['rows']]
    if any(timeline(data)!=timeline(ref) for data in seats.values()):raise ValueError('seat logical lifecycle disagreement')
    if len(seats)==4 and any(d['flags'].get('NATURAL_END')!='0' or 'own_result' not in d['flags'] or 'own_account_readback' not in d['flags'] for d in seats.values()):raise ValueError('four-seat conclusion not complete')
    consensus=Counter(); disagreements=[]
    for i,row in enumerate(ref['rows']):
        branch=''.join(str(d['rows'][i]['removed']) for d in seats.values());consensus[branch]+=1
        if len(set(branch))>1:disagreements.append([row['round'],row['born'],row['player'],branch]);
    result={'run':room.name,'actors':list(seats),'evidence_scope':'Per logical pickup group keyed by round, battle birth tick and collecting player. Removed means the guarded Lua call returned. No native allocator/free trace or raw handle identity is emitted.',
            'group_results_by_seat_order':dict(consensus),'branch_disagreements':disagreements,'seats':seats}
    src=room/'实测版本'/'mifa_growth_view.lua'
    if src.exists():result['archived_growth_view_sha256']=hashlib.sha256(src.read_bytes()).hexdigest()
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'run':room.name,'groups':ref['row_count'],'physical':ref['physical_shards'],'by_seat':{s:d['full'] for s,d in seats.items()},'branches':consensus},ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('room',type=Path);parser.add_argument('out',type=Path)
    args=parser.parse_args();main(args.room,args.out)
