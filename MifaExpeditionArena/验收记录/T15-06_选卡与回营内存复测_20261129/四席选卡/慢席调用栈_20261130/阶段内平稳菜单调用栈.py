"""Take one explicitly labelled ordinary control in a run whose natural menus have different ticks."""
import json
from pathlib import Path
import re
import sys
import time

def main(room):
    room=room.resolve(strict=True)
    project=next(p for p in room.parents if (p/'header.project').is_file())
    if room.parent!=project/'maps/EntryMap/script/.log' or not re.fullmatch('[0-9a-f]{32}',room.name):
        raise ValueError('Expected a live supervised run')
    sys.path.insert(0,str(project/'playtest_assets'))
    from choice_stack_observer import previous_cpu
    from choice_stack_snapshot import capture,acquire,close,modules
    from choice_wait_observer import PulseState,nominations,parse_stamp
    perf=room/'performance'; armed=json.loads((perf/'choice-stacks/armed.json').read_text())
    assert armed['run']==room.name and set(armed['bound'])==set('1234')
    manifest=json.loads((perf/'seat_processes.json').read_text())
    assert manifest['run']==room.name and manifest['players']==4 and set(manifest['seats'])==set('1234')
    seat='2';meta=manifest['seats'][seat];pid=meta['pid'];dest=perf/'choice-stacks/phase_control.json'
    assert not dest.exists() and meta['image'].lower()=='game_x64h.exe' and re.fullmatch('lua_player02_[^/\\\\]+\\.log',meta['log'])
    handle=acquire(pid,meta['process_start_filetime'],'Game_x64h.exe')
    try:
        ims=modules(pid)
        present=nominations(perf/'choice-cpu/thread-identities.csv',manifest['seats'])[seat]
        st=PulseState();left=b''
        with (room/meta['log']).open('rb',buffering=0) as f:
            f.seek(0,2)
            while not (perf/'stop_present').exists() and not (perf/'seat_exits.json').exists():
                part=f.read(65536)
                if part:
                    lines=(left+part).split(b'\n');left=lines.pop()
                    for line in lines:
                        m=parse_stamp(line,room.name.encode(),b'2')
                        if m:st.add(m)
                now=time.perf_counter()
                if st.opened and st.tick>=4850 and st.tick!=5334 and .36<now-st.opened<.52 and 0<=now-st.latest<.07:
                    q,prior=previous_cpu(perf/'choice-cpu/threads.bin',pid,now-.25)
                    sample=capture(handle,pid,{present[0]:'presenter'},ims,prior)
                    data=dict(run=room.name,seat=seat,tick=st.tick,trigger='ordinary_phase_control',requested=now,
                              menu_open=st.opened,last_pulse=st.latest,presenter_tid=present[0],presenter_created=present[1],
                              cpu_reference=q,sample=sample)
                    dest.write_text(json.dumps(data,indent=2),encoding='utf8')
                    print('normal control',st.tick,len(sample['threads']),round(sample['capture_ms'],2));return
                time.sleep(.015)
    finally:close(handle)

if __name__=='__main__':main(Path(sys.argv[1]))
