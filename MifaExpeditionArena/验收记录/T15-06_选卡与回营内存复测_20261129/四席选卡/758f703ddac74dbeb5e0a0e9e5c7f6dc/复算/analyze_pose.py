"""Join each real all-seat animation lock and card window to original displays and submits."""
from pathlib import Path
import argparse,bisect,csv,json,re,statistics
from collections import Counter,defaultdict
from decimal import Decimal
FIELDS=re.compile(r'\b(\w+)=([^\s]+)')
def json_read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f:yield from csv.DictReader(f)
def write_csv(path,rows):
    if not rows:return
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def native(path, run, seat):
    pauses=defaultdict(dict);events=defaultdict(list)
    with path.open(encoding='utf-8-sig',errors='replace') as f:
        for line in f:
            if not any(a in line for a in (' event=NATURAL_POSE ',' event=NATURAL_CARD_TRACE ',' event=NATURAL_MARK ',' event=FEEDBACK_AUDIO ')):continue
            kv=dict(FIELDS.findall(line))
            assert kv['run']==run and int(kv['client'])==seat
            if kv['event']=='NATURAL_POSE':
                seq=int(kv['sequence']);key=kv['stage'];stop=pauses[seq]
                if key=='late_unit':
                    stop.setdefault('late',[]).append(kv)
                else:
                    assert key not in stop;stop[key]=kv
            elif kv['event']=='NATURAL_CARD_TRACE':
                events[int(kv['tick'])].append(kv)
            elif kv['event']=='NATURAL_MARK' and kv.get('source_event')=='CHOICE_WORLD':
                events[int(kv['tick'])].append(kv)
            elif kv['event']=='FEEDBACK_AUDIO' and kv.get('kind')=='choice_open' and int(kv['viewer'])==seat:
                events[int(kv['tick'])].append(kv)
    out=[]
    for seq,p in sorted(pauses.items()):
        tick=int(p['open']['tick']);arm=p['open']['arm']
        assert arm==('delayed' if (seq-1)%4 in (1,2) else 'immediate')
        assert all(int(p[key]['battle'])==tick for key in ('open','ready') if key in p)
        tags=['open','before','apply_begin','apply_end','after','release','closed']
        assert all(k in p for k in tags),(seq,p.keys())
        assert all(int(p[k]['tick'])==int(p[k]['battle'])==tick for k in tags)
        ns={k:int(p[k]['counter_ns']) for k in tags}
        assert [ns[k] for k in tags]==sorted(ns.values())
        steps=int(p['before']['steps'])
        assert steps==(7 if arm=='delayed' else 0)
        before=p['before'];after=p['after']
        assert int(before['players'])+int(before['enemies'])==int(before['exists'])
        assert int(before['exists'])==int(before['immobile'])==int(before['uncontrollable'])>0
        assert int(after['exists'])==int(after['posed'])==int(after['immobile'])==int(after['uncontrollable'])>0
        if arm=='delayed':
            d=p['deferred'];assert int(d['steps'])==0 and int(d['immobile'])==int(d['exists'])==int(d['uncontrollable'])
        world=[kv for kv in events[tick] if kv['event']=='NATURAL_MARK']
        assert len(world)==2 and [kv['paused'] for kv in world]==['1','0']
        wo,wc=(int(kv['counter_ns']) for kv in world)
        real=[int(kv['counter_ns']) for kv in events[tick] if kv.get('action')=='request_begin']
        visible=[int(kv['counter_ns']) for kv in events[tick] if kv.get('action')=='cards_visible']
        sound=[kv for kv in events[tick] if kv['event']=='FEEDBACK_AUDIO']
        assert real and visible and sound and all(kv['native']=='1' and kv['sound']=='134299899' for kv in sound)
        assert ns['open']<=wo<=min(visible)<=min(real)<=wc
        assert (ns['apply_end']<=wo if arm=='immediate' else wo<=ns['apply_begin'])
        out.append(dict(seat=seat,sequence=seq,tick=tick,arm=arm,subjects=int(before['exists']),
                        players=int(before['players']),enemies=int(before['enemies']),
                        posed_before=int(before['posed']),posed_after=int(after['posed']),before_steps=steps,
                        after_steps=int(after['steps']),late_units=len(p.get('late',[])),open_ns=ns['open'],
                        world_open=wo,world_close=wc,first_visible=min(visible),first_native_request=min(real),
                        apply_start=ns['apply_begin'],apply_end=ns['apply_end'],apply_ms=(ns['apply_end']-ns['apply_begin'])/1e6,
                        open_to_apply_ms=(ns['apply_begin']-ns['open'])/1e6,world_to_visible_ms=(min(visible)-wo)/1e6,
                        world_to_first_request_ms=(min(real)-wo)/1e6,actual_rewards=len(real),native_sounds=len(sound),
                        complete_steps=int(p['release']['steps'])))
    return out

