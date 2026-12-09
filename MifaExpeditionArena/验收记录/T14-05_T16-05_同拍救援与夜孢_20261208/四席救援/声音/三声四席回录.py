"""Capture only the designated four-player room with native boss, rescue and pause markers."""
from pathlib import Path
import argparse
import re
import sys

HERE=Path(__file__).resolve().parent
PAIR=HERE.parents[2]/'T14-05_三阶段同拍与并行验收_20261208/声音'
sys.path.insert(0,str(PAIR))
from 同拍四席回录 import receiver


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('logroot',type=Path);p.add_argument('--room')
    a=p.parse_args();receiver.HERE=HERE
    receiver.capture.events=re.compile(receiver.capture.events.pattern+
        rb'|event=(?:ART_[A-Z0-9_]+|RESCUE_[A-Z_]+|FEEDBACK_(?:RESCUE_MIX|TRACK_REQUEST|BOSS_MUTE)|(?:BATTLE|PLAY|CHOICE|SELECT|GAME)_(?:PAUSE|RESUME))\b')
    receiver.record(a.logroot,a.room)
