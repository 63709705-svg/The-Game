"""Link each retired ordinary sound to its original native playback, mute/stop calls and four-seat presents."""
from collections import defaultdict,Counter
from pathlib import Path
import bisect,csv,json,re,statistics,sys
def rows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:yield from csv.DictReader(f)
def save(p,data):
    if data:
        with p.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in data for k in r)));w.writeheader();w.writerows(data)
def read(p):return json.loads(p.read_text(encoding='utf8'))
def dist(data):
    v=list(data)
    return {'n':len(v),'min':min(v),'median':statistics.median(v),'max':max(v)} if v else {'n':0}
def native(f,room,seat):
    windows={};voices=defaultdict(dict);plays={};events=defaultdict(list)
    for line in f.open(encoding='utf-8-sig',errors='replace'):
        if not any(x in line for x in ('event=CHOICE_STOP_','event=FEEDBACK_AUDIO ','event=NATURAL_MARK ','event=NATURAL_CARD_TRACE ')):continue
        r=dict(re.findall(r'\b(\w+)=([^\s]+)',line))
        assert r['run']==room and int(r['client'])==seat
        if r['event']=='FEEDBACK_AUDIO' and int(r['viewer'])==seat:
            if r['bus']=='ordinary' and r['native']=='1':plays[r['kind'],r['token']]=r
            if r['kind']=='choice_open':events[int(r['tick'])].append(r)
        elif r['event']=='CHOICE_STOP_WINDOW':
            seq=int(r['seq']);windows.setdefault(seq,{})[r['action']]=r
        elif r['event']=='CHOICE_STOP_VOICE':voices[int(r['voice'])][r['action']]=r
        elif r['event']=='NATURAL_CARD_TRACE' or (r['event']=='NATURAL_MARK' and r.get('source_event')=='CHOICE_WORLD'):
            events[int(r['tick'])].append(r)
    result=[];word=[]
    for seq,events_at in sorted(windows.items()):
        opened,closed=events_at['open'],events_at['close'];arm=opened['arm'];tick=int(opened['tick'])
        assert int(closed['tick'])==tick and arm==('immediate' if (seq-1+seat-1)%4<2 else 'delayed')
        assert int(closed['queued'])==0
        expected=int(opened['ordinary']);at=int(opened['counter_ns']);off=int(closed['counter_ns'])
        current=[piece for _,piece in sorted(voices.items()) if int(piece['retired']['seq'])==seq]
        assert len(current)==expected
        world=[a for a in events[tick] if a.get('source_event')=='CHOICE_WORLD']
        assert [a['paused'] for a in world]==['1','0']
        game_at=int(world[0]['counter_ns']);game_off=int(world[1]['counter_ns'])
        vis=[int(a['counter_ns']) for a in events[tick] if a.get('action')=='cards_visible']
        clicks=[int(a['counter_ns']) for a in events[tick] if a.get('action')=='request_begin']
        card_audio=[a for a in events[tick] if a.get('kind')=='choice_open']
        assert vis and clicks and len(vis)==len(clicks)==len(card_audio)
        assert all(a['native']=='1' and a['sound']=='134299899' for a in card_audio)
        assert at<=game_at<=min(vis)<min(clicks)<=off<=game_off
        win=dict(seat=seat,seq=seq,tick=tick,arm=arm,ordinary=expected,exposed=int(expected>0),open_ns=at,
                 world_ns=game_at,close_ns=off,world_close_ns=game_off,first_visible_ns=min(vis),first_click_ns=min(clicks),
                 world_to_first_click_ms=(min(clicks)-game_at)/1e6,real_cards=len(clicks))
        result.append(win)
        for c in current:
            r=c['retired'];s=c['native_stop'];m=c.get('mute');v=plays[r['kind'],r['token']]
            assert s['ok']=='1' and (arm=='immediate' and m is None and s['reason']=='pause' or arm=='delayed' and m['ok']=='1' and s['reason']=='deadline')
            ret=int(r['begin_ns']);start=int(s['begin_ns']);finish=int(s['end_ns']);delay=(start-int(m['end_ns']))/1e6 if m else None
            assert at<=ret<=start<=finish<=off and (m is None or delay>=350)
            word.append(dict(seat=seat,seq=seq,tick=tick,arm=arm,voice=int(r['voice']),kind=r['kind'],token=r['token'],
                        native_key=v['sound'],original_path=v['path'],original_frame=int(v['frame']),ttl_steps=int(r['remaining']),
                        retired_ns=ret,mute_start_ns=int(m['begin_ns']) if m else '',mute_end_ns=int(m['end_ns']) if m else '',
                        mute_call_ms=(int(m['end_ns'])-int(m['begin_ns']))/1e6 if m else None,stop_start_ns=start,stop_end_ns=finish,
                        stop_call_ms=(finish-start)/1e6,mute_return_to_stop_ms=delay,retired_to_stop_ms=(start-ret)/1e6))
    return result,word
