"""Resolve HeapExpand/HeapContract stacks using the event's original PID, TID and QPC."""
from collections import Counter, defaultdict
import argparse
import ctypes as ct
import hashlib
import json
from pathlib import Path
import struct
import sys

OUT = Path(__file__).resolve().parent
PROJECT = next(p for p in OUT.parents if (p / 'playtest_assets' / 'heap_etl_report.py').is_file())
sys.path.insert(0, str(OUT))
sys.path.insert(0, str(PROJECT / 'playtest_assets'))
import heap_etl_report as etw
from native_windows import windows


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def run(source, destination, *, region_prefix=None, phases=None, spans=None):
    perf = source / 'performance'
    trace = perf / 'solo-heap.etl'
    meta = read(perf / 'solo-heap.json')
    target = read(perf / 'target.json')
    assert all(target[k] == meta[k] for k in ('pid', 'run', 'creation_filetime'))
    assert meta['status'] == 'stopped' and meta['start_result'] == meta['stop_result'] == 0
    assert meta['events_lost'] == meta['log_buffers_lost'] == 0
    assert len(meta['stack_opcodes']) == len(set(meta['stack_opcodes']))
    pid = meta['pid']
    salt = bytes.fromhex(meta['run'])
    stable_modules = [m for m in meta['modules_before'] if m in meta['modules_after']]
    resolve = etw.module_resolver(stable_modules)
    game, = [m for m in stable_modules if m['name'].lower() == 'game_x64h.exe']
    with open(game['path'], 'rb') as pe:
        game_sha = hashlib.file_digest(pe, 'sha256').hexdigest()
    mapping = read(OUT.parent / '普通怪堆栈映像元数据.json')
    assert etw.number(game['size']) == mapping['image_size'] and game_sha == mapping['pe_sha256']
    regions = {}
    is_natural = meta['selected'].startswith('round 1 first field sample')
    prefix = region_prefix or ('natural-regions-' if is_natural else 'vision-regions-')
    if phases is None:
        phases = ('field_start','field_end') if is_natural else ('before','after','stable_end')
    for phase in phases:
        snap = read(perf / f'{prefix}{phase}.json')
        assert all(snap[k] == meta[k] for k in ('pid', 'run', 'creation_filetime'))
        assert snap['status'] == 'sampled' and snap['allocation_granularity'] == 65536
        regions[phase] = snap['private_allocations']
    max_capacity = max(sum(v.values()) for pools in regions.values() for v in pools.values())
    def token(value):
        return hashlib.blake2s(value.to_bytes(8, 'little'), key=salt, digest_size=12).hexdigest()
    def enclosing(address):
        upper = address - address % 65536
        for base in range(upper, max(0, upper - max_capacity) - 1, -65536):
            fingerprint = token(base)
            sizes = {phase: sum(pools[fingerprint].values()) for phase,pools in regions.items() if fingerprint in pools}
            if sizes:
                present = {phase: size for phase, size in sizes.items() if base <= address < base+size}
                if present:
                    return dict(reservation=fingerprint, offset_B=address-base, reservation_sizes_B=present)
                # A snapshot may have a different layout, keep checking earlier bases.
        return dict(reservation=None, offset_B=None, reservation_sizes_B={})
    events = defaultdict(list)
    if spans is None:
        spans = windows(next(source.glob('lua_player01_*.log')), meta, etw)
    def catalog(e):
        h = e.header
        if h.pid != pid or bytes(h.provider) != etw.HEAP or h.descriptor_other[3] not in (37, 42):
            return
        op = h.descriptor_other[3]
        heap, size, address = etw.payload_fields(e, op)
        row = dict(qpc=h.qpc, tid=h.tid, op=op, size_B=size, heap_token=token(heap),
                   page_offset_B=address % 4096, schema_version=h.descriptor_other[0], payload_B=e.length,
                   native_window=next((name for a,b,name in spans if a <= h.qpc < b), 'between_windows'))
        row.update(enclosing(address))
        events[h.qpc, h.tid].append(row)
    header = etw.read_etl(trace, catalog)
    assert header['qpc_frequency_hz'] == meta['qpc_frequency_hz'] and header['clock_type'] == 1
    assert not any(v for k,v in header.items() if 'lost' in k)
    candidate_counts = defaultdict(Counter)
    stack_instances = defaultdict(lambda: defaultdict(list))
    def add(key, kind, raw):
        user = tuple(resolve(ip) for ip in raw if 0 < ip < (1 << 63))
        if user:
            stack_instances[key][kind].append(user)
    def stackcheck(e):
        h = e.header
        provider = bytes(h.provider)
        op = h.descriptor_other[3]
        if provider == etw.HEAP and h.pid == pid and op in (33, 34, 37, 42):
            key = h.qpc,h.tid
            if key in events:
                candidate_counts[key][op] += 1
                for frames in etw.attached_stacks(e):
                    add(key,'inline',frames)
        elif provider == etw.STACK and op == 32 and e.length >= 16:
            qpc,owner,tid = struct.unpack('<QII', ct.string_at(e.payload,16))
            key = qpc,tid
            if owner == pid and key in events:
                w = etw.width(e)
                data = ct.string_at(e.payload+16,e.length-16)
                add(key,'stackwalk',(ip for ip, in struct.iter_unpack('<Q' if w == 8 else '<I',data)))
    assert etw.read_etl(trace, stackcheck) == header
    rows = []
    stack_ids = {}
    for key,same_key_events in sorted(events.items()):
        counts = candidate_counts[key]
        kinds = stack_instances[key]
        unique = {sig for stacks in kinds.values() for sig in stacks}
        for row in same_key_events:
            row.update(matching_heap_events=dict(counts), stackwalk_occurrences=len(kinds['stackwalk']),
                       inline_occurrences=len(kinds['inline']))
            if sum(counts.values()) != 1 or len(unique)>1 or any(len(items)>1 for items in kinds.values()):
                row['coverage'] = 'ambiguous'
            elif not unique:
                row['coverage'] = 'missing'
            elif row['op'] not in meta['stack_opcodes']:
                row['coverage'] = 'not_configured'
            else:
                row['coverage'] = 'exact'
                signature, = unique
                row['stack_id'] = stack_ids.setdefault(signature, len(stack_ids)+1)
            rows.append(row)
    result = dict(run=meta['run'],pid=pid,real_pe_sha256=game_sha,header=header,
                  configured_opcodes=meta['stack_opcodes'],events=rows,
                  coverage={str(op):dict(Counter(r['coverage'] for r in rows if r['op']==op)) for op in (37,42)},
                  stacks=[dict(id=n,frames=frames) for frames,n in stack_ids.items()])
    destination.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n','utf8')
    print(meta['run'], len(rows), result['coverage'])


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('destination',type=Path)
    args = p.parse_args()
    run(args.source,args.destination)
