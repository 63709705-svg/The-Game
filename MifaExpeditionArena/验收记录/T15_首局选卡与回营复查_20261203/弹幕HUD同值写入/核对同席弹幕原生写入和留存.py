"""Compare actual barrage transform writes, native 24 KiB commits, Present windows and retained P1 pages across rooms."""
from array import array
from bisect import bisect_left
from collections import Counter,defaultdict
import csv
import json
from pathlib import Path
import re


MS=1000000
FIELDS=re.compile(rb'\b(\w+)=([^\s]+)')
WINDOWS={'before':(-32,-7),'just_before':(-7,0),'during_warning':(0,0),'early':(0,7),
         'after':(7,32),'late':(32,150),'later':(45,70),'late_150_500':(150,500)}
ATTR=('position','scale','rotation')
CAP=16580608


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def log(room,seat):
    lanes={}
    writes={}
    ends={}
    with (room/f'lua_player0{seat}_test_account{seat}.log').open('rb') as stream:
        for line in stream:
            if not any(b' event='+e+b' ' in line for e in (b'BOSS_WARN',b'BOSS_FIRE',b'BOSS_WARN_CANCEL',b'BOSS_HUD_WRITES')):continue
            f={k.decode():v.decode() for k,v in FIELDS.findall(line)}
            if f['run']!=room.name or int(f['client'])!=seat:raise ValueError('Foreign native boss record')
            k=(int(f['round']),int(f['group']),int(f['id']))
            if f['event']=='BOSS_WARN':
                assert k not in lanes
                lanes[k]=dict(geometry=[f[p] for p in ('kind','stage','x','y','dx','dy','span','radius','at','fire_at','target')],tick=int(f['tick']))
            elif f['event']=='BOSS_HUD_WRITES':
                assert k not in writes
                writes[k]={b:int(f[b]) for pre in ('','open_') for b in [pre+n for n in ('original',*ATTR)]}
            else:
                assert k not in ends
                ends[k]=(f['event'],f.get('reason',''),int(f['tick']))
    if set(lanes)!=set(ends):
        raise ValueError(f'{seat}: missing or duplicate warning terminus {set(lanes)^set(ends)}')
    barrage={k for k,v in lanes.items() if v['geometry'][0]=='barrage'}
    if writes and set(writes)!=barrage:raise ValueError(f'{seat}: unmanaged barrage counters {set(writes)^barrage}')
    for r in writes.values():
        assert 0<r['open_original']<=r['original']
        for n in ATTR:
            assert 0<=r['open_'+n]<=r['open_original'] and r['open_'+n]<=r[n]<=r['original']
    return lanes,writes,ends


