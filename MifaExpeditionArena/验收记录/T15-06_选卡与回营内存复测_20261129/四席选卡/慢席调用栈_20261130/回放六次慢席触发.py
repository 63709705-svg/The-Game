"""Replay the on-line 185 ms detector over old raw QPC pulses and verify against native DXGI."""
from pathlib import Path
from importlib.util import module_from_spec, spec_from_file_location
import csv
import sys

root=Path(__file__).resolve().parent.parent
source=root/'长帧期间四席实际操作/复算四端点击与同步.py'
spec=spec_from_file_location('timeline',source)
mod=module_from_spec(spec)
spec.loader.exec_module(mod)
project=next(p for p in root.parents if (p/'header.project').exists())
sys.path.insert(0,str(project/'playtest_assets'))
from choice_wait_observer import PulseState

def simulate(events,tick,seat,a,b,phase_ms,other_lag_ms):
    todos=sorted((q + (other_lag_ms/1000 if n!=seat else 0),q,n,{'pause':'open','resume':'close','pulse':'pulse'}[op])
                 for n in range(1,5) for q,op,_,_ in events[tick,n] if op in ('pause','pulse','resume'))
    now=min(q for q,_,_,_ in todos)-.025+phase_ms/1000
    states={n:PulseState() for n in range(1,5)}
    i=0;hits={}
    while now<b+.025:
        while i<len(todos) and todos[i][0]<=now:
            delivery,q,n,op=todos[i];states[n].add((q,tick,op));i+=1
        s=states[seat]
        if s.opened is not None:
            age=now-s.latest
            peers={n:p.latest for n,p in states.items() if n!=seat and p.opened is not None and p.tick==tick}
            real=age>=.185 and any(0<=now-t<=.15 and t-s.latest>=.1 for t in peers.values())
            ctrl=seat==2 and tick==5334 and .18<now-s.opened<.45 and 0<=age<.075 and len(peers)>=2
            if real and 'missed_pulses' not in hits:hits['missed_pulses']=now
            if ctrl and 'control' not in hits:hits['control']=now
        now+=.025
    return {'missed_pulses':hits.get('missed_pulses'),'control':hits.get('control')}

def main():
    out=[]
    for group,run in mod.ROOMS.items():
        folder=root/run
        with (folder/'DXGI/slow_choice_presents.csv').open(encoding='utf-8-sig') as f:
            peaks=[r for r in csv.DictReader(f) if float(r['ms'])>=1000]
        es=mod.get_seats(folder,{int(r['tick']) for r in peaks})
        for r in peaks:
            tick,seat=int(r['tick']),int(r['seat']);a,b=float(r['from_qpc']),float(r['to_qpc'])
            for phase in (0,6.25,12.5,18.75):
                for lag in (0,25):
                    hits=simulate(es,tick,seat,a,b,phase,lag)
                    t=hits['missed_pulses'];c=hits['control']
                    assert t and a<=t<b,(run,tick,phase,lag,t,a,b)
                    out.append(dict(run=run,seat=seat,tick=tick,frame_ms=r['ms'],poll_phase_ms=phase,
                                    peer_delivery_lag_ms=lag,stall_trigger_after_last_present_ms=round((t-a)*1000,3),
                                    remaining_to_next_present_ms=round((b-t)*1000,3),
                                    early_control_vs_gap_start_ms=round((c-a)*1000,3) if c else ''))
    with Path(__file__).with_name('历史六次秒峰触发回放.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(out[0]));w.writeheader();w.writerows(out)
    print(len(out),min(r['remaining_to_next_present_ms'] for r in out),
          [r for r in out if r['tick']==5334 and r['poll_phase_ms']==0 and r['peer_delivery_lag_ms']==0])

if __name__=='__main__':
    main()
