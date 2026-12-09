"""Replay the live two-peer/120-ms condition before known DXGI gaps recover."""
import csv
import importlib.util
import json
from pathlib import Path

here=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('blind',here/'核对脉冲探针与呈现边界.py')
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
def first(events,tick,slow,phase,lag):
    queue=sorted((q+(lag if s!=slow else 0),q,k,s) for s in range(1,5) for q,k,_,_ in events[tick,s]
                 if k in ('pause','resume','pulse'))
    opened={};last={};pulses={s:[] for s in range(1,5)}
    now=queue[0][0]+phase;i=0
    while now<=queue[-1][0]+.013:
        while i<len(queue) and queue[i][0]<=now:
            _,q,k,s=queue[i];i+=1
            if k=='pause':opened[s]=q;last[s]=q;pulses[s]=[]
            elif k=='resume':opened.pop(s,None)
            elif s in opened:pulses[s].append(q);last[s]=q
        matches=[]
        for s in opened:
            if now-last[s]<.120 or now-opened[s]>4:continue
            peers=[n for n in opened if n!=s and len(pulses[n])>=2 and pulses[n][-2]>last[s]
                   and 0<=now-last[n]<=.15 and last[n]-last[s]>=.100]
            if len(peers)>=2:matches.append((last[s],s))
        if len(matches)==1:return matches[0][1],now
        now+=.0125
    return None,None

out=[]
for room in [here.parent/x for x in mod.history.ROOMS.values()]+[here/'40e4dfe6d4b6454b9487706d3eb8808c',
                                                                here/'d1fb76942f744b268e1377dd28faebd6']:
    peaks=[v for v in mod.read(room/'DXGI/slow_choice_presents.csv') if float(v['ms'])>=200]
    if room.name.startswith('d1fb'):peaks=[v for v in peaks if float(v['ms'])>210]
    ws=mod.read(room/'DXGI/choice_windows.csv')
    ticks={int(v['tick']) for v in ws}
    events=mod.history.get_seats(room,ticks)
    for p in peaks:
        t,s=int(p['tick']),int(p['seat'])
        a,b=float(p['from_qpc']),float(p['to_qpc'])
        for phase in (0,.003125,.00625,.009375):
            for lag in (0,.025):
                picked,q=first(events,t,s,phase,lag)
                out.append(dict(run=room.name,tick=t,seat=s,gap_ms=float(p['ms']),phase_ms=phase*1000,
                                peer_lag_ms=lag*1000,triggered_seat=picked,inside=(picked==s and a<=q<b),
                                remaining_ms=round((b-q)*1000,3) if q else None))
    false=[]
    for tick in sorted(ticks):
        pick,q=first(events,tick,0,0,0)
        if q and not any(int(p['tick'])==tick for p in peaks):false.append((tick,pick))
    print(room.name[:5],'nominal extra triggers',false)
(here/'低延迟探针回放.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
for ident in sorted({(r['run'],r['tick']) for r in out}):
    rs=[r for r in out if (r['run'],r['tick'])==ident]
    print(ident, sum(r['inside'] for r in rs),len(rs), min((r['remaining_ms'] for r in rs if r['inside']),default=None))
