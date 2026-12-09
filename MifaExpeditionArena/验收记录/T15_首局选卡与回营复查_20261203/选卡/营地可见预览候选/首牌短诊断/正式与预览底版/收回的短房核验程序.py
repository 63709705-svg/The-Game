"""Verify the explicitly shortened screenshot/profiler suite after all four native renderers exit."""
import hashlib
import json
from pathlib import Path
import struct
import zlib
from party_soak_performance import FIELD


def png(path):
    data=path.read_bytes()
    assert data[:8]==bytes.fromhex('89504e470d0a1a0a')
    i=8;dims=None;end=False
    while i<len(data):
        n,=struct.unpack_from('>I',data,i);tag=data[i+4:i+8]
        assert i+n+12<=len(data) and zlib.crc32(data[i+4:i+8+n])==struct.unpack_from('>I',data,i+n+8)[0]
        if tag==b'IHDR':dims=struct.unpack_from('>II',data,i+8)
        i+=n+12
        if tag==b'IEND':
            end=True;break
    assert dims and end and i==len(data)
    return dict(file=path.name,width=dims[0],height=dims[1],bytes=len(data),sha256=hashlib.sha256(data).hexdigest())


def check(room,exe):
    room=Path(room)
    cap=next((p/'LocalData/MifaArenaCaptures' for p in exe.resolve().parents if (p/'LocalData/MifaArenaCaptures').is_dir()),None)
    assert cap
    argv=json.loads((room/'supervised_gameplay_launch.json').read_text('utf8'))
    assert argv['run']==room.name and 'lua_mifa_camp_profile_short@yes' in argv['gameplay_options']
    owners=json.loads((room/'performance/seat_processes.json').read_text('utf8'))
    ex=json.loads((room/'performance/seat_exits.json').read_text('utf8'))
    assert ex['run']==owners['run']==room.name
    result={}
    for s,p in owners['seats'].items():
        assert (ex['seats'][s]['pid'],ex['seats'][s]['process_start_filetime'])==(p['pid'],p['process_start_filetime'])
        assert ex['seats'][s]['code_after_job_cleanup']==0
        marks=[];cases=[];ends=[];shown=[];offers=[];sent=[];accepted=[];closes=[];samples=[];native=[]
        for raw in (room/p['log']).open('rb'):
            if b'[MIFA]' not in raw:continue
            r={k.decode():v.decode('utf8','replace') for k,v in FIELD.findall(raw)}
            assert r['run']==room.name and r['client']==s
            event=r['event']
            if event=='CAMP_TRACY':marks.append(r)
            elif event=='CAMP_PROFILE_SHORT_CASE':cases.append((r['name'],r['pass']))
            elif event=='CAMP_PROFILE_SHORT_END':ends.append(r)
            elif event=='CAMP_CARD_PREVIEW' and r['stage']=='ready':shown.append(r)
            elif event=='CAMP_CARD_PREVIEW' and r['stage']=='sample':samples.append(r)
            elif event=='NATURAL_CARD_TRACE' and r['action']=='cards_visible':offers.append(r)
            elif event=='NATURAL_CARD_TRACE' and r['action']=='touch_begin':native.append(r)
            elif event=='CHOICE_INPUT_SENT' and r['source']==s:sent.append(r)
            elif event=='CHOICE_INPUT_SYNC' and r['source']==s and r['accepted']=='1':accepted.append(r)
            elif event=='NATURAL_CARD_TRACE' and r['action']=='CHOICE_CLOSE':closes.append(r)
        assert cases==[('prepare','1'),('start','1'),('first_reward_and_profile_closed','1')]
        assert len(ends)==1 and ends[0]['failures']=='0' and ends[0]['owners']=='4'
        assert len(shown)==len(samples)==3 and [r['slot'] for r in shown]==['1','2','3']
        assert len(offers)==len(native)==len(sent)==len(accepted)==len(closes)==1
        assert [r['option'] for r in shown]==[o.split(':')[0] for o in offers[0]['options'].split(',')]
        assert sent[0]['origin']==accepted[0]['origin']=='ui' and sent[0]['option']==accepted[0]['option']
        assert sent[0]['batch']==accepted[0]['batch']==closes[0]['batch']=='r1.level2'
        assert int(samples[-1]['counter_ns'])<int(offers[0]['counter_ns'])<=int(native[0]['counter_ns'])<=int(closes[0]['counter_ns'])
        files=[png(cap/f'campcard_{room.name}_p{s}_slot{i}.png') for i in range(1,4)]
        assert all((m['width'],m['height'])==(int(r['width']),int(r['height'])) for m,r in zip(files,shown))
        elapsed=None
        if s=='1':
            assert [r['stage'] for r in marks]==['request','enable_return','stop','disable_return']
            assert marks[1]['pcall_ok']==marks[3]['pcall_ok']=='1'
            elapsed=(int(marks[2]['counter_ns'])-int(marks[1]['counter_ns']))/1e9
            assert elapsed>=8
        else:assert not marks
        result[s]=dict(pid=p['pid'],native_exit=0,selected=sent[0]['option'],exposure=shown[0]['arm'],
                       screenshot_files=files,profile_marks=marks,enabled_window_s=elapsed)
    receipt=dict(run=room.name,scope='first earned menu and public profiler only',passed=True,seats=result)
    (room/'profile_first_choice_checks.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf8')
    return receipt
