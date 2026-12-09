"""Join a room's cold-selected barrage TID with strict page provenance of the two warm intervals that have a successor."""
from collections import Counter,defaultdict
import json
from pathlib import Path
import re
import runpy
import sys


def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))


def measure(room):
    source=read(room/'P1暖局提交来源.json')
    assert source['run']==room.name and source['full_camp_series_and_loss_free']
    group_path=room/'各席弹幕预警与24KiB提交.json'
    compared=read(group_path) if group_path.exists() else runpy.run_path(str(Path(__file__).with_name('复核四席弹幕预警与24KiB提交.py')))['measure'](room)
    assert compared['room']==room.name
    seat=compared['seats']['1']
    tid=seat['cold_tid']
    frequency=read(room/'performance/party-soak-vm/receipt.json')['frequency_hz']
    markers={}
    with (room/'lua_player01_test_account1.log').open('rb') as stream:
        for l in stream:
            if b'event=NATURAL_RESULT ' in l and b'counter_ns=' in l:
                f=dict(re.findall(rb'\b(\w+)=([^\s]+)',l))
                if f[b'run'].decode()!=room.name:raise ValueError('Wrong result room')
                markers[int(f[b'round'])]=int(f[b'counter_ns'])
    vols={}
    matched=[]
    extra=[]
    settlement=[]
    by_thread_phase=Counter()
    by_thread_size=Counter()
    for tr in source['transitions']:
        rnd=tr['camps'][1]
        if rnd<2 or tr['following_camp'] is None:continue
        assert tr['source_interval_tail_omissions']==tr['following_interval_tail_omissions']==0
        for row in tr['rows']:
            if row['capacity_B']!=16580608 or row['status']!='last_observed_commit' or row['following_checkpoint']!='same_position_without_observed_reversal':continue
            ns=row['commit_qpc']*1000000000//frequency
            size=row['primary_vm_request_extent_B']
            key=(row['commit_qpc'],row['tid'],row['flags'])
            phase=row['context']['phase']
            by_thread_phase[rnd,row['tid'],phase]+=row['bytes']
            by_thread_size[rnd,row['tid'],size]+=row['bytes']
            if tid is not None and row['tid']!=tid:continue
            item=dict(round=rnd,tid=row['tid'],qpc=key[0],requested_B=size,stable_B=row['bytes'],phase=phase,
                      reservation_tag=row['reservation_tag'],relative_pages=row['pages'],concurrent_public_calls=row['context']['overlapping_project_call_intervals'])
            if phase=='settlement_to_camp':
                item['ms_after_result']=round((ns-markers[rnd])/1e6,4) if rnd in markers else None
                settlement.append(item)
            if size!=24576 or row['flags']!=4096:continue
            windows=[]
            for g in seat['groups']:
                if g['round']!=rnd:continue
                dt=(ns-g['last_ns'])/1e6
                if 7<=dt<32:
                    windows.append(dict(group=g['group'],kind=g['kind'],tick=g['tick'],source=g['source'],
                                        lanes=g['arrows'],ms_after_last_warning=dt,hud_created=g['hud_created']))
            assert len(windows)<=1
            if windows:
                item.update(windows[0])
                gx=rnd,item['group'],item['tick'],item['kind']
                v=vols.setdefault(gx,dict(keys=set(),bytes=0,offsets=[]))
                v['keys'].add(key);v['bytes']+=row['bytes'];v['offsets'].append(item['ms_after_last_warning'])
                matched.append(item)
            else:extra.append(item)
    return dict(room=room.name,pid=source['pid'],cold_selected_tid=tid,training_votes=seat['cold_tid_votes'],
                thread_scope='cold-selected TID' if tid is not None else 'all target-P1 TIDs because no unique cold candidate',
                groups=[dict(round=k[0],group=k[1],tick=k[2],kind=k[3],distinct_commits=len(v['keys']),stable_B=v['bytes'],
                             min_ms=min(v['offsets']),max_ms=max(v['offsets'])) for k,v in sorted(vols.items())],
                barrage_matched_positions=matched,other_24k_positions=extra,settlement_positions=settlement,
                warm_stable_B_by_thread_phase=[dict(round=r,tid=t,phase=p,stable_B=v) for (r,t,p),v in sorted(by_thread_phase.items())],
                warm_stable_B_by_thread_size=[dict(round=r,tid=t,size_B=n,stable_B=v) for (r,t,n),v in sorted(by_thread_size.items())])


if __name__=='__main__':
    room,out=map(Path,sys.argv[1:])
    result=measure(room);out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('groups',result['groups'])
    print('settlement KiB',sum(x['stable_B'] for x in result['settlement_positions'])/1024)

