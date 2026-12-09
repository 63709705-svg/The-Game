"""Cross-check the independently closed game flow, target selection, profiler and true client exits."""
import json
from pathlib import Path
from party_soak_performance import FIELD

def check(room):
    room=Path(room)
    def read(path):return json.loads((room/path).read_text('utf8'))
    opts=read('supervised_gameplay_launch.json')['gameplay_options']
    level,=[v.split('@')[-1] for v in opts if v.startswith('lua_mifa_target_tracy@')]
    assert 'lua_mifa_target_tracy_seat@3' in opts
    batch='r1.level'+level
    owners=read('performance/seat_processes.json');ex=read('performance/seat_exits.json')
    assert owners['run']==ex['run']==room.name and set(owners['seats'])==set('1234')
    out={}
    for seat,p in owners['seats'].items():
        x=ex['seats'][seat]
        assert x['pid']==p['pid'] and x['process_start_filetime']==p['process_start_filetime'] and x['code_before_job_cleanup']==x['code_after_job_cleanup']==0
        marks=[];anchors=[];ends=[];saves=[];sent=[];applied=[];token=None;offer=touch=None
        for ln in (room/p['log']).open('rb'):
            if b'[MIFA]' not in ln:continue
            r={k.decode():v.decode('utf8','replace') for k,v in FIELD.findall(ln)}
            assert r['run']==room.name and r['client']==seat
            ev=r['event']
            if ev=='TARGET_TRACY_PROFILE':marks.append(r)
            elif ev=='TARGET_TRACY_ANCHOR':anchors.append(r)
            elif ev=='TARGET_TRACY_END':ends.append(r)
            elif ev=='TARGET_TRACY_SAVED_END':saves.append(r)
            elif ev=='NATURAL_CARD_TRACE':
                if r['action']=='rebuild_begin':token=r['token'].split('/')[1]
                elif r['action']=='cards_visible' and token==batch:offer=r
                elif r['action']=='touch_begin' and token==batch:touch=r
            elif ev=='CHOICE_INPUT_SENT' and r['source']==seat and r['batch']==batch:sent.append(r)
            elif ev=='CHOICE_INPUT_SYNC' and r['source']==seat and r['batch']==batch and r['accepted']=='1':applied.append(r)
        assert offer and touch and len(sent)==len(applied)==len(ends)==len(saves)==1
        assert ends[0]['failures']==saves[0]['failures']=='0'
        assert sent[0]['origin']==applied[0]['origin']=='ui' and sent[0]['option']==applied[0]['option'] and sent[0]['option'] in [o.split(':')[0] for o in offer['options'].split(',')]
        if seat=='3':
            stages={m['stage']:m for m in marks}
            for k in ('enable_return','disable_return'):assert stages[k]['pcall_ok']=='1' and stages[k]['value']!='false'
            assert int(stages['survey_return']['counter_ns'])<=int(stages['disable_request']['counter_ns'])
            assert int(stages['enable_return']['counter_ns'])<int(stages['trigger']['counter_ns'])
            assert sum(a['lane']=='local' for a in anchors)>=1
        else:assert not marks and not anchors
        out[seat]=dict(pid=p['pid'],exit=0,offer=offer,touch=touch,pick=sent[0]['option'],anchors=len(anchors),marks=marks)
    (room/'target_tracy_checks.json').write_text(json.dumps(dict(run=room.name,target=level,seats=out),indent=2),encoding='utf8')
