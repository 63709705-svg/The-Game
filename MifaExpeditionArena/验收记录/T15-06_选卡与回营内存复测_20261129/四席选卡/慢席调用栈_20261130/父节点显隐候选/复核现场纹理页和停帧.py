"""Join the captured texture-buffer metadata to the interval verified by the native DXGI trace."""
from pathlib import Path
import json
import sys

def analyze(room):
    frames=json.loads((room/'本次快照与四席原生提交对时.json').read_text(encoding='utf8'))
    by_key={(str(row['seat']),row['tick']):row['observed'] for row in frames}
    path=room/'performance/choice-stacks/captures.jsonl'
    results=[]
    for line in path.read_text(encoding='utf8').splitlines():
        row=json.loads(line)
        snap=row['sample']
        contexts=by_key[str(row['seat']),row['tick']]
        for th in snap.get('threads',[]):
            counts=th.get('texture_clear_counts')
            reservation=th.get('texture_reservation')
            if not counts or not reservation:
                continue
            stages=[counts.get('first'),counts.get('second')]
            entry={'seat':row['seat'],'tick':row['tick'],'tid':th['tid'],'verified_stack':th.get('stack_status'),
                   'counts':stages,'reservation':reservation,'inside_native_frame':contexts[1:],
                   'query_started_after_second_walk':reservation['begin_qpc']>=snap['second_walk_done_qpc'],
                   'query_started_after_stability_checks':reservation['begin_qpc']>=snap['stable_reads_end_qpc']}
            if all(stages):
                entry['decrease_in_remaining_bytes']=stages[0]['rcx_remaining_bytes']-stages[1]['rcx_remaining_bytes']
            if reservation.get('status')=='verified_at_query_time':
                entry['consistent_page_offsets']=[
                    (reservation['start_page_offset']+(stage['r8_input_bytes']-stage['rcx_remaining_bytes']))%4096
                    ==stage['destination_page_offset'] for stage in stages if stage]
            results.append(entry)
    report={'run':room.name,'matches':results,'interpretation':'记录位于两次快照之后。页边界、预约容量及提交属性可以核验；磁盘缺页、驻留状况与延迟占比需要额外实证。'}
    (room/'纹理缓冲页与DXGI逐次对时.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(f'{len(results)} matching captured texture buffers')
if __name__=='__main__':
    analyze(Path(sys.argv[1]))

