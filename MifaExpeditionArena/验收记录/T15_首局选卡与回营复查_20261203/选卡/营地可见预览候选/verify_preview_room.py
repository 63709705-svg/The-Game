"""Check one closed room, actual offers, native frames, and 4/8 MiB VA bands including allocator overhead."""
import argparse
from bisect import bisect_right
from collections import Counter
import json
from pathlib import Path
import struct
import sys

PROJECT = Path(__file__).resolve().parents[4]
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(PROJECT/'playtest_assets'))
from analyze_party_soak_stalls import frame_rows, native_frequency, present_streams, read, rows
from party_soak_performance import FIELD
from 逐局复核 import seat_markers


def preview_slots(stages):
    slots = []
    for i, r in enumerate(stages):
        if r['stage']!='begin':
            continue
        stop = next((j for j in range(i+1,len(stages)) if stages[j]['stage'] in ('leave_card','depart','no_space')),None)
        assert stop is not None
        segment = stages[i+1:stop]
        ready = [a for a in segment if a['stage']=='ready']
        assert len(ready)==1 and ready[0]['slot']==r['slot'] and ready[0]['option']==r['option']
        samples = [a['qpc'] for a in segment if a['stage']=='sample']
        assert len(samples)<=1
        ending = stages[stop]
        # A resize no_space marker follows hide(); only a preceding verified sample is a lower bound.
        stop_qpc = (samples or [ready[0]['qpc']])[-1] if ending['stage']=='no_space' else ending['qpc']
        assert r['qpc']<=ready[0]['qpc']<=stop_qpc<=ending['qpc']
        slots.append(dict(slot=int(r['slot']),option=r['option'],arm=r['arm'],begin_fill=r['qpc'],
            ready=ready[0]['qpc'],sample=samples[0] if samples else None,confirmed_until=stop_qpc,
            leave_marker=ending['qpc'],leave_stage=ending['stage'],actually_shown=(r['arm']=='shown')))
    return slots


def audit_log(room, seat, identity, arm, captures):
    events, stages, first_offer = [], [], None
    battles, locks, inputs, ends, ready = [], [], [], [], []
    seen_samples = set()
    for line in (room/identity['log']).open('rb'):
        if b'[MIFA]' not in line or not any(x in line for x in (
                b'counter_ns=', b'event=NATURAL_CASE ', b'event=CHOICE_INPUT_SYNC ', b'event=NATURAL_END ')):
            continue
        r = {k.decode():v.decode('utf8') for k,v in FIELD.findall(line)}
        assert r['run'] == room.name and r['client'] == seat
        if r['event']=='NATURAL_END':
            ends.append(r)
        if r['round']!='1':
            continue
        q = int(r['counter_ns'])/1e9 if 'counter_ns' in r else None
        if q is not None:
            events.append(q)
        if r['event']=='NATURAL_CASE':
            if r['name'] in ('prepare','start'):
                ready.append((r['name'],r['pass']))
        elif r['event']=='NATURAL_MARK':
            if r['source_event']=='TRAINING_PHASE' and r['phase']=='battle':
                battles.append(q)
            if r['source_event']=='TRAINING_LOCK':
                locks.append(q)
        elif r['event']=='CAMP_CARD_PREVIEW':
            assert r['seat']==seat
            if r['stage'] in ('ready','contents','sample','leave_card','begin'):
                assert r['arm']==('shown' if (int(seat)%2==1)==(arm=='odd') else 'hidden')
            stages.append(dict(r,qpc=q))
            if r['stage']=='sample':
                seen_samples.add(int(r['slot']))
        elif r['event']=='NATURAL_CARD_TRACE' and r['action']=='cards_visible' and first_offer is None:
            first_offer = dict(qpc=q, options=r['options'].split(','))
        elif r['event']=='CHOICE_INPUT_SYNC' and r.get('source')==seat:
            inputs.append(r)
    assert len(battles)==len(locks)==len(ends)==1 and ends[0]['failures']=='0'
    assert ready==[('prepare','1'),('start','1')] and first_offer and inputs
    assert inputs[0]['origin']=='ui' and inputs[0]['accepted']=='1'
    assert inputs[0]['option'] in [s.split(':')[0] for s in first_offer['options']]
    assert events and max((s['qpc'] for s in stages),default=0)<=battles[0]+.050
    if arm=='none':
        assert not stages
    ready_cards = [a for a in stages if a['stage']=='ready']
    names = [r['option'] for r in ready_cards]
    fully_exposed = len(names)==3 and seen_samples=={1,2,3} and any(r['stage']=='finished' for r in stages)
    assert names==[v.split(':')[0] for v in first_offer['options'][:len(names)]]
    files = []
    for card in ready_cards:
        expect = int(card['arm']=='shown')
        assert int(card['hard_button_visible'])==expect and card['capture_input']=='0'
        slot = int(card['slot'])
        assert any(x['stage']=='contents' and x['slot']==str(slot) and x['option']==card['option']
                   and x['font_sizes']=='34,30,20,24,19' for x in stages)
        if captures and slot in seen_samples:
            p = captures/f'campcard_{room.name}_p{seat}_slot{slot}.png'
            with p.open('rb') as f:
                head = f.read(24)
            assert head[:8]==bytes.fromhex('89504e470d0a1a0a')
            assert struct.unpack('>II',head[16:24])==(int(card['width']),int(card['height']))
            files.append(p.name)
    return dict(first_qpc=min(events),battle=battles[0],outcome=locks[0],first_offer=first_offer,
                first_accepted=inputs[0]['option'],passed_cases=ends[0]['cases'],stages=stages,
                complete_exposure=fully_exposed and any(c['arm']=='shown' for c in ready_cards),
                complete_sequence=fully_exposed,slots=preview_slots(stages),screenshots=files)


