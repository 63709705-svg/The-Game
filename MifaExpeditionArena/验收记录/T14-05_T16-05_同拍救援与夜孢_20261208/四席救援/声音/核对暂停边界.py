"""Measure the already submitted barrage at the pause boundary on each device stream."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from 核对三声同拍 import journal, match, pair
from 核对四席混音 import loop_phase_scores


RATE = match.RATE


def find_head(track, source, trigger, offset, size):
    # Align a fixed excerpt of a finite source, independently of the circular phase scan.
    offset, size = round(offset*RATE), round(size*RATE)
    x = source[offset:offset+size].astype(float)
    x -= x.mean()
    first = round((trigger+.04)*RATE)
    last = round((trigger+.38)*RATE)
    y = track[first+offset:last+offset+size].astype(float)
    total = np.r_[0.,np.cumsum(y)]
    energy = np.r_[0.,np.cumsum(y*y)]
    power = energy[size:]-energy[:-size]-(total[size:]-total[:-size])**2/size
    score = np.correlate(y,x)/np.sqrt(np.maximum(power*x.dot(x),1.e-20))
    i = int(np.argmax(score))
    return first+i, round(float(score[i]),4)


def aligned(track, source, onset, pause):
    # Fixed time and phase. Report the last pair of adjacent 40 ms windows, 10 ms apart.
    rows = []
    for elapsed in np.arange(-100,1201,10):
        start = round((pause+elapsed/1000)*RATE)
        lo, size = start-onset, round(.04*RATE)
        if lo < 0 or lo+size > len(source):
            continue
        x = source[lo:lo+size].astype(float)
        y = track[start:start+size].astype(float)
        x -= x.mean()
        y -= y.mean()
        power = x.dot(x)
        dot = y.dot(x)
        r = dot/np.sqrt(max(1.e-25,power*y.dot(y)))
        gain = dot/max(power,1.e-15)
        rows.append(dict(start_ms=int(elapsed),r=round(float(r),4),gain=round(float(gain),5)))
    pairs = [(a,b) for a,b in zip(rows,rows[1:]) if
             min(a['r'],b['r'])>=.46 and min(a['gain'],b['gain'])>=.005]
    return dict(last_two_window_end_ms=pairs[-1][-1]['start_ms']+40 if pairs else None,windows=rows)


def inspect(folder):
    refs = match.templates()
    track_rows = journal(folder)
    report = {}
    for seat, rows in track_rows.items():
        meta = json.loads((folder/f'P{seat}.json').read_text(encoding='utf8'))
        stamp = lambda e: pair.stamp(e)/1.e9-meta['first_qpc']
        track = match.pcm(folder/f'P{seat}.flac')
        pause = next(stamp(e) for e in rows if e.get('source_event')=='ART_AUDIO_STATE' and e.get('phase')=='pause_start')
        plays = [e for e in rows if e.get('source_event')=='FEEDBACK_AUDIO' and e.get('viewer')==seat]
        signals = {}
        for kind in ('barrage','rescue_done','choice_open'):
            play = min((e for e in plays if e['kind']==kind),key=lambda e:abs(pause-stamp(e)))
            trigger = stamp(play)
            source = match.pcm(refs[int(play['sound'])][1])
            offset,size = (.53,.18) if kind=='choice_open' else (.028,.070)
            onset, r = find_head(track,source,trigger,offset,size)
            stopped = [e for e in rows if e.get('source_event')=='FEEDBACK_STOP' and e.get('kind')==kind and e.get('token')==play['token']]
            signals[kind] = dict(token=play['token'],submit_ms=round(1000*(trigger-pause),2),
                stop_ms=round(1000*(stamp(stopped[0])-pause),2) if stopped else None,
                source_ms=round(1000*len(source)/RATE,2),align_source_ms=1000*offset,align_r=r,
                onset_ms=round(1000*(onset/RATE-pause),2),**aligned(track,source,onset,pause))
        later = [e['kind'] for e in plays if e['bus'] in ('boss','rescue','loop') and pause<=stamp(e)<pause+3.99]
        report[seat] = dict(signals=signals,new_gameplay_submissions=later)
        # An actual choice-open cue has two consecutive tones in common with the tracking reference.
        # Compare the same two recorded windows to the original UI and to the tracking signal.
        source=match.pcm(refs[134299899][1])
        tracking=match.pcm(refs[134299891][1])
        ui_start=round((pause+signals['choice_open']['onset_ms']/1000)*RATE)
        cross=[]
        for elapsed in (.7,.8):
            begin=round((pause+elapsed)*RATE)
            size=round(.18*RATE)
            offset=begin-ui_start
            x=source[offset:offset+size].copy().astype(float)
            y=track[begin:begin+size].copy().astype(float)
            x-=x.mean(); y-=y.mean()
            coef=y.dot(x)/max(x.dot(x),1.e-15)
            conf=lambda z:loop_phase_scores(z,tracking,0,.18)[0]['r']
            cross.append(dict(pause_offset_ms=round(1000*elapsed),
                choice_r=round(float(y.dot(x)/np.sqrt(max(1.e-20,y.dot(y)*x.dot(x)))),4),
                original_ui_vs_tracking=conf(x),original_mix_vs_tracking=conf(y),
                after_subtracting_ui_vs_tracking=conf(y-coef*x)))
        report[seat]['tracking_choice_crosscheck']=cross
        print(seat,[(k,v['submit_ms'],v['onset_ms'],v['align_r'],v['last_two_window_end_ms']) for k,v in signals.items()],later,cross)
    (folder/'暂停前齐射与选卡起音.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    inspect(parser.parse_args().folder)
