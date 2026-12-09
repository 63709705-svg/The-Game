"""Validate real earned selections, control ownership, four clean exits and the diagnostic clock."""
import json
from pathlib import Path
from party_soak_performance import FIELD

def check(room):
    room=Path(room)
    def read(p):return json.loads((room/p).read_text('utf8'))
    opts=read('supervised_gameplay_launch.json')['gameplay_options']
    assert 'lua_mifa_early_tracy@yes' in opts and 'lua_mifa_party_soak@yes' not in opts
    own=read('performance/seat_processes.json');ex=read('performance/seat_exits.json')
    assert own['run']==ex['run']==room.name and set(own['seats'])==set('1234')
    seats={}
    for s,p in own['seats'].items():
        x=ex['seats'][s]
        assert x['pid']==p['pid'] and x['process_start_filetime']==p['process_start_filetime'] and x['code_after_job_cleanup']==0
        marks=[];anchors=[];shown={};sent={};accepted={};touch={};closed=set();cases=[];ends=[];batch=None
        for line in (room/p['log']).open('rb'):
            if b'[MIFA]' not in line:continue
            r={k.decode():v.decode('utf8','replace') for k,v in FIELD.findall(line)}
            assert r['run']==room.name and r['client']==s
            event=r['event']
            if event=='EARLY_TRACY_PROFILE':marks.append(r)
            elif event=='EARLY_TRACY_ANCHOR':anchors.append(r)
            elif event=='EARLY_TRACY_CASE':cases.append((r['name'],r['pass']))
            elif event=='EARLY_TRACY_END':ends.append(r)
            elif event=='NATURAL_CARD_TRACE':
                if r['action']=='rebuild_begin':
                    _,batch,_=r['token'].split('/')
                elif r['action']=='cards_visible':
                    assert batch
                    shown[batch]=r
                elif r['action']=='touch_begin':
                    assert batch in shown
                    touch[batch]=r
                elif r['action']=='CHOICE_CLOSE':closed.add(r['batch'])
            elif event=='CHOICE_INPUT_SENT' and r['source']==s:sent[r['batch']]=r
            elif event=='CHOICE_INPUT_SYNC' and r['source']==s and r['accepted']=='1':accepted[r['batch']]=r
        assert cases==[('prepare','1'),('start','1'),('captured_ordinary_menus','1')] and len(ends)==1
        assert ends[0]['failures']=='0' and ends[0]['owners']=='4'
        assert len(shown)>=2 and set(shown)==set(touch)==set(sent)==set(accepted) and set(accepted)<=closed
        for batch,r in accepted.items():
            assert r['origin']==sent[batch]['origin']=='ui'
            assert r['option']==sent[batch]['option'] and r['option'] in [o.split(':')[0] for o in shown[batch]['options'].split(',')]
        if s=='1':
            assert [r['stage'] for r in marks]==['enable_request','enable_return','connected','disable_request','disable_return']
            assert marks[1]['pcall_ok']==marks[-1]['pcall_ok']=='1' and marks[1]['value']!='false' and marks[-1]['value']!='false'
            assert int(marks[2]['counter_ns'])<min(int(r['counter_ns']) for r in shown.values())
            assert (int(marks[-2]['counter_ns'])-int(marks[2]['counter_ns']))/1e9>=145
            assert [int(r['seq']) for r in anchors]==list(range(1,len(anchors)+1)) and len(anchors)>90
            assert anchors[0]['kind']=='start' and anchors[-1]['kind']=='end' and any(r['kind']=='CHOICE_OPEN' for r in anchors)
            assert all(int(r['before_ns'])<=int(r['counter_ns'])<=int(r['after_ns']) for r in anchors)
        else:assert not marks and not anchors
        seats[s]=dict(pid=p['pid'],exit=0,menus=[dict(batch=b,picked=r['option']) for b,r in accepted.items()],
                      clock_anchors=len(anchors),profile=marks)
    (room/'early_tracy_checks.json').write_text(json.dumps(dict(run=room.name,scope='early earned menus',seats=seats),indent=2),encoding='utf8')
