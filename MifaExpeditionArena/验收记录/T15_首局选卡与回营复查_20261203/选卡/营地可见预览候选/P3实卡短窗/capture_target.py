"""Capture the single authorized local game's P3 through its verified newly created Tracy endpoint."""
import argparse
import ctypes as ct
from ctypes import wintypes as wt
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from capture_p1_public_tracy import (GAME,TRACY,HASHES,FIELD,check_room,choose,close,creation_filetime,
                                     dump,image_name,listen,open_proc,wait)
PROJECT=HERE.parents[4]

def source_manifest():
    baseline=json.loads((HERE.parents[2]/'G版开房前指纹.json').read_text('utf8'))
    expected={r['path']:r['sha256'] for r in baseline['source_files']}
    expected['maps/EntryMap/script/mifa_choice_view.lua']='6dd2871046a21c41d7866a249ecc23783c6ec01917ecc16e19a32d31b422d858'
    selected={}
    names=json.loads((HERE/'源清单.json').read_text('utf8'))
    for path in ('Playtest.ps1','playtest_assets/run_check.py','playtest_assets/verify_target_tracy.py',
                 'maps/EntryMap/script/mifa_natural_party_check.lua','maps/EntryMap/script/mifa_target_tracy_check.lua'):
        selected[path]=names[Path(path).name]
    for stem in ('mifa_choice_view','mifa_progression','mifa_growth_view','mifa_expedition_check','mifa_arena'):
        path=f'maps/EntryMap/script/{stem}.lua'
        selected[path]=expected[path]
    actual={path:hashlib.sha256((PROJECT/path).read_bytes()).hexdigest() for path in selected}
    assert actual==selected,'diagnostic or measured gameplay source differs from the prepared candidate'
    return actual

def signal(room,stage):
    path=room/'performance'/f'target_tracy_{stage}.txt'
    assert not path.exists(),path
    tmp=path.with_suffix('.pending')
    with tmp.open('xb') as f:
        f.write(f'run={room.name} stage={stage} seat=3\n'.encode('ascii'))
    tmp.replace(path)

