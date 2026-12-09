"""Match original independent-party second-long windows by exact seat, tick, ordinary voice IDs and cards."""
from pathlib import Path
import csv,sys
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as h:return list(csv.DictReader(h))
def main(room,out):
    base=room.parent;old='ab9b788685574cfdb6076bf16f11a189'
    expected=[r for r in read(base/'长帧期间四席实际操作/六次秒峰前的普通声部.csv') if r['run']==old]
    stats={}
    for name,where in [('original',base/old),('current',room)]:
        stats[name]={(r['seat'],r['tick']):r for r in read(where/'DXGI/choice_windows.csv')}
    new=read(out/'choice_stop_voices.csv');menus={(w['seat'],w['tick']):w for w in read(out/'choice_stop_windows.csv')}
    result=[]
    for tick,slow,seat in sorted(set((r['tick'],r['slow_seat'],r['observed_seat']) for r in expected),key=lambda t:(int(t[0]),t[2])):
        ref=[r for r in expected if (r['tick'],r['observed_seat'])==(tick,seat)]
        curr=[v for v in new if (v['tick'],v['seat'])==(tick,seat)]
        prev=stats['original'][seat,tick];now=stats['current'][seat,tick];w=menus[seat,tick]
        mapping={r['token']:r for r in ref}
        matched=all(v['token'] in mapping and v['kind']==mapping[v['token']]['kind'] and v['original_path']==mapping[v['token']]['native_path'] and
                    str(v['native_key'])==mapping[v['token']]['sound'] and int(v['ttl_steps'])+int(mapping[v['token']]['age_frames'])==int(mapping[v['token']]['project_lifetime_frames']) for v in curr)
        result.append(dict(tick=tick,original_slow_seat=slow,observed_seat=seat,original_affected=int(slow==seat),current_arm=w['arm'],
           identical_cards_and_pick=int(prev['offers']==now['offers'] and prev['choices']==now['choices']),
           identical_voices_and_age=int(len(curr)==len(ref) and matched),original_voice_tokens=','.join(sorted(mapping)),
           current_voice_tokens=','.join(sorted(v['token'] for v in curr)),old_dxgi_complete_max_ms=prev['max_ms'],current_dxgi_complete_max_ms=now['max_ms'],
           old_coverage_pct=prev['coverage_pct'],current_coverage_pct=now['coverage_pct'],current_native_stop_after_retire_ms=','.join(v['retired_to_stop_ms'] for v in curr),
           current_native_click_ms=w['world_to_first_click_ms']))
    with (out/'historical_same_sounds.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(result[0]));w.writeheader();w.writerows(result)
    print('Old original slow-seat matches',[(r['tick'],r['observed_seat'],r['current_arm'],r['identical_voices_and_age'],r['identical_cards_and_pick'],r['old_dxgi_complete_max_ms'],r['current_dxgi_complete_max_ms']) for r in result if r['original_affected']])
if __name__=='__main__':main(*(Path(x) for x in sys.argv[1:]))