def main():
    parser=argparse.ArgumentParser();parser.add_argument('room',type=Path);parser.add_argument('out',type=Path);args=parser.parse_args()
    room,out=args.room,args.out;out.mkdir(exist_ok=True,parents=True);manifest=json_read(room/'performance/seat_processes.json')
    hz=json_read(room/'performance/frame_capture.json')['clock_start']['frequency_hz']
    rooms={s:native(room/v['log'],room.name,int(s)) for s,v in manifest['seats'].items()}
    seqs=[[(r['sequence'],r['tick'],r['arm'],r['subjects'],r['posed_before'],r['posed_after'],r['complete_steps']) for r in group] for group in rooms.values()]
    assert len(rooms)==4 and all(x==seqs[0] for x in seqs)
    native_rows=[r for group in rooms.values() for r in group]
    write_csv(out/'pose_native.csv',native_rows)
    bins=[];long=[];sums=[]
    for source,stream,stats in [('dxgi',room/'DXGI/dxgi_frames.csv',room/'DXGI/choice_frames.json'),('frameview',room/'performance/present.csv',room/'FrameView/choice_frames.json')]:
        heads=json_read(stats)
        allowed={v['pid']:(s,int(heads['seats'][s]['swapchain'],16)) for s,v in manifest['seats'].items()}
        frames=defaultdict(list)
        for f in read_csv(stream):
            pid=int(f['ProcessId'])
            if pid not in allowed:continue
            seat,chain=allowed[pid]
            if int(f['SwapChainAddress'],16)!=chain:continue
            end=int(f['QpcTime'])*1000000000//hz;ms=Decimal(f['MsBetweenPresents']);duration=int(ms*1000000)
            if duration>0:frames[seat].append((end-duration,end))
        for seat, menus in rooms.items():
            timeline=sorted(set(frames[seat]),key=lambda x:x[1]);ends=[b for _,b in timeline]
            for m in menus:
                anchor=m['open_ns'];ap=m['apply_start'];end=m['world_close'];ident={k:m[k] for k in ('seat','sequence','tick','arm')}
                selection=[(a,b) for a,b in timeline[max(0,bisect.bisect_left(ends,anchor)-1):bisect.bisect_right(ends,end)+1] if a<end and b>anchor]
                for a,b in selection:
                    ms=(b-a)/1e6
                    if ms<=250:continue
                    long.append(dict(source=source,**ident,start_ns=a,end_ns=b,ms=ms,
                                     start_from_world_ms=(a-m['world_open'])/1e6,start_from_apply_ms=(a-ap)/1e6,
                                     start_from_first_visible_ms=(a-m['first_visible'])/1e6,
                                     relation='ends_before_apply' if b<=ap else 'starts_after_apply' if a>=m['apply_end'] else 'crosses_apply'))
                for region,lo,hi in [('whole',anchor,end),('open_0_150',anchor,anchor+150000000),
                         ('open_0_250',anchor,anchor+250000000),('apply_0_150',ap,ap+150000000),
                         ('apply_0_250',ap,ap+250000000),('before_apply',anchor,ap)]:
                    hi=min(hi,end)
                    if hi<=lo:continue
                    intervals=[(a,b) for a,b in selection if a<hi and b>lo]
                    last=lo;covered=0
                    for a,b in intervals:
                        covered+=max(0,min(hi,b)-max(last,lo,a));last=max(last,b)
                    starts=[(b-a)/1e6 for a,b in intervals if lo<=a<hi]
                    bins.append(dict(source=source,**ident,region=region,duration_ms=(hi-lo)/1e6,coverage_ms=covered/1e6,
                                     starts=len(starts),max_started_ms=max(starts,default=None),
                                     started_over250=sum(v>250 for v in starts),started_over1000=sum(v>1000 for v in starts)))
        sums.append(dict(source=source,raw_seat_counts={k:len(v) for k,v in frames.items()},pooled=heads['pooled']))
    write_csv(out/'pose_intervals.csv',bins);write_csv(out/'pose_slow.csv',long)
    summary=dict(run=room.name,menus=len(native_rows),unique_worlds=len(seqs[0]),source_details=sums,slow=long)
    (out/'pose_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print('world freezes',len(seqs[0]),'seat windows',len(native_rows),'slow source pairs',len(long))
if __name__=='__main__':main()