def native(room,owners):
    perf=room/'performance'
    vm=read(perf/'party-soak-vm/receipt.json')
    assert vm['run']==room.name and not vm['errors'] and not any(vm[k] for k in ('events_lost','realtime_buffers_lost','consumer_events_lost'))
    freq=vm['frequency_hz'];times=defaultdict(list)
    counts=Counter()
    with (perf/'party-soak-vm/vm.csv').open(encoding='utf-8-sig',newline='') as stream:
        for row in csv.DictReader(stream):
            s=int(row['seat'])
            assert int(row['pid'])==owners[str(s)]['pid']
            counts[str(s)]+=1
            if int(row['op'])==98 and int(row['flags'])==4096 and int(row['size_B'])==24576:
                q=int(row['qpc_ticks']);times[s].append((q*1000000000//freq,q,int(row['tid'])))
    assert dict(counts)==vm['rows']
    cap=read(perf/'seat-present.json')
    assert set(cap['pids'])=={s['pid'] for s in owners.values()} and cap['run']==room.name and not(cap['events_lost'] or cap['log_buffers_lost'])
    folder=room/'DXGI'
    if not (folder/'dxgi_frames.csv').exists():folder=perf/'dxgi_fallback'
    table=defaultdict(lambda:(array('q'),array('d')))
    with (folder/'dxgi_frames.csv').open(encoding='utf-8-sig',newline='') as stream:
        for row in csv.DictReader(stream):
            pid=int(row['ProcessId']);assert pid in cap['pids']
            dst=table[pid,row['SwapChainAddress']]
            dst[0].append(int(row['QpcTime'])*1000000000//freq)
            dst[1].append(float(row['MsBetweenPresents']))
    chosen={}
    for s,o in owners.items():
        chains=sorted((len(z[0]),k) for k,z in table.items() if k[0]==o['pid'])
        if len(chains)>1 and chains[-1][0]==chains[-2][0]:raise ValueError('Primary swap chain tie')
        ts,ms=table[chains[-1][1]];assert all(a<=b for a,b in zip(ts,ts[1:]))
        chosen[int(s)]=(ts,ms)
    return times,chosen


def frames(i,first,last):
    ts,ms=i
    # First completed interval overlapping the window may have begun before its left edge.
    a,b=bisect_left(ts,first),bisect_left(ts,last)
    inside=[];edge=[]
    for k in range(a,min(b+1,len(ts))):
        hi=ts[k];lo=hi-round(ms[k]*MS)
        if hi<=first or lo>=last:continue
        (inside if lo>=first and hi<=last else edge).append(ms[k])
    return dict(frames=len(inside),peak_ms=max(inside,default=None),over150=sum(t>150 for t in inside),
                edge_peak_ms=max(edge,default=None),edge_over150=sum(t>150 for t in edge))


def retained(room):
    d=read(room/'P1暖局提交来源.json')
    assert d['run']==room.name and d['full_camp_series_and_loss_free']
    bank=Counter();terminal=Counter();allwarm=0;lastwarm=0
    for tr in d['transitions']:
        rnd=tr['camps'][1]
        if rnd<2:continue
        for e in tr['rows']:
            if e['capacity_B']!=CAP or e['status']!='last_observed_commit':continue
            if e['following_checkpoint']=='same_position_without_observed_reversal':
                bank[e['commit_qpc'],e['tid']]+=e['bytes']
                allwarm+=e['bytes']
            elif e['following_checkpoint']=='no_following_camp':
                lastwarm+=e['bytes']
    post=d['final_camp_warm_positions']
    assert post['scope']['verified_P1_vm']
    for e in post['positions']:
        if e['capacity_B']==CAP and e.get('source_qpc') and e['first_observed_post_camp_action']=='no_observed_decommit_or_release':
            terminal[e['source_qpc'],e['source_tid']]+=e['bytes']
    return bank,terminal,allwarm,lastwarm


def index(room):
    owners=read(room/'performance/seat_processes.json')
    assert owners['run']==room.name
    all_events,direct= native(room,owners['seats'])
    bank,terminal,allwarm,lastwarm=retained(room)
    previously=read(room/'各席弹幕预警与24KiB提交.json')
    assert previously['room']==room.name
    out={}
    for s in range(1,5):
        lanes,writes,ends=log(room,s)
        seat=previously['seats'][str(s)];tid=seat['cold_tid']
        events=sorted(all_events[s]);clock=[t[0] for t in events]
        for g in seat['groups']:
            rnd,idx,tick=g['round'],g['group'],g['tick']
            keys=sorted(k for k in lanes if k[0]==rnd and k[1]==idx and lanes[k]['tick']==tick)
            assert len(keys)==g['arrows']
            geo=[lanes[k]['geometry'] for k in keys]
            counter=Counter()
            for k in keys:counter.update(writes.get(k,{}))
            win={}
            for name,(lo,hi) in WINDOWS.items():
                anchor=g['first_ns'] if name in ('before','just_before') else g['last_ns']
                a,b=(g['first_ns'],g['last_ns']) if name=='during_warning' else (anchor+lo*MS,anchor+hi*MS)
                observed=events[bisect_left(clock,a):bisect_left(clock,b)]
                selected=[e for e in observed if e[2]==tid]
                win[name]=dict(all=len(observed),chosen=len(selected) if tid else None,
                    stable_all_B=sum(bank[q,t] for _,q,t in observed) if s==1 and rnd in (2,3) else None,
                    stable_chosen_B=sum(bank[q,t] for _,q,t in selected) if tid and s==1 and rnd in (2,3) else None,
                    through_terminal_all_B=sum(terminal[q,t] for _,q,t in observed) if s==1 and rnd>1 else None)
                if name in ('before','after','later'):
                    assert len(g['events'][name])==len(observed)
            out[s,rnd,idx,tick]=dict(seat=s,round=rnd,group=idx,tick=tick,kind=g['kind'],lanes=g['arrows'],
                geometry=geo,endings=[ends[k] for k in keys],hud_created=g['hud_created'],writes=dict(counter),
                windows=win,cold_tid=tid,presents=frames(direct[s],g['first_ns']-50*MS,g['last_ns']+200*MS))
        if writes:assert sum(len([k for k in lanes if k[0]==g['round'] and k[1]==g['group'] and lanes[k]['geometry'][0]=='barrage']) for g in seat['groups'])==len(writes)
    return dict(room=room.name,warm_stable_B=allwarm,last_interval_new_B=lastwarm,
                has_write_counters=any(row['writes'] for row in out.values()),rows=list(out.values()))


if __name__=='__main__':
    import sys
    room,out=map(Path,sys.argv[1:])
    d=index(room)
    out.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(d['room'],len(d['rows']),d['has_write_counters'],d['warm_stable_B'])

