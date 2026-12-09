from collections import Counter
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
util = runpy.run_path(str(HERE.parents[1]/'四人选卡'/'复算四席选卡.py'))
OPTIONS = ('SP_018', 'SP_002', 'SP_006')
ICONS = ('905024', '905040', '905023')
RUNS = ('cb87f6dac33d4ffbb12f62f271be572d', '823727a69f464d2ab48bf775821a06ec', '47a4e0f74bd44687b3857ed659ec5b45')


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def audit():
    observations = []
    peaks = {}
    for run in RUNS:
        folder = HERE/run
        raw = HERE.parent/'全局特效清理短回归'/run if run == RUNS[0] else folder
        frame = read(folder/'选卡晚潮帧时核对.json')
        for seat in ('1','2','3','4'):
            log = next(raw.glob('lua_player0'+seat+'_*.log'))
            game = util['read_game'](log, run, seat)
            _, streams, _ = util['load_seat'](log, run, seat)
            for batch in frame['batches']:
                tick, label = batch['tick'], batch['batch']
                choice = game['choices'][(tick,label)]
                for t,action,fields in streams[tick]:
                    if action == 'cards_visible' and t == choice['visible']:
                        items = [s.split(':') for s in fields['options'].split(',')]
                        break
                else:
                    raise ValueError('missing matched visible event')
                options, icons = map(list, zip(*items))
                measures = batch['per_seat'][seat]
                row = dict(room=run, seat=seat, tick=tick, batch=label, options=options, icons=icons,
                           max_inside_ms=measures['max_ms'], visible_qpc=t)
                observations.append(row)
                if seat=='4' and label=='r1.level17':
                    peak, = measures['over_50']
                    before = [a for a,ac,fs in streams[tick] if ac=='pulse' and a<=peak['qpc_start']]
                    after = [a for a,ac,fs in streams[tick] if ac=='pulse' and a>=peak['qpc_end']]
                    row = dict(row, peak_start_qpc=peak['qpc_start'], peak_end_qpc=peak['qpc_end'],
                               peak_start_after_cards_visible_ms=1000*(peak['qpc_start']-t),
                               previous_p4_pulse_before_peak_ms=1000*(peak['qpc_start']-max(before)),
                               next_p4_pulse_after_peak_ms=1000*(min(after)-peak['qpc_end']),
                               inside_p4_pulses=sum(peak['qpc_start']<=a<=peak['qpc_end'] and ac=='pulse' for a,ac,fs in streams[tick]))
                    with next(raw.glob('lua_player01_*.log')).open(encoding='utf-8-sig') as fh:
                        pulses=[]
                        for line in fh:
                            if f'tick={tick} event=NATURAL_CARD_PULSE ' in line:
                                f=dict(util['FIELDS'].findall(line))
                                pulses.append(int(f['counter_ns'])/1e9)
                    row['inside_p1_pulses']=sum(peak['qpc_start']<=v<=peak['qpc_end'] for v in pulses)
                    assert tuple(options)==OPTIONS and tuple(icons)==ICONS
                    peaks[run]=row

    others=[r for r in observations if (r['batch'],r['seat'])!=('r1.level17','4')]
    comparisons={}
    for name, predicate in (
        ('same_order_options_and_icons',lambda x:tuple(x['options'])==OPTIONS and tuple(x['icons'])==ICONS),
        ('same_three_options_and_icons_any_order',lambda x:set(zip(x['options'],x['icons']))==set(zip(OPTIONS,ICONS))),
        ('same_order_icons', lambda x:tuple(x['icons'])==ICONS),
        ('same_three_icons_any_order', lambda x:Counter(x['icons'])==Counter(ICONS))):
        comparisons[name]=[x for x in others if predicate(x)]
    singles={}
    for option,icon in zip(OPTIONS,ICONS):
        selected=[x for x in others if (option,icon) in zip(x['options'],x['icons']) and x['max_inside_ms'] is not None]
        smooth=[x for x in selected if x['max_inside_ms']<=50]
        singles[option+':'+icon]={'other_seat_windows':len(selected),'without_over_50':len(smooth),
                                 'same_seat_without_over_50':sum(x['seat']=='4' for x in smooth),
                                 'example': min(smooth,key=lambda s:s['max_inside_ms']) if smooth else None}
    result={'scope':'All four-seat common menus, one native personal first offer per seat per batch. Whole-window max measures the common visible interval, not the individual icon.',
            'seat_window_count':len(observations),'other_seat_window_count':len(others),
            'level17_p4':peaks,'same_offer_compare':comparisons,'individual_card_controls':singles}
    (HERE/'第17级P4牌面与对照.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print({r:(round(x['peak_start_after_cards_visible_ms'],3),x['inside_p4_pulses'],x['inside_p1_pulses']) for r,x in peaks.items()})
    print({k:len(v) for k,v in comparisons.items()})
    for k,v in singles.items():print(k,v['other_seat_windows'],v['without_over_50'],v['same_seat_without_over_50'])


if __name__=='__main__':
    audit()

