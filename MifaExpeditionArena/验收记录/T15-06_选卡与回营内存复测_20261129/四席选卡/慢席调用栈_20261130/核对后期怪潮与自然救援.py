"""Cross-check four owners' actual late population samples and natural rescue receipts."""
from pathlib import Path
import json
import re
import sys


def summarize(room):
    result=json.loads((room/'performance/natural_party.json').read_text(encoding='utf8'))
    populations={}
    for log in sorted(room.glob('lua_player*.log')):
        samples=[]
        for line in log.open(encoding='utf8',errors='replace'):
            if 'round=1 ' not in line or ' event=NATURAL_POP ' not in line:
                continue
            fields=dict(re.findall(r'\b(\w+)=([^\s]+)',line))
            assert fields['run']==room.name
            samples.append(tuple(int(fields[k]) for k in ('tick','mobs','living','counter_ns')))
        assert samples
        populations[fields['client']]=samples
    assert len(populations)==4 and all(
        [entry[:3] for entry in entries]==[entry[:3] for entry in populations['1']]
        for entries in populations.values())
    per_seat={}
    for seat,entries in populations.items():
        late=[entry for entry in entries if entry[0]>=7200]
        peak=max(entry[1] for entry in late)
        at_peak=[entry for entry in late if entry[1]==peak]
        player=result['players'][seat]
        per_seat[seat]={'pid':player['pid'],'late_population_samples':len(late),'late_min_living':min(x[2] for x in late),
                'late_peak_monsters':peak,'sampled_peak_ticks':[x[0] for x in at_peak],
                'whole_fight_sampled_peak_monsters':max(x[1] for x in entries),
                'ghost_entries':player['ghost_entries'],'natural_rescue_attempts':len(player['rescue_attempts']),
                'rescues_completed':player['rescues_completed'],'outcome':player['outcome'],
                'source_native_stage_frames':player['stages'],'source_rescue_frames':player['rescue_event_windows']}
    return {'run':room.name,'late_start_tick':7200,'four_owner_population_series_equal':True,'seats':per_seat}


if __name__=='__main__':
    room=Path(sys.argv[1])
    data=summarize(room)
    (room/'后期怪潮与自然救援逐席.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
