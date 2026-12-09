"""Join verified Windows thread queries to physically observed card phases in one target process."""
from pathlib import Path
from decimal import Decimal
import argparse,csv,json
def read(path):
    with path.open(encoding='utf-8-sig',newline='') as stream:return list(csv.DictReader(stream))
def sec(stamp):return Decimal(stamp)/Decimal(10**9)
def overlaps(a,b,left,right):return a<right and b>left
def locate(menus,seat,tick,a,b):
    found=[]
    for m in menus:
        if m['seat']!=seat or m['tick']!=str(tick):continue
        left,right=sec(m['open']),sec(m['closed'])
        if not overlaps(a,b,left,right):continue
        lo,hi=sec(m['first_possible_visible']),sec(m['visible'])
        click=sec(m['native_request'])
        if b<=lo:phase='fully_before_native_build'
        elif a>=hi and b<=click:phase='fully_after_visibility_before_input'
        elif a>=click:phase='fully_after_input'
        elif lo<=a<=b<=hi:phase='fully_inside_visibility_transition'
        else:phase='spans_phase_boundary'
        contained=left<=a<=b<=right
        found.append(dict(token=m['token'],seat=seat,tick=int(tick),arm=m['arm'],sequence=int(m['sequence']),
              pause_sequence=int(m['pause_sequence']),reward_in_pause=int(m['reward_in_pause']),
              entire_interval_in_this_reward=contained,phase=phase,
              onset_from_possible_build_ms=round(float((a-lo)*1000),3),
              onset_from_verified_visible_ms=round(float((a-hi)*1000),3)))
    return found
def main():
    parser=argparse.ArgumentParser()
    for key in ('room','display','out'):parser.add_argument(key,type=Path)
    args=parser.parse_args();room=args.room
    menus=read(args.display/'display_menus.csv')
    wait=json.loads((room/'实际等待链与原生呈现.json').read_text(encoding='utf-8'))
    assert wait['run']==room.name
    queries=[]
    for index,q in enumerate(wait['queries']):
        raw=q['raw'];seat=raw['seat'];tick=raw['tick']
        result=dict(index=index,status=raw['status'],verified_present_thread_and_frame=q['verified'],seat=seat,tick=tick,nodes=raw.get('nodes',[]))
        if 'qpc_start' in raw and 'qpc_end' in raw:
            a,b=Decimal(str(raw['qpc_start'])),Decimal(str(raw['qpc_end']))
            result['display_phases']=locate(menus,seat,tick,a,b)
        queries.append(result)
    slow=[]
    for r in read(room/'DXGI/slow_choice_presents.csv'):
        if Decimal(r['ms'])<=250:continue
        a,b=Decimal(r['from_qpc']),Decimal(r['to_qpc'])
        indices=[i for i,q in enumerate(wait['queries']) if q['verified'] and q['raw']['seat']==r['seat'] and
                 q['raw']['tick']==int(r['tick']) and a-Decimal('.000002')<=Decimal(str(q['raw']['qpc_start'])) and
                 Decimal(str(q['raw']['qpc_end']))<=b+Decimal('.000002')]
        slow.append(dict(seat=r['seat'],tick=int(r['tick']),ms=float(r['ms']),display_phases=locate(menus,r['seat'],r['tick'],a,b),
                         verified_query_indices=indices))
    worlds={(m['seat'],m['world_open'],m['world_close']) for m in menus}
    tails=[dict(seat=s,world_open_ns=a,past_gate_s=round(float(sec(b)-sec(a))-3.5,4)) for s,a,b in worlds if sec(b)-sec(a)>Decimal('3.5')]
    args.out.write_text(json.dumps(dict(run=room.name,queries=queries,menu_frames_over250ms=slow,worlds_with_time_after_gate_3_5s=tails,
      limits='A query taken after a 150 ms silence cannot explain that interval onset. A single thread node or unsupported wait has no identified owner.'),ensure_ascii=False,indent=2),encoding='utf-8')
    print(room.name,'slow DXGI menu intervals',len(slow),'verified WCT',sum(q['verified_present_thread_and_frame'] for q in queries),'windows longer than gate',len(tails))
if __name__=='__main__':main()
