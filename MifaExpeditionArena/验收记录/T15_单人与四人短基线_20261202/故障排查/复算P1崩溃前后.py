"""Read retained P1 crash and control-room evidence only. Run with the bundled Python on Windows."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
sys.path.insert(0,str(PROJECT/'playtest_assets'))
from dxgi_events import qpc_events

BASE=HERE.parent/'四人原始房'
CRASH='4e29acd327c24612a6e47ca0048cb678'
CONTROL='70ee6c7740a6492b9aaedf6b1500a98a'
FIELDS=re.compile(r'\b(\w+)=([^\s]+)')
ISSUE=re.compile(r'\[\s*(?:error|fatal|warn)\s*\]|stack traceback|script error|assertion failed|lua error|panic|异常|报错|崩溃',re.I)
TAG=('model','fx','boundary_fx','body_fx','sound','spell','unit')
TZ=timezone(timedelta(hours=8))


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def game(path):
    before=Counter(); recent=Counter(); rows=[]; last_menu=[]; next_tick=[]; last_pop=None; leave=[]; pops=[]; marks=[]; issues=[]
    on_final=[]; final_stamp=None; events=Counter(); objects=[]; last_card=[]; next_timeouts=[]
    retired={}; reuse=[]; channel_candidates=[]; counts=Counter()
    with path.open(encoding='utf-8-sig',errors='replace') as log:
        for n,line in enumerate(log,1):
            if ISSUE.search(line): issues.append([n,line.rstrip()])
            if ' event=' not in line:continue
            f=dict(FIELDS.findall(line)); tick=int(f['tick']); event=f['event']
            if f['round']!='1':continue
            if event=='NATURAL_MARK' and f.get('source_event')=='CHOICE_WORLD' and f['paused']=='0' and tick<=1960:
                last_menu=[n,tick,int(f['counter_ns'])/1e9]
            if event=='CHOICE_APPLIED' and tick<=1960:last_card.append([tick,f['player'],f['option'],f['rank']])
            if event=='CHOICE_APPLIED' and f.get('player')=='1' and f.get('origin')=='timeout' and 1960<tick<2750:next_timeouts.append([n,tick,f['batch'],f['option']])
            if event=='HERO_LEFT':leave.append([n,tick,f['player'],f['reason'],line[1:19]])
            if event=='NATURAL_POP':
                point=[tick,int(f['counter_ns'])/1e9]
                if tick<=2780:pops.append(point)
                if tick==1960:last_pop={k:v for k,v in f.items() if k not in ('event','mode','run','client','round')}
            if event=='NATURAL_MARK' and 1960<tick<2750 and f.get('source_event')=='CHOICE_WORLD':marks.append([tick,f['paused'],int(f['counter_ns'])/1e9])
            if event=='PERF_OBJECTS' and tick<=1960:objects.append({k:int(f[k]) for k in ('first_tick','last_tick','samples','enemies','projectiles','particles','areas')})
            if tick<1941:
                for key in TAG:
                    if key in f: before[key+'='+f[key]]+=1
            if event=='ACTOR_REMOVED' and f.get('retained')=='1':retired[f['unit']]=[tick,f['target']]
            if event=='ENEMY_CREATED' and f.get('reused')=='1' and tick<=1960:
                item={'line':n,'tick':tick,'unit':f['unit'],'model':f['model'],'actor':f['target'],'retired':retired.get(f['unit'])}
                counts['reused_by_1960']+=1
                if item['retired'] and tick-item['retired'][0]<=7:counts['reused_within_7_ticks_by_1960']+=1
                if tick>=1941:reuse.append(item)
            if 1941<=tick<=1960 and event in ('AREA_CAST','AREA_END','ENEMY_CREATED','ACTOR_REMOVED','UNIT_DIED','FEEDBACK_AUDIO','CARDINAL_VOLLEY'):
                channel_candidates.append({'line':n,'tick':tick,'event':event,**{k:f[k] for k in ('key','id','source','target','spell','model','sound','unit','action','kind','reason','reused','retained') if k in f}})
            if 1941<=tick<=1960:
                events[event]+=1
                for key in TAG:
                    if key in f:recent[key+'='+f[key]]+=1
                if event not in ('FEEDBACK_AUDIO','FEEDBACK_STOP','PERF_OBJECTS','NATURAL_POP'):
                    rows.append({k:v for k,v in f.items() if k not in ('run','client','counter_ns','viewer','wall_s','mode','round')})
            if tick==1960:
                on_final.append({'line':n,'event':event,**{k:f[k] for k in ('actor','model','fx','sound','spell','key','source','target','action','kind') if k in f}})
                final_stamp=line[1:19]
            if tick==1961:next_tick.append([n,event,f.get('key'),f.get('spell'),f.get('source')])
    canon=json.dumps(rows,sort_keys=True,separators=(',',':')).encode()
    return {'file':path.name,'lua_errors_or_warnings_by_pattern':issues,'last_menu_close_before_1960':last_menu,'last_choices':last_card[-4:],
            'timeline_digest_1941_1960':hashlib.sha256(canon).hexdigest(),'timeline_rows_1941_1960':len(rows),
            'event_count_1941_1960':events,'final20_tags_and_prior_usage':{k:[v,before[k]] for k,v in sorted(recent.items())},
            'object_windows_last5':objects[-5:],'population_1960':last_pop,'tick1960':on_final,'tick1960_wall_prefix':final_stamp,
            'tick1961':next_tick,'departure':leave,'following_choice_timeouts_p1':next_timeouts,'resource_reuse':reuse,'reuse_history':counts,'recent_effects_and_lifecycle':channel_candidates,
            'following_population_markers':[x for x in pops if 1940<=x[0]<=2060 or x[0] in (2740,2760)],
            'following_choice_pauses':[{'tick':i[0],'qpc':[i[2],j[2]]} for i,j in zip(marks[::2],marks[1::2]) if i[0]==j[0]]}


def presentation(room, records):
    source=room/'performance'; mapping=read(source/'seat_processes.json')['seats']; capture=read(source/'frame_capture.json')
    anchor=capture['clock_start']; hz=anchor['frequency_hz']
    wall=lambda t: anchor['unix_ns']/1e9+(t-anchor['qpc']/hz)
    label=lambda t:datetime.fromtimestamp(wall(t),TZ).isoformat(timespec='microseconds')
    ids={row['pid']:seat for seat,row in mapping.items()}
    if set(read(source/'seat-present-armed.json')['pids'])!=set(ids):raise ValueError('unexpected ETL binding')
    calls=defaultdict(list); pending={}; rejected=Counter()
    for qpc,pid,thread,kind,f in qpc_events(source/'seat-present.etl'):
        if pid not in ids:raise ValueError('foreign PID')
        key=(pid,thread,kind if kind in (42,55) else kind-1)
        if kind in (42,55):
            if key in pending:raise ValueError('duplicate entry')
            pending[key]=(qpc,f['pIDXGISwapChain'],f['Flags'])
        elif key in pending:
            start,chain,flags=pending.pop(key)
            if flags&1 or int(f['Result'],0)!=0:rejected[ids[pid]]+=1
            else:calls[ids[pid]].append((start/hz,qpc/hz,chain))
        else:rejected['unpaired_stop']+=1
    sdk=defaultdict(list)
    with (source/'present.csv').open(encoding='utf-8-sig') as file:
        for f in csv.DictReader(file):sdk[ids[int(f['ProcessId'])]].append([int(f['QpcTime'])/hz,float(f['MsBetweenPresents'])])
    records1=records['1']; luamark=int(records1['population_1960']['counter_ns'])/1e9
    calls1=sorted(calls['1']); final=calls1[-1]; last=final[0]; event_error=next(v for v in read(room/'Windows-P1崩溃记录.json') if v['Id']==1000)
    result={'qpc_anchor':anchor,'last_lua_qpc':luamark,'last_lua_host_local':label(luamark),'last_success_entry_qpc':last,
            'last_success_exit_qpc':final[1],'last_entry_host_local':label(last),'last_sdk_p1':max(sdk['1']),
            'sdk_stop_delta_us':round((last-max(sdk['1'])[0])*1e6,4),'last_present_gap_ms':round((last-calls1[-2][0])*1000,4),
            'last_lua_to_present_ms':round((last-luamark)*1000,4),'window_error_after_final_present_ms':round((datetime.fromisoformat(event_error['TimeCreated']).timestamp()-wall(last))*1000,3),
            'last_seven_gaps_ms':[round((b[0]-a[0])*1000,4) for a,b in zip(calls1[-8:],calls1[-7:])],
            'last_five_second_max_gap_ms':round(max((b[0]-a[0])*1000 for a,b in zip(calls1,calls1[1:]) if a[0]>=last-5),4),
            'rejected':rejected,'unclosed_calls':len(pending),'seats':{}}
    for seat,rows in calls.items():
        with (source/('P'+seat)/'process.csv').open(encoding='utf-8-sig') as f:mem=list(csv.DictReader(f))
        times=[a for a,_,_ in rows]; after=next((r for r in rows if r[0]>last),None)
        result['seats'][seat]={'pid':mapping[seat]['pid'],'creation_filetime':mapping[seat]['process_start_filetime'],'successful_calls':len(rows),
            'swapchains':dict(Counter(c for _,_,c in rows)),'last_present':max(times),'next_entry_after_p1_final':after[0] if after else None,
            'present_submissions_after_p1_last_1s':sum(last<t<=last+1 for t in times),'present_submissions_after_p1_last_5s':sum(last<t<=last+5 for t in times),
            'last_process_sample':mem[-1], 'near_crash_process_samples':[r for r in mem if last-3<=float(r['qpc_s'])<=last+6],
            'max_host_anchor_error_ms_near_crash':round(max(abs(float(r['unix_s'])-wall(float(r['qpc_s'])))*1000 for r in mem if abs(float(r['qpc_s'])-last)<5),3)}
    return result


def main():
    rooms={}
    for name in (CRASH,CONTROL):
        room=BASE/name
        mapping=read(room/'performance'/'seat_processes.json')['seats']
        rooms[name]={s:game(room/o['log']) for s,o in mapping.items()}
    result={'rooms':rooms,'crash_render_and_process':presentation(BASE/CRASH,rooms[CRASH])}
    (HERE/'P1崩溃时序复算.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()