def collect(rid):
    assert re.fullmatch(r'[a-f0-9]{32}',rid)
    room=PROJECT/'maps/EntryMap/script/.log'/rid
    out=HERE.parents[2]/rid/'P3真实目标短窗'
    out.mkdir(parents=True,exist_ok=True)
    trace=out/'p3.tracy'
    receipt=out/'采集回执.json'
    assert not trace.exists() and not receipt.exists()
    for name,sha in HASHES.items():
        assert hashlib.sha256((TRACY/name).read_bytes()).hexdigest()==sha
    initial=time.perf_counter()
    while not (room/'performance/seat_processes.json').exists():
        assert time.perf_counter()-initial<105,'missing job PID manifest'
        time.sleep(.1)
    room,seats=check_room(room)
    argv=json.loads((room/'supervised_gameplay_launch.json').read_text('utf8'))
    opts=argv['gameplay_options']
    assert argv['run']==rid and any(v in ('lua_mifa_target_tracy@3','lua_mifa_target_tracy@5','lua_mifa_target_tracy@7') for v in opts)
    assert 'lua_mifa_party_soak@yes' not in opts and not any(s.startswith('lua_mifa_camp_card_') for s in opts)
    assert not (room/'performance/seat_exits.json').exists()
    assert 'lua_mifa_target_tracy_seat@3' in opts and 'lua_mifa_target_tracy@5' in opts
    p=seats['3'];pid=p['pid']
    h=open_proc(0x1000|0x100000,False,pid)
    if not h:raise ct.WinError(ct.get_last_error())
    proc=None;connected=False;completed=False
    record=dict(room=rid,seat=3,pid=pid,source_tools=HASHES,marks=[])
    try:
        assert creation_filetime(h)==p['process_start_filetime']
        name=ct.create_unicode_buffer(32768);length=wt.DWORD(len(name))
        assert image_name(h,0,name,ct.byref(length))
        assert Path(name.value).resolve()==(GAME/'Engine/Binaries/Win64/Game_x64h.exe').resolve()
        record.update(image=name.value,creation_filetime=p['process_start_filetime'],prior_listeners=listen(pid))
        record['sources_before']=source_manifest()
        assert not any((room/'performance'/f'target_tracy_{x}.txt').exists() for x in ('armed','connected','complete','trigger','released'))
        log=room/p['log']
        deadline=time.perf_counter()+335
        signal(room,'armed')
        record['armed_qpc']=time.perf_counter()
        enabled=False;disabled=False;pending=b''
        output=out/'capture_output.txt'
        while not log.exists() and time.perf_counter()<deadline:time.sleep(.1)
        with log.open('rb') as native,output.open('xb') as writer:
            while time.perf_counter()<deadline and wait(h,0)==258:
                lines=(pending+native.read()).split(b'\n');pending=lines.pop()
                for line in lines:
                    if b' event=TARGET_TRACY_PROFILE ' not in line:continue
                    r={k.decode():v.decode('utf8','replace') for k,v in FIELD.findall(line)}
                    assert r['run']==rid and r['client']==r['seat']=='3'
                    record['marks'].append(r)
                    if r['stage']=='enable_return':enabled=(r['pcall_ok']=='1' and r['value']!='false')
                    if r['stage']=='disable_return':disabled=(r['pcall_ok']=='1' and r['value']!='false')
                if enabled and not proc and not disabled and (room/'performance/target_tracy_trigger.txt').is_file():
                    seen=listen(pid);record['listeners_after_enable']=seen
                    endpoint=choose(seen,record['prior_listeners'])
                    if endpoint:
                        port,address=endpoint
                        assert wait(h,0)==258 and creation_filetime(h)==p['process_start_filetime'] and endpoint in listen(pid)
                        record.update(requested_endpoint=[address,port],capture_start_qpc=time.perf_counter())
                        proc=subprocess.Popen([str(TRACY/'capture.exe'),'-a',address,'-p',str(port),'-s','16' if 'lua_mifa_target_tracy@5' in opts else '12','-o',str(trace)],
                            stdout=writer,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
                if proc and not connected:
                    with output.open('rb') as f:sample=f.read(65536)
                    if b'Queue delay:' in sample and b'Timer resolution:' in sample and b'Mbps' in sample and proc.poll() is None:
                        assert wait(h,0)==258 and creation_filetime(h)==p['process_start_filetime']
                        record['protocol_confirmed_qpc']=time.perf_counter()
                        signal(room,'connected');connected=True
                if proc and not completed and proc.poll() is not None:
                    record['capture_exit']=proc.returncode
                    assert connected and proc.returncode==0 and trace.stat().st_size>0
                    record.update(trace_bytes=trace.stat().st_size,capture_finished_qpc=time.perf_counter())
                    signal(room,'complete');completed=True
                if disabled and completed:
                    signal(room,'released')
                    break
                time.sleep(.015)
        if completed and not disabled:
            # An immediate P3 native exit may occur before the next live-loop poll.
            # The other seats wait for the confirmed close. Drain P3's own real log after its process ended.
            cutoff=time.perf_counter()+3
            while time.perf_counter()<cutoff:
                with log.open('rb') as tail:
                    for line in tail:
                        if b' event=TARGET_TRACY_PROFILE ' not in line:continue
                        r={k.decode():v.decode('utf8','replace') for k,v in FIELD.findall(line)}
                        assert r['run']==rid and r['seat']==r['client']=='3'
                        if r not in record['marks']:record['marks'].append(r)
                        if r['stage']=='disable_return' and r['pcall_ok']=='1' and r['value']!='false':disabled=True
                if disabled:
                    signal(room,'released')
                    break
                time.sleep(.05)
        assert completed and disabled,'target diagnostic did not close normally'
        record['after_listeners']=listen(pid) if wait(h,0)==258 else []
        record['sources_after']=source_manifest()
        assert record['sources_before']==record['sources_after']
        record['success']=True
    finally:
        if proc and proc.poll() is None:proc.kill();proc.wait()
        close(h);dump(receipt,record)
    print('official early capture complete',record['trace_bytes'],record['requested_endpoint'],flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('room')
    collect(p.parse_args().room)
