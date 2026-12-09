"""Extract the game's own send counter with adjacent native QPC marks."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
PREFIX={'172963b3703c4edfa0b3a8ca1522e7c4':'09_26','ab9b788685574cfdb6076bf16f11a189':'14_4[78]',
        'a6c6dfd097f94fdf94776e090cacca16':'15_47'}


def main(logdir):
    out=[]
    for run,start in PREFIX.items():
        with (BASE/run/'DXGI'/'slow_choice_presents.csv').open(encoding='utf-8-sig',newline='') as stream:
            hitches=list(csv.DictReader(stream))
        for seat in ('1','2','3','4'):
            fname,=logdir.glob(f'test_account{seat}_2026_11_29_{start}_*.log')
            original=fname.read_bytes()
            lines=original.decode('utf-8-sig').splitlines()
            assert any(f'run={run}' in line for line in lines)
            counts=[]
            for no,line in enumerate(lines):
                m=re.fullmatch(r'.+\[ Info\]: 总计发送数据量:\s*(\d+)',line)
                if not m:continue
                def neighbor(increment):
                    pos=no+increment
                    while 0<=pos<len(lines):
                        found=re.search(r' counter_ns=(\d+)',lines[pos])
                        if found:return (pos+1,lines[pos],int(found[1])/1e9)
                        pos+=increment
                    return (None,None,None)
                prev,nxt=neighbor(-1),neighbor(1)
                counts.append(dict(number=no+1,line=line,value=int(m[1]),delta=int(m[1])-counts[-1]['value'] if counts else None,
                                   enclosing_before=prev,enclosing_after=nxt))
            native=[line for line in lines if '[MIFA' not in line and '总计发送数据量:' not in line]
            hitlist=[]
            for hitch in hitches:
                if hitch['seat']!=seat or float(hitch['ms'])<1000:continue
                a,b=float(hitch['from_qpc']),float(hitch['to_qpc'])
                next_send=next((c for c in counts if c['enclosing_before'][2] and c['enclosing_before'][2]>=b),None)
                inside=[c for c in counts if c['enclosing_before'][2] and c['enclosing_after'][2]
                        and a<=c['enclosing_before'][2] and c['enclosing_after'][2]<=b]
                assert next_send
                nearest_before=max((c for c in counts if c['enclosing_after'][2] and c['enclosing_after'][2]<=a),
                                   key=lambda c:c['value'])
                overlapping=[c for c in counts if c['enclosing_before'][2] and c['enclosing_after'][2]
                       and c['enclosing_before'][2]<b and c['enclosing_after'][2]>a]
                hitlist.append(dict(tick=int(hitch['tick']),ms=hitch['ms'],a=a,b=b,total_counters_wholly_inside=len(inside),
                                    total_counters_intersecting=len(overlapping),preceding_counter=nearest_before,
                                    next_counter=next_send,next_ms_after_frame_from=(next_send['enclosing_before'][2]-b)*1000,
                                    next_ms_after_frame_to=(next_send['enclosing_after'][2]-b)*1000))
            out.append(dict(run=run,seat=seat,file=fname.name,sha256=hashlib.sha256(original).hexdigest(),total_rows=len(lines),
                            sum_counters=len(counts),independent_messages=native,matched=hitlist))
    (HERE/'引擎原生触发日志摘录.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for r in out:
        for h in r['matched']:
            print(r['run'][:4],r['seat'],h['tick'],h['total_counters_intersecting'],h['next_counter']['delta'],
                  round(h['next_ms_after_frame_from'],2),round(h['next_ms_after_frame_to'],2))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('local_y3_trigger_dir',type=Path)
    main(p.parse_args().local_y3_trigger_dir)

