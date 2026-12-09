"""Capture only the new room in a specified phase-two test map; preserve boss key and group as well as audio QPC."""
import argparse
from pathlib import Path
import re
import sys
import time

HERE=Path(__file__).resolve().parent
PREVIOUS=HERE.parents[1]/'T14-05_开救与首轮齐射四席实测_20261208/四席声音'
sys.path.insert(0,str(PREVIOUS))
import 四席音轨取证 as prior
import 四席进程回录 as capture


def record(logroot,room=None):
    if logroot.name!='.log' or 'MifaExpeditionArena' not in logroot.parts:
        raise ValueError('Expected a designated Y3 project log root')
    if room and not re.fullmatch('[0-9a-f]{32}',room):
        raise ValueError('Expected an exact room ID')
    if not room:
        earliest=time.time()-15
        until=time.monotonic()+600
        while time.monotonic()<until:
            tickets=[f for f in logroot.glob('*/editor-access-*-p*.txt') if f.stat().st_mtime>=earliest
                     and re.fullmatch('[0-9a-f]{32}',f.parent.name)]
            if tickets:
                room=max(tickets,key=lambda f:f.stat().st_mtime).parent.name
                break
            time.sleep(.15)
        if not room:
            raise TimeoutError('No new room ticket')
    print('Monitoring exact native room',room,flush=True)
    # Reuse the established process binding and QPC implementation with an expanded set of logged game events.
    prior.HERE=HERE
    capture.events=re.compile(capture.events.pattern+rb'|event=BOSS_(?:WARN|ATTACK_CUE|FIRE|SHOT_END)\b')
    prior.record(logroot/room,[1,2,3,4])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('logroot',type=Path)
    p.add_argument('--room')
    a=p.parse_args()
    record(a.logroot,a.room)
