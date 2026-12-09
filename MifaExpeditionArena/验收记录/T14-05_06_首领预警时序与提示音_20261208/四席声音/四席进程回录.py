"""Record four separately-identified Y3 renderers in one specified room. No microphone or desktop mix."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
sys.path.insert(0,str(PROJECT/'playtest_assets'))
from multiplayer_present import holders, process_name

recorder=HERE/'保持回调的进程回录.py'
events=re.compile(rb'event=(?:FEEDBACK_(?:AUDIO|STOP|CLEAR)|ART_[A-Z_]+|.*?(?:RESET|CAMP_READY))\b')


def capture(run, output, requested_seats):
    output.mkdir(parents=True,exist_ok=True)
    raw=Path(tempfile.mkdtemp(prefix='MifaSound-'+run.name+'-'))
    stop=raw/'capture.stop'
    if stop.exists():
        raise FileExistsError(raw)
    owners, jobs, offsets={}, {}, {}
    def start_recorder(seat):
        info=owners[seat]
        info['attempts']=info.get('attempts',0)+1
        attempt=info['attempts']
        p=raw/f'P{seat}.wav'
        out=(raw/f'P{seat}_attempt{attempt}.log').open('x')
        proc=subprocess.Popen([sys.executable,'-B',str(recorder),str(info['pid']),str(p),
            '--seconds','410','--stop',str(stop)],stdout=out,stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW)
        jobs[seat]=(proc,out)
        print(f'P{seat} -> {info["pid"]}, attempt {attempt}, {p}',flush=True)
    deadline=time.perf_counter()+400
    tail=None
    journal_path=output/'录音事件.jsonl'
    if journal_path.exists() and journal_path.stat().st_size: raise FileExistsError(journal_path)
    with journal_path.open('a',encoding='utf-8',buffering=1) as journal:
        try:
            while time.perf_counter()<deadline:
                for log in sorted(run.glob('lua_player??_*.log')):
                    seat=int(log.name[10:12])
                    if seat not in requested_seats: continue
                    if seat not in owners:
                        possible=[p for p in holders(log) if (p['image'] or '').lower()=='game_x64h.exe']
                        if len(possible)!=1: continue
                        info=possible[0]
                        assert info['pid'] not in {p['pid'] for p in owners.values()}
                        owners[seat]=dict(**info,log=log.name,bind_qpc=time.perf_counter())
                        start_recorder(seat)
                    proc,handle=jobs[seat]
                    if proc.poll() not in (None,0) and owners[seat]['attempts']<3 and not (raw/f'P{seat}.wav').exists():
                        handle.close()
                        start_recorder(seat)
                    with log.open('rb') as source:
                        source.seek(offsets.get(seat,0))
                        data=source.read()
                    last=data.rfind(b'\n')+1
                    offsets[seat]=offsets.get(seat,0)+last
                    now=time.perf_counter()
                    for line in data[:last].splitlines():
                        if events.search(line):
                            journal.write(json.dumps(dict(seat=seat,read_qpc=now,line=line.decode('utf-8','replace')),
                                                     ensure_ascii=False)+'\n')
                        if b'art_no_previous_audio' in line and tail is None:
                            tail=now+4
                        if b'event=ART_TEST_ERROR' in line and b'camp_ready' in line and tail is None:
                            tail=now+1
                if tail is not None and time.perf_counter()>=tail: break
                if len(owners)==len(requested_seats) and all(process_name(p['pid'])!=p['image'] for p in owners.values()):
                    if tail is None: tail=time.perf_counter()+1.5
                if (output/'停止录音').exists(): break
                time.sleep(.04)
        finally:
            stop.touch()
            for proc,handle in jobs.values():
                proc.wait(timeout=16)
                handle.close()
            for seat,p in owners.items():
                p['recorder_exit']=jobs[seat][0].returncode
            (output/'进程绑定.json').write_text(json.dumps(dict(run=run.name,raw=str(raw),seats=owners),
                                                   ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log_folder',type=Path)
    parser.add_argument('--seats',nargs='+',type=int,choices=(1,2,3,4),
                        help='Bind specified seats concurrently. Each has a separate Restart Manager session.')
    parser.add_argument('--next-after',help='Wait for the next new room in the same approved isolated map.')
    args=parser.parse_args()
    if args.next_after:
        if args.log_folder.name!='.log' or not re.fullmatch('[0-9a-f]{32}',args.next_after):
            parser.error('specify the isolated map log root and previous room id')
        previous=(args.log_folder/args.next_after).stat().st_ctime_ns
        limit=time.perf_counter()+600
        while time.perf_counter()<limit:
            runs=sorted((p for p in args.log_folder.iterdir() if p.is_dir() and re.fullmatch('[0-9a-f]{32}',p.name)
                         and p.stat().st_ctime_ns>previous),key=lambda p:p.stat().st_ctime_ns)
            if runs:
                args.log_folder=runs[0]
                print('New room',args.log_folder,flush=True)
                break
            time.sleep(.3)
    if not re.fullmatch('[0-9a-f]{32}',args.log_folder.name): parser.error('specify the exact room log directory')
    dst=HERE/args.log_folder.name
    if not args.seats:
        capture(args.log_folder,dst,{1,2,3,4})
    else:
        seats=sorted(set(args.seats))
        with ThreadPoolExecutor(max_workers=len(seats)) as pool:
            jobs=[pool.submit(capture,args.log_folder,dst/f'P{s}绑定',{s}) for s in seats]
            for j in jobs: j.result()
        merged={}
        journal=[]
        for s in seats:
            folder=dst/f'P{s}绑定'
            proc=json.loads((folder/'进程绑定.json').read_text(encoding='utf-8'))
            for seat,item in proc['seats'].items():merged[seat]=dict(**item,raw=proc['raw'])
            journal.extend((folder/'录音事件.jsonl').read_text(encoding='utf-8').splitlines())
        (dst/'进程绑定.json').write_text(json.dumps(dict(run=args.log_folder.name,seats=merged),ensure_ascii=False,indent=2),encoding='utf-8')
        (dst/'录音事件.jsonl').write_text('\n'.join(journal)+'\n',encoding='utf-8')
