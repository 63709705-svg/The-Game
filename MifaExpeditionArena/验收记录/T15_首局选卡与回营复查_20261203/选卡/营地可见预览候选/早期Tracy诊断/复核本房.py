"""Post-close processing for one explicitly identified early diagnostic with one shared DXGI decode."""
import argparse
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
sys.path.insert(0,str(HERE.parent))
from 复核坐标版四席 import decode,study,read,save
from tracy_calls import sources,early,select,saved_client_clock,clockfit,add_early_frames,zone_frame_report

def process(rid):
    assert re.fullmatch(r'[a-f0-9]{32}',rid)
    room=HERE.parents[4]/'maps/EntryMap/script/.log'/rid
    out=HERE.parents[2]/rid
    target=out/'P1早期公开Tracy'
    native=out/'早期真实选卡原生帧.json'
    receipt=read(target/'采集回执.json')
    assert receipt['success'] and receipt['room']==rid and receipt['capture_exit']==0
    frames=decode(room,out/'DXGI')
    if not native.exists():save(native,study(room,frames,out/'DXGI'))
    perf=read(native)
    trace=target/'p1.tracy'
    assert trace.stat().st_size==receipt['trace_bytes']
    print('decoded and validated native frames',list(perf['unique_frames']),flush=True)
    cat=target/'官方调用源码清单.json'
    if not cat.exists():save(cat,sources(trace))
    catalog=read(cat)
    print('catalog',len(catalog['rows']),sum(catalog['calls'].values()),flush=True)
    marker_rows=select(trace,'early_tracy_anchor','mifa_early_tracy_check.lua')
    anchors=saved_client_clock(room,trace) if len(marker_rows)==1 else early(room,trace)
    fit=clockfit(anchors)
    save(target/'官方相对时钟至原生QPC.json',fit)
    print('anchors',len(anchors),'clock fit',fit['offset_range_ns'],flush=True)
    selected=add_early_frames(room,perf,frames,fit)
    result=zone_frame_report(trace,fit,selected)
    save(target/'慢帧内同步调用与未覆盖区间.json',result)
    print('selected',[(f,round(x['union_completed_zones_ms'],3),round(x['uncovered_ms'],3)) for f,x in result.items()],flush=True)

if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('room');process(a.parse_args().room)
