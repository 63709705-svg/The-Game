"""Select an intact four-seat DXGI trace when the FrameView provider failed."""
from collections import Counter
import csv
import json
from pathlib import Path


def inputs(folder):
    selection = folder / 'present_source.json'
    if selection.is_file():
        cap = json.loads(selection.read_text(encoding='utf-8'))
        return cap, folder / cap['input']
    cap = json.loads((folder/'frame_capture.json').read_text(encoding='utf-8'))
    return cap, folder/'present.csv'


def use_dxgi(run, reason):
    from analyze_choice_frames import dxgi_frames
    from collect_present import qpc_anchor
    folder = run/'performance'
    mapping = json.loads((folder/'seat_processes.json').read_text(encoding='utf-8'))
    expected = {owner['pid'] for owner in mapping['seats'].values()}
    if mapping['run'] != run.name or mapping['players'] != 4 or set(mapping['seats']) != {'1','2','3','4'} or len(expected) != 4:
        raise ValueError('Native DXGI fallback requires four distinct bound renderers')
    original = folder/'frame_capture.json'
    anchor = json.loads(original.read_text(encoding='utf-8'))['clock_start'] if original.is_file() else qpc_anchor()
    output = folder/'dxgi_fallback'
    output.mkdir(exist_ok=True)
    path = dxgi_frames(run,output,anchor['frequency_hz'],expected)
    intervals = Counter()
    bounds = {}
    with path.open(encoding='utf-8',newline='') as frames:
        for row in csv.DictReader(frames):
            pid, qpc, ms = int(row['ProcessId']), int(row['QpcTime']), float(row['MsBetweenPresents'])
            if ms > 0:
                intervals[pid] += 1
                lo, hi = bounds.get(pid, (qpc,qpc))
                bounds[pid] = min(lo,qpc), max(hi,qpc)
    if set(intervals) != expected or min(intervals.values()) < 2:
        raise ValueError(f'DXGI trace contains insufficient successful intervals per renderer: {dict(intervals)}')
    receipt = {'source':'Microsoft-Windows-DXGI ETW native application Present entry intervals (successful, non-TEST, per swapchain)',
               'run':run.name, 'input':path.relative_to(folder).as_posix(), 'reason':reason,
               'clock_start':anchor, 'sampled_pids':sorted(expected),'intervals_by_pid':intervals,
               'interval_end_qpc_bounds_by_pid':bounds, 'frameview_original':['frame_capture.json','present.csv','collector.log'],
               'etl':'seat-present.etl','trace_receipt':'seat-present.json'}
    pending = folder/'present_source.tmp'
    pending.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    pending.replace(folder/'present_source.json')
    return receipt
