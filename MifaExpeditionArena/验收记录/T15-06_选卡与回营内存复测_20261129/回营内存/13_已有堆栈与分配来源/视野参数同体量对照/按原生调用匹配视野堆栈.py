"""Join exact game-PID heap stacks with ordinary unit creation, readiness, animation and removal receipts."""
from bisect import bisect_right
from collections import Counter, defaultdict
from ctypes import string_at
from functools import lru_cache
from pathlib import Path
import argparse
import csv
import hashlib
import json
import struct
import sys

OUT=Path(__file__).resolve().parent
PROJECT=next(p for p in OUT.parents if (p/'playtest_assets'/'heap_etl_report.py').is_file())
sys.path.insert(0,str(PROJECT/'playtest_assets'))
import heap_etl_report as etw

def read_json(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))

def write_csv(path,rows,fields):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)

def run(folder):
    perf=folder/'performance'
    log,=folder.glob('lua_player01_*.log')
    meta=read_json(perf/'solo-heap.json')
    pid,hz=meta['pid'],meta['qpc_frequency_hz']
    assert hz==10000000 and int(meta['creation_filetime'])>0
    ident=read_json(perf/'target.json')
    assert ident['pid']==pid and ident['run']==meta['run'] and ident['creation_filetime']==meta['creation_filetime']
    before=[m for m in meta['modules_before'] if m['name'].lower()=='game_x64h.exe']
    assert len(before)==1 and before[0] in meta['modules_after']
    before=before[0];mapping=read_json(OUT.parent/'普通怪堆栈映像元数据.json')
    with Path(before['path']).open('rb') as f:pe_hash=hashlib.file_digest(f,'sha256').hexdigest()
    assert pe_hash==mapping['pe_sha256'] and etw.number(before['size'])==mapping['image_size']
    # Invoke only captured return addresses whose complete RTTI member match names this FovSystem binding.
    marked={etw.number(before['base'])+etw.number(row['return_rva']) for row in mapping['candidate_frames']
            if row['rtti_vtable_members'] and all('FovSystem@framecore' in candidate['class'] for candidate in row['rtti_vtable_members'])}
    assert marked
    original=read_json(OUT.parent/'视野系统栈各阶段.json')
    old={tuple(x['stack']):x['site'] for x in original}
    intervals=[];seen=defaultdict(dict)
    for line in log.read_text(encoding='utf-8').splitlines():
        if ' event=HEAP_VISION_' not in line:continue
        f=dict(x.split('=',1) for x in line.split('[MIFA] ',1)[1].split() if '=' in x)
        assert f['run']==meta['run']
        if f['event']=='HEAP_VISION_MODE':continue
        ordinal=int(f['ordinal'])
        if ordinal==0:continue
        e=f['event'].removeprefix('HEAP_VISION_')
        assert e not in seen[ordinal]
        seen[ordinal][e]=f
    assert set(seen)==set(range(1,81))
    def tick(ns):return (int(ns)*hz+500000000)//1000000000
    for i,by in seen.items():
        u=by['UNIT'];ready=by['READY'];assert set(by)=={'UNIT','READY','REMOVE','ANIMATION'}
        assert int(u['owner'])==31 and u['alive']=='1' and float(u['day'])==float(u['night'])
        arm=['stock','zero','zero','stock','zero','stock','stock','zero'][(i-1)//10]
        assert u['arm']==arm and (float(u['day'])>0 if arm=='stock' else float(u['day'])==0)
        intervals.extend([(tick(u['enter_ns']),tick(u['leave_ns']),i,'create'),
                          (tick(u['leave_ns'])+1,tick(ready['setup_enter_ns'])-1,i,'test_readback'),
                          (tick(ready['setup_enter_ns']),tick(ready['counter_ns']),i,'original_setup')])
        for event in ('REMOVE','ANIMATION'):
            intervals.append((tick(by[event]['enter_ns']),tick(by[event]['leave_ns']),i,event.lower()))
    intervals.sort(); starts=[a for a,b,i,n in intervals]
    assert all(prev[1]<=cur[0] for prev,cur in zip(intervals,intervals[1:]))
    counts=Counter((by['UNIT']['arm'],by['UNIT']['model']) for by in seen.values())
    assert counts=={('stock','203042'):27,('zero','203042'):27,('stock','101479'):13,('zero','101479'):13}
    ledger=etw.Ledger(etw.native_intervals(log,meta['run'],hz),pid)
    labels=etw.module_resolver(meta['modules_before'])
    # The original trace and this fixture emit user stacks as kernel StackWalk events with the original PID/TID/QPC.
    stack_rows={};hit_occurrences=Counter()
    signatures={}
    def event(e):
        ledger.event(e)
        if bytes(e.header.provider)!=etw.STACK or e.header.descriptor_other[3]!=32 or e.length<16:return
        qpc,owner,tid=struct.unpack('<QII',string_at(e.payload,16))
        if owner!=pid:return
        w=etw.width(e)
        data=string_at(e.payload+16,e.length-16)
        if not any(m.to_bytes(w,'little') in data for m in marked):return
        frames=tuple(i for i, in struct.iter_unpack('<Q' if w==8 else '<I',data) if 0<i<1<<63)
        if not marked.intersection(frames):return
        key=qpc,tid
        sig=signatures.setdefault(frames,tuple(labels(ip) for ip in frames))
        assert key not in stack_rows or stack_rows[key]==sig
        hit_occurrences[key]+=1;stack_rows[key]=sig
    header=etw.read_etl(perf/'solo-heap.etl',event)
    assert not any(v for k,v in header.items() if 'lost' in k)
    assert meta['start_result']==meta['stop_result']==meta['events_lost']==meta['log_buffers_lost']==0
    ledger.snapshot('trace_end')
    assert ledger.first is not None and all(not stats['allocated_over_live_address'] for stats in ledger.stats.values())
    stable={b.key for b in ledger.windows['block02_direct_after']}
    final={b.key for b in ledger.windows['trace_end']}
    pointers={}
    def get_pointer(e):
        if e.header.pid!=pid or bytes(e.header.provider)!=etw.HEAP:return
        op=e.header.descriptor_other[3];key=e.header.qpc,e.header.tid
        if op not in (33,34) or key not in stack_rows:return
        fields=etw.payload_fields(e,op)
        assert key not in pointers
        pointers[key]=fields[2] if op==33 else fields[1]
    etw.read_etl(perf/'solo-heap.etl',get_pointer)
    snapshots={}
    for name in ('before','after','stable_end'):
        snap=read_json(perf/('vision-regions-'+name+'.json'))
        assert snap['run']==meta['run'] and snap['pid']==pid and snap['creation_filetime']==meta['creation_filetime']
        assert snap['status']=='sampled' and snap['allocation_granularity']==65536
        snapshots[name]=snap['private_allocations']
    salt=bytes.fromhex(meta['run'])
    @lru_cache(maxsize=262144)
    def region_token(base):
        return hashlib.blake2s(base.to_bytes(8,'little'),key=salt,digest_size=12).hexdigest()
    @lru_cache(maxsize=32768)
    def enclosing_region(name,granule):
        pools=snapshots[name]
        max_size=max(sum(v.values()) for v in pools.values())
        limit=max(0,granule-max_size)
        for base in range(granule,limit-1,-65536):
            token=region_token(base)
            row=pools.get(token)
            if row:
                size=sum(row.values())
                if granule<base+size:return base,size,token
                break
        return 0,0,'unmapped'
    source_stacks={sig:i+1 for i,sig in enumerate(sorted(set(stack_rows.values())))}
    attribution=[];summary=Counter();phase_summary=Counter()
    for key,sig in sorted(stack_rows.items()):
        tick_at,tid=key
        packed=ledger.allocation_keys.get((tick_at<<32)|tid)
        if packed is None:continue
        assert packed>0 and hit_occurrences[key]==1
        op,size=packed&63,packed>>6
        j=bisect_right(starts,tick_at)-1
        if j>=0 and tick_at<=intervals[j][1]:
            a,b,i,phase=intervals[j];unit=seen[i]['UNIT'];arm=unit['arm'];model=unit['model']
        else:i,arm,model,phase=None,'unassigned','','outside_native_call'
        j=bisect_right(ledger.starts,tick_at)-1
        work=ledger.spans[j][2] if j>=0 and tick_at<ledger.spans[j][1] else 'between_windows'
        row=dict(qpc=tick_at,tid=tid,work=work,bytes=size,op=op,site=source_stacks[sig],same_full_stack_in_old=old.get(sig,''),
            ordinal=i if i is not None else '',arm=arm,model=model,call=phase,stable=int(key in stable),at_end=int(key in final))
        addr=pointers[key]
        for name in snapshots:
            base,capacity,token=enclosing_region(name,addr//65536*65536)
            inside=base and base<=addr and addr+size<=base+capacity
            row[name+'_capacity_B']=capacity if inside else ''
            row[name+'_reservation']=token if inside else ''
        attribution.append(row)
        summary[arm,phase,size]+=1;phase_summary[work]+=1
    assert attribution
    freq=Counter((r['arm'],r['call'],r['bytes']) for r in attribution)
    write_csv(OUT/'具名栈逐笔分配.csv',attribution,list(attribution[0]))
    report=dict(run=meta['run'],pid=pid,sha256_exe=pe_hash,selected_frames_RVA=[hex(k-etw.number(before['base'])) for k in sorted(marked)],
                qpc_hz=hz,header=header,qualifying_event_count=len(attribution),by_work=phase_summary,
                direct_by_arm_and_native_operation=[dict(arm=k[0],native_call=k[1],bytes=k[2],count=n) for k,n in sorted(freq.items())],
                unit_observations=[dict(arm=u['arm'],model=u['model'],day=u['day'],night=u['night'],owner=u['owner'],
                    player_can_see_point=u['visible'],enemy_relationship=u['opposing'],count=n)
                    for vals,n in Counter(tuple(by['UNIT'][x] for x in ('arm','model','day','night','owner','visible','opposing')) for by in seen.values()).items()
                    for u in [dict(zip(('arm','model','day','night','owner','visible','opposing'),vals))]],
                stacks=[dict(id=n,old_id=old.get(sig),stack=list(sig)) for sig,n in source_stacks.items()],
                etl_end=ledger.last,bytes_stable=sum(r['bytes'] for r in attribution if r['stable']),bytes_at_end=sum(r['bytes'] for r in attribution if r['at_end']))
    (OUT/'视野属性与堆栈匹配.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n','utf8')
    print(report['direct_by_arm_and_native_operation'])
    print('at stable/end',report['bytes_stable'],report['bytes_at_end'])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('folder',type=Path)
    run(p.parse_args().folder)
