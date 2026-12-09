"""Join local process accounting intervals to overlapping card windows and every DXGI frame."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
ROOMS = [
    'ab9b788685574cfdb6076bf16f11a189',
    '172963b3703c4edfa0b3a8ca1522e7c4',
    'a6c6dfd097f94fdf94776e090cacca16',
]
MIB = 1024**2
sources = {}


def rows(path):
    with path.open('rb') as stream:
        sources[path.relative_to(BASE).as_posix()] = hashlib.file_digest(stream, 'sha256').hexdigest()
    with path.open(encoding='utf-8-sig', newline='') as stream:
        yield from csv.DictReader(stream)


def by_seat(path):
    grouped = defaultdict(list)
    for record in rows(path):
        grouped[record['seat']].append(record)
    return grouped


def native_frames(path):
    grouped = defaultdict(list)
    chains = defaultdict(set)
    for r in rows(path):
        pid = r['ProcessId']
        end = int(r['QpcTime']) / 10_000_000
        ms = float(r['MsBetweenPresents'])
        chains[pid].add(r['SwapChainAddress'])
        grouped[pid].append((end, end-ms/1000, ms))
    assert all(len(value) == 1 for value in chains.values()), chains
    return {pid: sorted(frames) for pid, frames in grouped.items()}


def present_coverage(frames, ends, a, b):
    """Count edge-crossing intervals; gaps between recorded intervals do not count."""
    start = bisect_right(ends, a)
    stop = min(len(frames), bisect_left(ends, b) + 1)
    cover = 0
    highest = 0
    previous_end = a
    for end, begin, ms in frames[start:stop]:
        if min(end,b) <= max(begin,a):
            continue
        cover += max(0, min(end,b) - max(begin,a,previous_end))
        previous_end = max(previous_end,end)
        highest = max(highest,ms)
    return 100*cover/(b-a), highest


def delta(left, right, key):
    return int(right[key]) - int(left[key])


def analyze(run):
    room = BASE/run
    data = BASE/'系统计数'/run
    host = data/'host_choice_counters.csv'
    mem = by_seat(host) if host.is_file() else {
        seat: list(rows(room/'performance'/f'P{seat}'/'process.csv')) for seat in '1234'}
    cpu_path = data/'cpu.csv'
    cpus = by_seat(cpu_path) if cpu_path.is_file() else {}
    presents = native_frames(room/'DXGI'/'dxgi_frames.csv')
    menus = by_seat(room/'DXGI'/'choice_windows.csv')
    for seat, samples in mem.items():
        pids = {r['pid'] for r in samples}
        assert len(pids) == 1
        pid = next(iter(pids))
        frames = presents[pid]
        ends = [f[0] for f in frames]
        times = [float(r['qpc_s']) for r in samples]
        assert times == sorted(set(times))
        cpu = cpus.get(seat,[])
        assert all(r['pid'] == pid for r in cpu)
        cpu_times = [float(r['qpc_s']) for r in cpu]
        for menu in menus[seat]:
            opening, closing = float(menu['open_qpc']), float(menu['close_qpc'])
            for i in range(bisect_left(times,opening-1.35),bisect_left(times,closing)):
                # Fixed method independent of frame times, private bytes and CPU values.
                a = times[i]
                j = bisect_left(times,a+0.9)
                if j >= len(times): continue
                b = times[j]
                if b-a>1.35 or min(b,closing)-max(a,opening)<0.25: continue
                percent, maximum = present_coverage(frames,ends,a,b)
                row = dict(run=run,seat=seat,tick=menu['tick'],start_qpc=a,end_qpc=b,
                    seconds=b-a,menu_overlap_s=min(b,closing)-max(a,opening),
                    menu_peak_including_edges_ms=menu['peak_including_edges'],
                    interval_coverage_pct=percent,interval_peak_including_edges_ms=maximum,
                    private_delta_MiB=delta(samples[i],samples[j],'private_B')/MIB,
                    working_set_delta_MiB=delta(samples[i],samples[j],'working_set_B')/MIB,
                    page_fault_delta=delta(samples[i],samples[j],'total_process_page_faults') if host.is_file() else '',
                    cpu_from_qpc='',cpu_to_qpc='',cpu_inside_s='',kernel_inside_ms='',kernel_ms_per_s='',
                    user_inside_ms='',hard_faults_inside='')
                lo, hi = bisect_left(cpu_times,a), bisect_right(cpu_times,b)-1
                if 0 <= lo < hi < len(cpu_times) and cpu_times[hi]-cpu_times[lo]>=0.5:
                    first, last = cpu[lo], cpu[hi]
                    seconds = cpu_times[hi]-cpu_times[lo]
                    kernel = delta(first,last,'kernel_100ns')/10000
                    row.update(cpu_from_qpc=cpu_times[lo],cpu_to_qpc=cpu_times[hi],cpu_inside_s=seconds,
                        kernel_inside_ms=kernel,kernel_ms_per_s=kernel/seconds,
                        user_inside_ms=delta(first,last,'user_100ns')/10000,
                        hard_faults_inside=delta(first,last,'hard_faults_cumulative'))
                yield row


def main():
    records = [r for run in ROOMS for r in analyze(run)]
    output = HERE/'各席开窗秒级进程变化与逐帧上下界.csv'
    with output.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream,fieldnames=records[0])
        writer.writeheader()
        writer.writerows(records)
    run = ROOMS[1]
    cpu = by_seat(BASE/'系统计数'/run/'cpu.csv')
    peaks = []
    for r in rows(BASE/run/'DXGI'/'slow_choice_presents.csv'):
        if float(r['ms']) < 1000:
            continue
        a,b = float(r['from_qpc']),float(r['to_qpc'])
        inside = [t for t in cpu[r['seat']] if a<=float(t['qpc_s'])<=b]
        first,last = inside[0],inside[-1]
        seconds = float(last['qpc_s'])-float(first['qpc_s'])
        kernel = delta(first,last,'kernel_100ns')/10000
        peaks.append(dict(run=run,seat=r['seat'],tick=r['tick'],present_ms=r['ms'],
            frame_from_qpc=a,frame_to_qpc=b,cpu_from_qpc=first['qpc_s'],cpu_to_qpc=last['qpc_s'],
            cpu_inside_s=seconds,kernel_inside_ms=kernel,kernel_ms_per_s=kernel/seconds,
            user_inside_ms=delta(first,last,'user_100ns')/10000,
            hard_faults_inside=delta(first,last,'hard_faults_cumulative')))
    with (HERE/'旧三次秒峰帧内内核用时.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer = csv.DictWriter(stream,fieldnames=peaks[0])
        writer.writeheader()
        writer.writerows(peaks)
    (HERE/'普通窗采集输入SHA256.json').write_text(
        json.dumps(sources, ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for run in ROOMS:
        good = [r for r in records if r['run']==run and r['interval_coverage_pct']>=99
                and float(r['menu_peak_including_edges_ms'])<=50 and r['interval_peak_including_edges_ms']<=50]
        print(run[:4], len(good),len({(r['seat'],r['tick']) for r in good}))
        for key in ['private_delta_MiB','page_fault_delta','kernel_ms_per_s']:
            available = [r for r in good if r[key]!='']
            if available:
                s = max(available,key=lambda r:r[key])
                print(key,s['seat'],s['tick'],s[key],s['interval_peak_including_edges_ms'])


if __name__=='__main__':
    main()