def main(room,out):
    out.mkdir(parents=True,exist_ok=True)
    seats=read(room/'performance/seat_processes.json')['seats'];menus=[];sounds=[]
    for s,entry in seats.items():
        ws,vs=native(room/entry['log'],room.name,int(s));menus+=ws;sounds+=vs
    by=defaultdict(list)
    for w in menus:by[w['seq']].append(w)
    assert all(len(v)==4 and len(set(w['tick'] for w in v))==1 and sum(w['arm']=='immediate' for w in v)==2 for v in by.values())
    hz=read(room/'performance/frame_capture.json')['clock_start']['frequency_hz']
    relations=[];summaries={}
    for label,stream,stats_folder in [('dxgi','DXGI/dxgi_frames.csv','DXGI'),('frameview','performance/present.csv','FrameView')]:
        stats=read(room/stats_folder/'choice_frames.json');source={int(r['seat']):{} for r in menus}
        for r in rows(room/stats_folder/'choice_windows.csv'):source[int(r['seat'])][int(r['tick'])]=r
        ref={e['pid']:(int(s),int(stats['seats'][s]['swapchain'],16)) for s,e in seats.items()};frames=defaultdict(list)
        for f in rows(room/stream):
            owner=int(f['ProcessId'])
            if owner not in ref:continue
            seat,chain=ref[owner]
            if int(f['SwapChainAddress'],16)!=chain:continue
            stop=int(f['QpcTime'])*10**9//hz;delta=round(float(f['MsBetweenPresents'])*1e6)
            if delta>0:frames[seat].append((stop-delta,stop))
        for s in frames:frames[s]=sorted(set(frames[s]),key=lambda pair:pair[1])
        ends={s:[p[1] for p in v] for s,v in frames.items()}
        for w in menus:
            seat,tick=w['seat'],w['tick'];row=source[seat][tick]
            for name in ('max_ms','coverage_pct','frames','over50','over250','over1000'):w[label+'_'+name]=float(row[name]) if row[name] else None
            these=[v for v in sounds if v['seat']==seat and v['tick']==tick]
            a=w['open_ns'];b=w['close_ns'];lo=max(0,bisect.bisect_left(ends[seat],a)-1);hi=bisect.bisect_right(ends[seat],b)+1
            for start,end in frames[seat][lo:hi]:
                if start>=b or end<=a or end-start<=250000000:continue
                relations.append(dict(source=label,seat=seat,tick=tick,arm=w['arm'],exposure=w['ordinary'],frame_start=start,frame_end=end,
                    ms=(end-start)/1e6,from_open_ms=(start-a)/1e6,from_actual_stop_ms=','.join(f"{(start-v['stop_start_ns'])/1e6:.3f}" for v in these)))
        summaries[label]=stats['pooled']
    save(out/'choice_stop_windows.csv',menus);save(out/'choice_stop_voices.csv',sounds);save(out/'slow_frames.csv',relations)
    result=dict(run=room.name,worlds=len(by),seats=len(menus),sources=summaries,slow=relations,arms={})
    for arm in ('immediate','delayed'):
        ws=[w for w in menus if w['arm']==arm];vs=[v for v in sounds if v['arm']==arm];exposed=[w for w in ws if w['exposed']]
        result['arms'][arm]=dict(windows=len(ws),exposed=len(exposed),voices=len(vs),voice_kinds=dict(Counter(v['kind'] for v in vs)),
           original_paths=dict(Counter(v['original_path'] for v in vs)),native_stop_call_ms=dist(v['stop_call_ms'] for v in vs),
           native_mute_call_ms=dist(v['mute_call_ms'] for v in vs if v['mute_call_ms'] is not None),retired_to_stop_ms=dist(v['retired_to_stop_ms'] for v in vs),
           mute_return_to_stop_ms=dist(v['mute_return_to_stop_ms'] for v in vs if v['mute_return_to_stop_ms'] is not None),
           native_click_ms=dist(w['world_to_first_click_ms'] for w in ws),cards=sum(w['real_cards'] for w in ws),
           exposed_dxgi_max=dist(w['dxgi_max_ms'] for w in exposed if w['dxgi_max_ms'] is not None),exposed_sdk_max=dist(w['frameview_max_ms'] for w in exposed if w['frameview_max_ms'] is not None))
    (out/'choice_stop_summary.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8')
    print('worlds',len(by),'seat windows',len(menus),'voices',len(sounds),'slow',len(relations))
if __name__=='__main__':main(*(Path(v) for v in sys.argv[1:]))
