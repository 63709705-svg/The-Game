"""Join WS read brackets, within-run page addresses, native gameplay brackets, and independent heap event stacks."""
from argparse import ArgumentParser
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
from pathlib import Path
from statistics import median
import csv
import json
import re
import runpy

here=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def dump(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def save(p,rows):
    with p.open('w',encoding='utf-8-sig',newline='')as s:
        w=csv.DictWriter(s,rows[0]);w.writeheader();w.writerows(rows)
def full_counts(xs):return dict(Counter(xs).most_common())

def window_controls(rows, heaps, tags, left, right, primary, secondary):
    """Compare exact stack IDs inside the new-page brackets with all other time in the same scan interval."""
    result={}
    for label,sites in [('game',[primary]),('driver',[secondary]),('either',[primary,secondary])]:
        selected=[r for r in rows if r['pc'] in sites and r['distinct_new_pages']]
        tids={r['tid'] for r in selected}
        assert len(tids)==1
        tid=next(iter(tids))
        merged=[]
        for lo,hi in sorted({(r['from_QPC_s'],r['to_QPC_s']) for r in selected}):
            if merged and lo<=merged[-1][1]:
                merged[-1][1]=max(merged[-1][1],hi)
            else:
                merged.append([lo,hi])
        starts=[lo for lo,hi in merged]
        scores={k:Counter() for k in ('inside','outside')}
        for q,sid,_ in heaps[tid]:
            if not left<=q<=right:continue
            i=bisect_right(starts,q)-1
            section='inside' if i>=0 and q<=merged[i][1] else 'outside'
            scores[section][sid]+=1
        totals={}
        for k,sigs in scores.items():
            named=Counter()
            for sid,n in sigs.items():
                for feature in tags[sid]:
                    named[feature]+=n
            totals[k]=dict(events=sum(sigs.values()),exact_stack_ids=len(sigs),named=dict(named),by_stack=dict(sigs))
        result[label]=dict(thread=tid,ws_read_batches=len({r['batch'] for r in selected}),
            interval_seconds=sum(hi-lo for lo,hi in merged),merged_QPC_s=merged,totals=totals,
            exact_ids_exclusive_to_inside={s:dict(events=n,traits=tags[s]) for s,n in scores['inside'].items() if s not in scores['outside']})
    return result

def compare_choice_requests(rows, known_rows, edges, clock, driver):
    checks=[]
    cocos='heap_expand_game_stack_2'
    for r in rows:
        if r['pc']!=driver:continue
        level=int(r['gameplay_relation'].removeprefix('possible_menu_'))
        center=edges[f'r1.level{level}','CHOICE_OPEN']['upper_QPC_s']
        selected=[e for e in known_rows if e['kind']==cocos and abs(int(e['qpc'])/clock-center)<=.2]
        assert len(selected)==31 and sum(int(e['size_B']) for e in selected)==965973
        overlap=[e for e in selected if r['from_QPC_s']<=int(e['qpc'])/clock<=r['to_QPC_s']]
        checks.append(dict(level=level,batch=r['batch'],game_ui_tids=sorted({int(e['tid']) for e in selected}),
            ws_tid=r['tid'],cocos_begin_qpc=int(selected[0]['qpc']),cocos_end_qpc=int(selected[-1]['qpc']),
            all_control_requests=len(selected),in_ws_bracket=len(overlap),in_ws_bracket_B=sum(int(e['size_B']) for e in overlap)))
    return checks

def gameplay(room,lo,hi):
    focus={'CHOICE_OFFER','CHOICE_OPEN','CHOICE_CLOSE','CHOICE_INPUT_SENT','CHOICE_APPLIED','CHOICE_WORLD',
           'CAST_COMMITTED','AREA_CAST','UNIT_DIED','EXPEDITION_SPAWN','FEEDBACK_AUDIO','XP_PICKUP',
           'BOSS_ATTACK','ENEMY_CREATED','ORB_HIT','DAMAGE_APPLIED'}
    anchors=[];native=[];samples=[]
    for j,line in enumerate(next(room.glob('lua_player01_*.log')).open(encoding='utf8'),1):
        if '[MIFA] ' not in line:continue
        s=line.split('[MIFA] ',1)[1]
        fields=dict(re.findall(r'\b(\w+)=([^\s]+)',s))
        assert fields['run']==room.name
        ev=fields['event'];q=int(fields['counter_ns'])/1e9 if 'counter_ns' in fields else None
        if q is not None:
            anchors.append((j,q))
            if ev=='SOAK30_SAMPLE':samples.append((q,fields['phase'],int(fields['tick'])))
        if ev in focus:native.append((j,line[1:20],fields))
    aq=[v[0]for v in anchors]
    assert all(a[1]<=b[1] for a,b in zip(anchors,anchors[1:]))
    selected=[];edges={}
    for j,wall,v in native:
        a=bisect_left(aq,j);b=bisect_right(aq,j)-1
        if b<0 or a==len(anchors):continue
        left,right=anchors[b][1],anchors[a][1]
        if right<lo or left>hi:continue
        event=dict(line=j,wall_stamp=wall,round=int(v['round']),tick=int(v['tick']),event=v['event'],
            lower_QPC_s=left,upper_QPC_s=right,batch=v.get('batch',''),
            action=v.get('kind',v.get('spell',v.get('paused',v.get('option','')))))
        selected.append(event)
        if v['event'] in ('CHOICE_OPEN','CHOICE_CLOSE','CHOICE_INPUT_SENT'):
            edges[v['batch'],v['event']]=event
    return selected,edges,[(q,p,t)for q,p,t in samples if lo-2<=q<=hi+2]

def analyze(room):
    perf=room/'performance';ws=read(perf/'late-ws-first-touch.json')
    hs=read(here/'触页线程堆事件原始栈与覆盖.json');clock=hs['clock_hz']
    assert hs['run']==ws['run']==room.name and hs['pid']==ws['pid']
    primary='Game_x64h.exe+0x329e01b';secondary='nvwgf2umx.dll+0xeac153'
    maps=runpy.run_path(str(here.parents[3]/'回营内存/13_已有堆栈与分配来源/复算新增提交页的触页指令.py'))['masks']
    snaps=[read(perf/f'natural-regions-{s}.json') for s in ('field_start','field_end','returned_camp')]
    assert all(s['creation_filetime']==ws['creation_filetime'] and s['pid']==ws['pid'] and s['run']==room.name for s in snaps)
    left,right=snaps[0]['scan_end_qpc_s'],snaps[1]['scan_start_qpc_s']
    old,end,returned=map(maps,snaps);cap=33554432
    gain={t:m&~old.get(t,(cap,0))[1] for t,(size,m)in end.items() if size==cap and old.get(t,(cap,0))[0]==cap}
    retained={t:m&returned.get(t,(cap,0))[1] for t,m in gain.items() if returned.get(t,(cap,0))[0]==cap}
    native,edges,lua_samples=gameplay(room,left,right)
    menus={level:[edges[f'r1.level{level}',k]for k in ('CHOICE_OPEN','CHOICE_INPUT_SENT','CHOICE_CLOSE')] for level in (25,26)}
    bands=[(int(level),rows[0]['lower_QPC_s'],rows[-1]['upper_QPC_s']) for level,rows in menus.items()]
    assert bands[0][2]<bands[1][1]
    save(here/'32MiB触页同期游戏操作及QPC上下界.csv',native)
    metadata=read(here/'触页线程堆栈映像名称.json')['candidate_frames']
    names={r['return_rva']:[z['class']for z in r['rtti_vtable_members']]+[z['name']for z in r['registered_table_names']] for r in metadata}
    tags={}
    for sid,fs in hs['stacks'].items():
        named=[n for f in fs if f.startswith('Game_x64h.exe+')for n in names.get(f[14:],[])]
        traits=[]
        for label,word in [('D3D11Device','D3D11Device@'),('D3D11UpdateEncoder','D3D11UpdateEncoder@'),
                           ('HZBDynamicTexture','HZBDynamicTexture@'),('CocosUIHandler','CocosUIHandler@'),
                           ('UITextElement','UITextElement@'),('UIShowRoomElement','UIShowRoomElement@')]:
            if any(word in n for n in named):traits.append(label)
        if any(f.lower().startswith('nvwgf2umx.dll+') for f in fs):traits.append('NVIDIA_driver_frame')
        tags[sid]=traits
    heaps=defaultdict(list)
    with (here/'触页线程已记录堆事件.csv').open(encoding='utf-8-sig') as stream:
        for rec in csv.DictReader(stream):
            if rec['coverage']=='exact':
                heaps[int(rec['tid'])].append((int(rec['qpc'])/clock,rec['stack_id'],int(rec['requested_B'])))
    qtimes={tid:[q for q,_,_ in entries]for tid,entries in heaps.items()}
    with (here/'扩堆同栈请求逐笔申请.csv').open(encoding='utf-8-sig') as s:
        known_rows=list(csv.DictReader(s))
    known=[(int(r['qpc'])/clock,int(r['tid']),r['kind'])for r in known_rows]
    by_scope=defaultdict(lambda:{'records':0,'new_records':0,'new':set(),'returned':set(),'batches':set(),
        'stack_ids':Counter(),'costs':Counter(),'same_time_traits':Counter()})
    rows=[];bounds=[];all_ids=set()
    for idx,(lo,hi,entries) in enumerate(ws['batches']):
        if lo<left or hi>right:continue
        grouped=defaultdict(list)
        for token,p,tid,pc,n in entries:
            if token in gain:grouped[tid,pc].append((token,p,n))
        if not grouped:continue
        bounds.append(hi-lo)
        compatible=[str(level)for level,a,b in bands if hi>=a and lo<=b]
        if not compatible:
            segment='before25' if hi<bands[0][1] else 'after26' if lo>bands[1][2] else 'between25and26'
        else:segment='possible_menu_'+'_'.join(compatible)
        possible_ops=full_counts(v['event'] for v in native if v['lower_QPC_s']<=hi and v['upper_QPC_s']>=lo)
        confirmed_ops=full_counts(v['event'] for v in native if lo<=v['lower_QPC_s']<=v['upper_QPC_s']<=hi)
        for (tid,pc),touches in grouped.items():
            new={(t,p)for t,p,n in touches if gain[t]>>p&1}
            keep={v for v in new if retained.get(v[0],0)>>v[1]&1}
            all_records=sum(n for t,p,n in touches);new_records=sum(n for t,p,n in touches if (t,p) in new)
            qs=qtimes[tid];sel=heaps[tid][bisect_left(qs,lo):bisect_right(qs,hi)]
            sigs=Counter(s for q,s,size in sel);traits=Counter(t for q,s,size in sel for t in tags[s])
            local_known=Counter(kind for q,t,kind in known if t==tid and lo<=q<=hi)
            other_known=Counter(kind for q,t,kind in known if t!=tid and lo<=q<=hi)
            rows.append(dict(batch=idx,from_QPC_s=lo,to_QPC_s=hi,bracket_ms=(hi-lo)*1000,tid=tid,pc=pc,
                gameplay_relation=segment,records=all_records,new_page_records=new_records,distinct_new_pages=len(new),
                new_pages_still_committed_at_camp=len(keep),same_tid_heap_events=len(sel),
                same_tid_exact_stack_ids=json.dumps(sigs,sort_keys=True),same_tid_stack_traits=json.dumps(traits,sort_keys=True),
                same_tid_old_reference_families=json.dumps(local_known,sort_keys=True),other_tid_old_reference_families=json.dumps(other_known,sort_keys=True),
                possible_game_actions=json.dumps(possible_ops,sort_keys=True),guaranteed_within_batch_game_actions=json.dumps(confirmed_ops,sort_keys=True)))
            for segment_key in (segment,'all'):
                ag=by_scope[tid,pc,segment_key]
                ag['records']+=all_records;ag['new_records']+=new_records;ag['new']|=new;ag['returned']|=keep;ag['batches'].add(idx)
                ag['stack_ids'].update(sigs);ag['costs'].update({s:sum(b for _,x,b in sel if s==x) for s in sigs})
                ag['same_time_traits'].update(traits)
            all_ids.update(sigs)
    save(here/'32MiB首次触页逐批与同线程栈.csv',rows)
    rolls=[]
    for (t,pc,section),v in by_scope.items():
        rolls.append(dict(tid=t,pc=pc,section=section,ws_records=v['records'],ws_records_on_gain=v['new_records'],
            distinct_new_pages=len(v['new']),distinct_new_still_committed_at_camp=len(v['returned']),
            ws_batches=len(v['batches']),same_thread_heap_events_in_these_batches=sum(v['stack_ids'].values()),
            same_thread_queuing_or_rendering_traits=v['same_time_traits'],
            top_same_thread_exact_heap_stacks=[dict(stack_id=s,events=n,requested_B=v['costs'][s],names=tags[s])for s,n in v['stack_ids'].most_common(12)]))
    cross=read(here/'三个预约组新页触及与回营交叉.json');ref=next(z for z in cross['groups'] if z['capacity_B']==cap)
    overall=[s for s in rolls if s['section']=='all']
    assert sum(s['ws_records']for s in overall)==ref['warm_records']
    assert sum(s['ws_records_on_gain']for s in overall)==ref['warm_records_on_new_pages']
    lookup={s['pc']:s for s in ref['sites_on_new_pages']}
    for s in overall:
        if s['pc'] in lookup:
            assert s['distinct_new_pages']==lookup[s['pc']]['distinct_new_pages']
            assert s['distinct_new_still_committed_at_camp']==lookup[s['pc']]['distinct_new_pages_still_at_camp']
    sampled=next(r for r in metadata if r['return_rva']=='0x329e01b' and r['sampled_top'])
    report=dict(run=room.name,scope='Strictly interior WS poll brackets; individual WS fault QPCs and call stacks were not recorded.',
        pid=ws['pid'],clock_hz=clock,ws_read_bounds_QPC=[left,right],ws_batch_ms=[min(bounds)*1000,median(bounds)*1000,max(bounds)*1000],
        old_known_stacks_full_trace_tids=full_counts(t for q,t,k in known),run_known_heap_stacks=hs['unique_stack_coverage'],
        game_fault_direct_public_names=sampled,choice_boundaries=menus,native_state_samples=lua_samples,
        per_pc_by_menu=rolls,same_thread_control=window_controls(rows,heaps,tags,left,right,primary,secondary),
        driver_brackets_vs_31_known_menu_requests=compare_choice_requests(rows,known_rows,edges,clock,secondary))
    dump(here/'32MiB触页线程与开牌阶段对账.json',report)
    print('batch ms',report['ws_batch_ms'],'UIs',bands)
    for s in rolls:
        if s['pc'] in (primary,secondary): print(s['section'],s['pc'],s['ws_records'],s['distinct_new_pages'],s['distinct_new_still_committed_at_camp'],s['ws_batches'],s['same_thread_queuing_or_rendering_traits'].get('HZBDynamicTexture',0))
if __name__=='__main__':
    p=ArgumentParser(description=__doc__);p.add_argument('room',type=Path);analyze(p.parse_args().room)
