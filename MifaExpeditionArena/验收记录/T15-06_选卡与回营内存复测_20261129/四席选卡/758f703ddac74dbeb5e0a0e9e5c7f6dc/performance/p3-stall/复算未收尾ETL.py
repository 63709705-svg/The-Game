from collections import Counter,defaultdict
import csv, hashlib, importlib.util,json,sys
from pathlib import Path
here=Path(__file__).resolve().parent
room=here.parent.parent
perf=room/'performance'
run=room.name
bound=json.loads((perf/'seat_processes.json').read_text(encoding='utf-8-sig'))['seats']
by_pid={i['pid']:s for s,i in bound.items()}
spec=importlib.util.spec_from_file_location('dxgi_events',room/'choice_sources'/'dxgi_events.py')
dxgi=importlib.util.module_from_spec(spec);spec.loader.exec_module(dxgi)
etl=perf/'seat-present.etl'
freq=json.loads((perf/'frame_capture.json').read_text(encoding='utf-8-sig'))['clock_start']['frequency_hz']
last_lua_qpc=2497.2301778
ans={'run':run,'bound_pid_by_seat':{s:b['pid'] for s,b in bound.items()},'frequency_hz':freq,
     'p3_last_lua_qpc':last_lua_qpc,'etl_bytes':etl.stat().st_size,'etl_sha256':hashlib.sha256(etl.read_bytes()).hexdigest(),
     'provider_stop_receipt_present':(perf/'seat-present.json').is_file(),
     'cleanup_present':(room/'cleanup.json').is_file(), 'provider_loss_counter':None}
def summarized(g):
    latest=max(v[0] for v in g['3'])
    result={}
    for seat,values in sorted(g.items()):
        result[seat]=dict(records=len(values),first_qpc=values[0][0],last_qpc=values[-1][0],after_p3_last=sum(q>latest for q,t in values),after_p3_last_lua=sum(q>last_lua_qpc for q,t in values),after_p3_last_lua_plus_1s=sum(q>last_lua_qpc+1 for q,t in values),thread_ids=sorted({t for q,t in values if t is not None}))
    return result
try:
    raw=dxgi.qpc_events(etl)
    g=defaultdict(list);h=defaultdict(list);ct=Counter()
    for q,pid,tid,e,data in raw:
        if pid not in by_pid: continue
        s=by_pid[pid];ct[s,e]+=1
        if e in (42,55):g[s].append((q/freq,tid))
        if e in (43,56):h[s].append((q/freq,tid))
    for v in [*g.values(),*h.values()]:v.sort()
    ans['etl_open_status']='qpc_events completed'
    ans['etl_all_decoded_events']=len(raw)
    ans['etl_bound_ids_by_seat']={s:{str(e):n for (seat,e),n in ct.items() if seat==s} for s in sorted(by_pid.values())}
    ans['dxgi_present_entries']=summarized(g);ans['dxgi_present_returns']=summarized(h)
except (ValueError,OSError,IndexError,KeyError) as err:
    ans['etl_open_status']=repr(err)
p=perf/'present.csv'
g=defaultdict(list)
with p.open(encoding='utf-8-sig',newline='') as f:
    for row in csv.DictReader(f):
        pid=int(row['ProcessId'])
        if pid in by_pid:g[by_pid[pid]].append((int(row['QpcTime'])/freq,None))
for v in g.values():v.sort()
ans['FrameView']=summarized(g)
ans['frameview_sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
(here/'未收尾DXGI与四端呈现.json').write_text(json.dumps(ans,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(ans['etl_open_status'])
for key in ['dxgi_present_entries','FrameView']:
    if key in ans:
        for seat,row in ans[key].items(): print(key,seat,row)