def frame_summary(frames):
    return dict(count=len(frames),max_ms=max((f[2] for f in frames),default=None),
                slow=[dict(start=f[0],end=f[1],ms=f[2]) for f in frames if f[2]>=150])


def main(room, frames, arm, captures):
    perf = room/'performance'
    meta = read(perf/'seat_processes.json')
    argv = read(room/'supervised_gameplay_launch.json')
    assert argv['run']==room.name
    selected=[a.split('@',1)[1] for a in argv['gameplay_options'] if a.startswith('lua_mifa_camp_card_preview@')]
    assert selected==([] if arm=='none' else [arm])
    capture_requested='lua_mifa_camp_card_preview_capture@yes' in argv['gameplay_options']
    assert captures is None or capture_requested
    dxgi = read(perf/'seat-present.json')
    quality = read(frames.with_name('dxgi_capture_quality.json'))
    pid_to_seat = {m['pid']:s for s,m in meta['seats'].items()}
    assert quality['capture']==dxgi and room.name==meta['run']==dxgi['run']
    assert set(dxgi['pids'])==set(pid_to_seat) and dxgi['events_lost']==dxgi['log_buffers_lost']==0
    hz = read(perf/'frame_capture.json')['clock_start']['frequency_hz']
    assert hz==native_frequency(perf/'seat-present.etl')
    vm = perf/'party-soak-vm'
    vm_receipt, armed = read(vm/'receipt.json'),read(vm/'armed.json')
    assert vm_receipt['run']==armed['run']==room.name and armed['pids']=={str(p):s for p,s in pid_to_seat.items()}
    assert vm_receipt['frequency_hz']==hz and vm_receipt['read_status']==[0]
    assert not any(vm_receipt[k] for k in ('errors','events_lost','realtime_buffers_lost','consumer_events_lost','guard_exit'))
    va = {s:[] for s in meta['seats']}
    for r in rows(vm/'vm.csv'):
        assert pid_to_seat[int(r['pid'])]==r['seat']
        size=int(r['size_B'])
        band=next((m for m in (4,8) if m*(1<<20)<=size<=m*(1<<20)+131072),None)
        if int(r['op'])==98 and int(r['flags'])==0x3000 and band:
            va[r['seat']].append(dict(qpc=int(r['qpc_ticks'])/hz,tid=int(r['tid']),bytes=size,band_MiB=band))
    streams,clocks,_ = present_streams(frames,pid_to_seat,hz)
    result = {}
    for seat,m in sorted(meta['seats'].items()):
        info = audit_log(room,seat,m,arm,captures)
        battle,end = info['battle'],info['outcome']
        earliest = info['first_qpc']
        _,_,_,menu_pauses,accepted=seat_markers(room/m['log'],room.name,seat)
        real_choices=[dict(batch=k[2],reward=k[3],mode=w['mode'],options=w['cards'],selected=w['picked'],
                           visible=w['cards_visible'],touch=w['touch_begin'],sent=w['CHOICE_INPUT_SENT'])
                      for k,w in sorted(accepted.items()) if k[0]==1]
        assert real_choices and real_choices[0]['visible']==info['first_offer']['qpc']
        assert all(battle<w['visible']<=w['touch']<=w['sent']<end for w in real_choices)
        assert all(any(a<=w['visible']<=w['sent']<=b for a,b in menu_pauses[1]) for w in real_choices)
        windows = sorted((w['visible'],w['touch']) for w in real_choices)
        opens = [x for x,_ in windows]
        boundaries = sorted({battle,*(x for pair in windows for x in pair)})
        def phase(q):
            if q<battle:
                return 'camp'
            i = bisect_right(opens,q)-1
            return 'selectable' if i>=0 and q<=windows[i][1] else 'other_round'
        all_frames = [f for f in frame_rows(streams,clocks,seat,earliest,end) if earliest<=f[0] and f[1]<=end]
        bins = {k:[] for k in ('camp','selectable','other_round','phase_boundary')}
        for f in all_frames:
            left,right=phase(f[0]),phase(f[1])
            index = bisect_right(boundaries,f[0])
            interior = index<len(boundaries) and boundaries[index]<f[1]
            bins[left if left==right and not interior else 'phase_boundary'].append(f)
        big = [dict(e,phase=phase(e['qpc'])) for e in va[seat] if earliest<=e['qpc']<=end]
        win_state=[]
        for v in rows(perf/f'P{seat}'/'process.csv'):
            assert int(v['pid'])==m['pid']
            if earliest<=float(v['qpc_s'])<=end:
                win_state.append(dict(qpc=float(v['qpc_s']),foreground=int(v['foreground']),
                    minimized=int(v['minimized']),window_observed=int(v['window_observed']),
                    width=int(v['client_w']),height=int(v['client_h'])))
        def screen_state(start,end):
            inside=[x for x in win_state if start<=x['qpc']<=end]
            return dict(samples=len(inside),observed=sum(x['window_observed'] for x in inside),
                        foreground=sum(x['foreground'] for x in inside),minimized=sum(x['minimized'] for x in inside),
                        resolutions=sorted({(x['width'],x['height']) for x in inside}))
        for slot in info['slots']:
            for name,a,b in [('fill',slot['begin_fill'],slot['ready']),('holding',slot['ready'],slot['confirmed_until'])]:
                contained=[f for f in frame_rows(streams,clocks,seat,a,b) if a<=f[0]<=f[1]<=b]
                crossing=[f for f in frame_rows(streams,clocks,seat,a,b) if f not in contained and f[2]>=150]
                slot[name]=dict(start_qpc=a,end_qpc=b,seconds=b-a,whole=frame_summary(contained),screen=screen_state(a,b),
                    crossing_slow=[dict(start=f[0],end=f[1],ms=f[2]) for f in crossing],
                    near_size_reserves=[e for e in big if a<=e['qpc']<b])
        first_show = next((r['qpc'] for r in info['stages'] if r['stage']=='begin'),None)
        info.update(actual_selectable=real_choices,armed_before_first_fill=(armed['armed_qpc']<=first_show and streams[seat][0][0]<=first_show) if first_show else None,
                    vm_start_qpc=armed['armed_qpc'],dxgi_start_qpc=streams[seat][0][0],
                    earliest_log_before_full_trace=earliest<max(armed['armed_qpc'],streams[seat][0][0]),
                    whole=frame_summary(all_frames),phases={k:frame_summary(v) for k,v in bins.items()},
                    window_state=dict(camp=screen_state(earliest,battle),battle=screen_state(battle,end)),
                    reserve_commit_4_or_8=big,
                    reserve_commit_counts=dict(Counter(f"{r['phase']}/{r['band_MiB']}MiB" for r in big)))
        result[seat] = info
    return dict(room=room.name,arm=arm,capture_requested=capture_requested,seats=result)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('room',type=Path)
    p.add_argument('frames',type=Path)
    p.add_argument('arm',choices=['odd','even','none'])
    p.add_argument('output',type=Path)
    p.add_argument('--captures',type=Path)
    a=p.parse_args()
    obj=main(a.room,a.frames,a.arm,a.captures)
    a.output.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
    print({s:(d['complete_exposure'],d['first_accepted'],len(d['whole']['slow'])) for s,d in obj['seats'].items()})
