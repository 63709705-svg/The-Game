"""Join only verified REP STOSB sites to observed R8/RCX/AL and actual Present intervals."""
import json
from pathlib import Path
import sys

SIZES={512*256*4,512*512*4,1024*512*4,1024*1024*4,2048*1024*4}
def extract(room):
    join=room/'本次快照与四席原生提交对时.json'
    observed={(i['seat'],i['tick']):i for i in json.loads(join.read_text(encoding='utf8'))} if join.exists() else {}
    probes=[json.loads(s) for s in (room/'performance/choice-stacks/captures.jsonl').read_text().splitlines()]
    records=[]
    for p in probes:
        case=observed.get((p['seat'],p['tick']))
        for th in p['sample'].get('threads',[]):
            raw=th.get('texture_clear_counts')
            if not raw:continue
            row={'seat':p['seat'],'tick':p['tick'],'tid':th['tid'],'stack_status':th['stack_status'],
                 'minimum_sample_separation_ms':raw['minimum_sample_separation_ms'],
                 'maximum_sample_separation_ms':raw['maximum_sample_separation_ms']}
            for side in ('first','second'):
                count=raw[side]
                if count:
                    row[side]={**count,'matches_known_engine_size':count['r8_input_bytes'] in SIZES,
                               'remaining_within_input':0<=count['rcx_remaining_bytes']<=count['r8_input_bytes']}
            if raw['first'] and raw['second'] and th['same_pc'] and th['same_sp'] and th['identical_bounded_stack']:
                a,b=raw['first'],raw['second']
                if a['r8_input_bytes']==b['r8_input_bytes'] and a['al_fill_byte']==b['al_fill_byte']:
                    row['change_in_remaining_bytes']=b['rcx_remaining_bytes']-a['rcx_remaining_bytes']
            if case:row['observed_native_frame_contexts']=case['observed'][1:]
            records.append(row)
    out={'run':room.name,'captured_menu_count':len(probes),'observed_texture_threads':len(records),
         'known_input_sizes_bytes':sorted(SIZES),'records':records}
    return out

if __name__=='__main__':
    room=Path(sys.argv[1])
    data=extract(room)
    (room/'动态文字纹理实际字节数.json').write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf8')
    print(json.dumps(data,ensure_ascii=False))
