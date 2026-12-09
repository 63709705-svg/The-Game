"""Capture this room only. Reuse preceding four-PID WASAPI and native event harvesting."""
import argparse
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
STAGE2=HERE.parents[1]/'T14-05_二阶段追踪四席实测_20261208/四席声音'
sys.path.insert(0,str(STAGE2))
import 四席追踪回录 as receiver


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('logroot',type=Path);p.add_argument('--room')
    args=p.parse_args()
    receiver.HERE=HERE
    receiver.capture.events=re.compile(receiver.capture.events.pattern+rb'|event=ART_[A-Z0-9_]+\b')
    receiver.record(args.logroot,args.room)
