"""Run the installed official reader only against a verified P1 renderer of the designated preview screenshot room."""
import argparse
import csv
import ctypes as ct
from ctypes import wintypes as wt
import hashlib
import json
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[3]
sys.path.insert(0,str(PROJECT/'playtest_assets'))
from party_soak_vm import check_room,close,creation_filetime,image_name,open_proc,wait
from party_soak_performance import FIELD

GAME=Path('D:/Program Files/y3/games/2.0/game')
TRACY=GAME/'LocalData/Patch/ExternalResource/tracy'
HASHES={'capture.exe':'3c16f023d05c03e67074d9b5380ee9dc4628bf234f507bdc9eec695e292e85ef',
        'csvexport.exe':'5031b2233762464173730c876efe5a1a7d09e0c0c69f35e0f7fcc2fc45280f64'}


def listen(pid):
    get=ct.WinDLL('iphlpapi').GetExtendedTcpTable
    result=set()
    for af,fmt in [(2,'<6I'),(23,'<16sII16sIIII')]:
        size=wt.DWORD()
        get(None,ct.byref(size),0,af,3,0)
        for _ in range(4):
            buf=ct.create_string_buffer(size.value)
            status=get(buf,ct.byref(size),0,af,3,0)
            if status==0:break
            if status!=122:raise OSError(status,'GetExtendedTcpTable')
        else:raise RuntimeError('listener table changing')
        count,=struct.unpack_from('<I',buf)
        width=struct.calcsize(fmt)
        for row in struct.iter_unpack(fmt,buf.raw[4:4+count*width]):
            owner=row[-1]
            if owner!=pid:continue
            if af==2:
                state,addr,port=row[:3]
                ip=socket.inet_ntop(socket.AF_INET,struct.pack('<I',addr))
                dst='127.0.0.1'
            else:
                addr,_,port=row[:3]
                state=row[-2]
                ip=socket.inet_ntop(socket.AF_INET6,addr)
                dst='::1'
            if state==2 and ip in ('0.0.0.0','127.0.0.1','::','::1'):
                result.add((socket.ntohs(port&65535),dst))
    return sorted(result)


def choose(endpoints,baseline):
    prior={p for p,_ in baseline}
    pool=[x for x in endpoints if x[0] not in prior]
    candidates={p for p,_ in pool}
    if len(candidates)!=1:return None
    port=candidates.pop()
    return next((x for x in pool if x==(port,'127.0.0.1')),next(x for x in pool if x[0]==port))


def dump(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')


def collect(room,out):
    deadline=time.perf_counter()+130
    out.mkdir(parents=True,exist_ok=True)
    receipt_path=out/'采集回执.json'
    assert not receipt_path.exists() and not (out/'p1.tracy').exists()
    for name,sha in HASHES.items():
        assert hashlib.sha256((TRACY/name).read_bytes()).hexdigest()==sha
    while time.perf_counter()<deadline and not (room/'performance/seat_processes.json').is_file():
        time.sleep(.1)
    room,seats=check_room(room)
    argv=json.loads((room/'supervised_gameplay_launch.json').read_text('utf8'))
    opts=argv['gameplay_options']
    assert argv['run']==room.name and 'lua_mifa_camp_card_tracy@yes' in opts and 'lua_mifa_camp_card_preview_capture@yes' in opts
    assert any(o in opts for o in ('lua_mifa_camp_card_preview@odd','lua_mifa_camp_card_preview@even'))
    assert 'lua_mifa_party_soak@yes' not in opts and not (room/'performance/seat_exits.json').exists()
    p=seats['1'];pid=p['pid']
    h=open_proc(0x1000|0x100000,False,pid)
    if not h:raise ct.WinError(ct.get_last_error())
    proc=None
    trace=out/'p1.tracy'
    record=dict(room=room.name,pid=pid,source_tools=HASHES,marks=[],requested_endpoints=[])
    try:
        assert creation_filetime(h)==p['process_start_filetime']
        name=ct.create_unicode_buffer(32768);length=wt.DWORD(len(name))
        assert image_name(h,0,name,ct.byref(length))
        assert Path(name.value).resolve()==(GAME/'Engine/Binaries/Win64/Game_x64h.exe').resolve()
        record.update(image=name.value,creation_filetime=p['process_start_filetime'],prior_listeners=listen(pid),bound=time.perf_counter())
        log=room/p['log']
        with log.open('rb') as src,(out/'capture_output.txt').open('wb') as writer:
            pending=b'';enabled=None;disable=False
            while time.perf_counter()<deadline and wait(h,0)==258:
                chunk=src.read()
                if chunk:
                    lines=(pending+chunk).split(b'\n');pending=lines.pop()
                    for line in lines:
                        if b' event=CAMP_TRACY ' not in line:continue
                        r={k.decode():v.decode('utf8','replace') for k,v in FIELD.findall(line)}
                        assert r['run']==room.name and r['client']==r['seat']=='1'
                        record['marks'].append(r)
                        if r['stage']=='enable_return':
                            enabled=int(r['counter_ns'])/1e9 if r['pcall_ok']=='1' and r['result']!='false' else None
                        if r['stage']=='disable_return':disable=True
                if enabled and not proc and time.perf_counter()-enabled<5 and not disable:
                    seen=listen(pid);record['listeners_after_enable']=seen
                    choice=choose(seen,record['prior_listeners'])
                    if choice:
                        port,dst=choice
                        assert wait(h,0)==258 and creation_filetime(h)==p['process_start_filetime'] and choice in listen(pid)
                        record['requested_endpoints'].append([dst,port])
                        record['capture_start_qpc']=time.perf_counter()
                        proc=subprocess.Popen([str(TRACY/'capture.exe'),'-a',dst,'-p',str(port),'-s','4','-o',str(trace)],
                            stdout=writer,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
                if disable:break
                time.sleep(.05)
            if proc:
                try:record['capture_exit']=proc.wait(timeout=7)
                except subprocess.TimeoutExpired:
                    proc.kill();record['capture_exit']=proc.wait();record['capture_timeout']=True
                record['capture_finished_qpc']=time.perf_counter()
        record['after_listeners']=listen(pid) if wait(h,0)==258 else []
        if trace.exists():
            record['trace_bytes']=trace.stat().st_size
        if record.get('capture_exit')==0 and record.get('trace_bytes',0)>0:
            with (out/'zones_summary.csv').open('wb') as fp,(out/'zones_export.log').open('wb') as err:
                record['export_exit']=subprocess.run([str(TRACY/'csvexport.exe'),str(trace)],stdout=fp,stderr=err,
                    timeout=30,creationflags=subprocess.CREATE_NO_WINDOW).returncode
            with (out/'zones_summary.csv').open('r',encoding='utf8',errors='replace',newline='') as fp:
                reader=csv.reader(fp)
                record['columns']=next(reader,[])
                count=0; examples=[]
                for row in reader:
                    count+=1
                    if len(examples)<20 and any('.lua' in cell.lower() or 'mifa_' in cell for cell in row):
                        examples.append(row)
                record.update(exported_rows=count,project_lua_examples=examples)
    finally:
        if proc and proc.poll() is None:proc.kill();proc.wait()
        close(h);dump(receipt_path,record)
    print('P1 capture',record.get('capture_exit'),'bytes',record.get('trace_bytes',0),'zones',record.get('exported_rows',0))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room_id')
    a=parser.parse_args()
    assert re.fullmatch('[0-9a-f]{32}',a.room_id)
    collect(PROJECT/'maps/EntryMap/script/.log'/a.room_id,HERE.parents[1]/a.room_id/'P1公开Tracy')
