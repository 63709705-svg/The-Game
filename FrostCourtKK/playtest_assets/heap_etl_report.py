"""Replay one archived Y3 Windows heap ETL, preserving its original QPC and PID.

Payload definitions: https://github.com/microsoft/perfview/blob/main/src/TraceEvent/Parsers/kerneltraceeventparser.mof
Only observed Windows heap allocation instances are counted. Freed pre-trace allocations
have unknown sizes, and retained requested bytes are different from committed private bytes.
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict, deque, namedtuple
import ctypes as ct
from ctypes import wintypes as wt
from functools import lru_cache
import hashlib
import json
from pathlib import Path
from statistics import median
import struct
import uuid

from dxgi_events import Callback, Logfile, Record
from verify_resource_memory import evidence


HEAP = uuid.UUID("222962ab-6180-4b88-a825-346b75f2a24a").bytes_le
STACK = uuid.UUID("def2fe46-7bd6-4b80-bd94-f57fe20d0ce3").bytes_le
Birth = namedtuple("Birth", "key size phase kind")
FIELDS = {33: 3, 34: 5, 35: 1, 36: 2, 37: 3, 42: 3}


def read_etl(path, consume):
    if ct.sizeof(Logfile) != 448 or ct.sizeof(Record) != 112:
        raise ValueError("This replay requires 64-bit Windows.")
    adv = ct.WinDLL("advapi32", use_last_error=True)
    adv.OpenTraceW.argtypes = [ct.POINTER(Logfile)]
    adv.OpenTraceW.restype = ct.c_uint64
    adv.ProcessTrace.argtypes = [ct.POINTER(ct.c_uint64), wt.ULONG, ct.c_void_p, ct.c_void_p]
    adv.CloseTrace.argtypes = [ct.c_uint64]
    errors = []

    @Callback
    def process(raw):
        if not errors:
            try:
                consume(raw.contents)
            except Exception as ex:  # ctypes callbacks cannot propagate Python exceptions
                errors.append(ex)

    trace = Logfile(file=str(path.resolve()), mode=0x10001000, callback=process)
    handle = ct.c_uint64(adv.OpenTraceW(ct.byref(trace)))
    if handle.value == 2**64 - 1:
        raise ct.WinError(ct.get_last_error())
    try:
        result = adv.ProcessTrace(ct.byref(handle), 1, None, None)
        if result:
            raise ct.WinError(result)
        if errors:
            raise errors[0]
        header = bytes(trace.file_header)
        return dict(qpc_frequency_hz=struct.unpack_from("<q", header, 256)[0],
                    clock_type=struct.unpack_from("<I", header, 272)[0],
                    header_events_lost=struct.unpack_from("<I", header, 48)[0],
                    header_buffers_lost=struct.unpack_from("<I", header, 276)[0],
                    consumer_events_lost=trace.lost)
    finally:
        adv.CloseTrace(handle)


def native_intervals(log, run, hz):
    native = evidence(log, {"run": run})
    if len(native["RESOURCE_BEGIN"]) != 1 or native["RESOURCE_BEGIN"][0].get("unit_model_probe") != "1":
        raise ValueError("Expected one UnitModelProbe native log from this run.")
    starts = {}
    spans = []
    markers = sorted((row for name in ("MEMDIAG_POINT", "MEMDIAG_POINT_END", "RESOURCE_LOAD_BEGIN", "RESOURCE_BLOCK")
                      for row in native[name]), key=lambda row: row["sequence"])
    for row in markers:
        name = row.get("stage", "work").removeprefix("resource_")
        label = f'block{int(row["block"]):02}_{row["sink"]}_{name}'
        tick = (int(row["counter_ns"]) * hz + 500_000_000) // 1_000_000_000
        if row["event"] in ("MEMDIAG_POINT", "RESOURCE_LOAD_BEGIN"):
            starts[label] = tick
        else:
            spans.append((starts.pop(label), tick, label))
    spans.sort()
    if any(a[1] > b[0] for a, b in zip(spans, spans[1:])):
        raise ValueError("Overlapping native monotonic windows.")
    return spans


def number(value):
    return int(value, 0) if isinstance(value, str) else int(value)


def module_resolver(rows):
    modules = sorted((number(row["base"]), number(row["size"]), row["name"]) for row in rows)
    base = [row[0] for row in modules]
    @lru_cache(maxsize=65536)
    def label(ip):
        index = bisect_right(base, ip) - 1
        if index >= 0:
            start, size, name = modules[index]
            if ip < start + size:
                return f"{name}+0x{ip-start:x}"
        return f"unmapped:0x{ip:x}"
    return label


def width(event):
    flags = event.header.flags
    if flags & 0x20:
        return 4
    if flags & 0x40:
        return 8
    raise ValueError(f"Unspecified pointer width, header flags {flags:#x}")


def payload_fields(event, op):
    w = width(event)
    n = FIELDS[op]
    if event.length < w*n:
        raise ValueError(f"Short heap payload for opcode {op}: {event.length}")
    return struct.unpack("<" + ("Q" if w == 8 else "I")*n, ct.string_at(event.payload, w*n))


class Ledger:
    def __init__(self, spans, pid):
        self.spans = spans
        self.starts = [row[0] for row in spans]
        self.cursor = 0
        self.pid = pid
        self.first = self.last = None
        self.live = {}
        self.previous_by_thread = defaultdict(lambda: deque(maxlen=2))
        self.windows = {}
        self.events = Counter()
        self.allocation_keys = {}
        self.stats = defaultdict(Counter)
        self.excluded_heap_schemas = Counter()

    def snapshot(self, name):
        self.windows[name] = tuple(self.live.values())

    def event(self, event):
        h = event.header
        if bytes(h.provider) != HEAP:
            return
        op = h.descriptor_other[3]
        if h.pid != self.pid:
            self.excluded_heap_schemas[f"{op}/v{h.descriptor_other[0]}/bytes{event.length}"] += 1
            return
        self.events[f"{op}/v{h.descriptor_other[0]}/bytes{event.length}"] += 1
        if op not in FIELDS:
            return
        tick = h.qpc
        if self.first is None:
            self.first = tick
        if self.last is not None and tick < self.last:
            raise ValueError("ETL delivered out-of-order target heap events; replay would be ambiguous.")
        self.last = tick
        while self.cursor < len(self.spans) and self.spans[self.cursor][1] <= tick:
            start, stop, name = self.spans[self.cursor]
            if self.first < stop:
                self.snapshot(name)
            self.cursor += 1
        phase = "between_windows"
        i = bisect_right(self.starts, tick) - 1
        if i >= 0 and tick < self.spans[i][1]:
            phase = self.spans[i][2]
        stats = self.stats[phase]
        data = payload_fields(event, op)
        heap = data[0]
        if op in (33, 34):
            k = (tick << 32) | h.tid
            # Store requested size and opcode in the unambiguous key. A
            # negative value is the number of events sharing this key.
            prior = self.allocation_keys.get(k)
            size = data[1] if op == 33 else data[3]
            self.allocation_keys[k] = ((size << 6) | op) if prior is None else (-2 if prior > 0 else prior-1)
        previous_ops = self.previous_by_thread[h.tid]
        if op == 34 and len(previous_ops) == 2:
            _, new_addr, old_addr, new_size, old_size = data
            (alloc_op, alloc_tick, alloc_data), (free_op, _, free_data) = previous_ops
            new = self.live.get((heap, new_addr))
            # The Windows heap can emit the inner Alloc+Free and then the outer
            # Realloc. Check exact addresses, size, thread and live generation.
            if (alloc_op == 33 and alloc_data == (heap, new_size, new_addr)
                    and free_op == 36 and free_data == (heap, old_addr)
                    and new is not None and new.key == (alloc_tick, h.tid)):
                stats["realloc_already_reported_as_alloc_free"] += 1
                stats["realloc_reported_size_delta_B"] += new_size - old_size
                self.live[(heap, new_addr)] = new._replace(kind="realloc_nested")
                previous_ops.append((op, tick, data))
                return
        previous_ops.append((op, tick, data))
        if op == 35:
            for key in [key for key in self.live if key[0] == heap]:
                del self.live[key]
                stats["destroyed_live_blocks"] += 1
            return
        if op in (37, 42):
            stats["expand_B" if op == 37 else "contract_B"] += data[1]
            return
        if op == 36:
            old = self.live.pop((heap, data[1]), None)
            if old:
                stats["known_free"] += 1
                stats["known_free_B"] += old.size
            else:
                stats["unknown_free"] += 1
            return
        kind = "alloc"
        if op == 33:
            _, size, addr = data
        else:
            _, addr, previous, size, old_size = data
            if addr:
                old = self.live.pop((heap, previous), None)
                kind = "realloc_known" if old else "realloc_unobserved_old"
                stats["realloc_reported_size_delta_B"] += size - old_size
                if old and old.size != old_size:
                    stats["realloc_old_size_differs"] += 1
        if not addr:
            stats["null_result"] += 1
            return
        key = (heap, addr)
        if key in self.live:
            stats["allocated_over_live_address"] += 1
            stats["discarded_overwritten_B"] += self.live[key].size
        self.live[key] = Birth((tick, h.tid), size, phase, kind)
        stats[kind] += 1
        stats["issued_requested_B"] += size


def attached_stacks(event):
    for i in range(event.extension_count):
        raw = ct.string_at(event.extended + i*16, 16)
        _, typ, _, size, ptr = struct.unpack("<HHHHQ", raw)
        if typ in (5, 6):
            w = 4 if typ == 5 else 8
            if size < 8 or (size-8) % w:
                raise ValueError("Malformed inline stack.")
            fmt = "Q" if w == 8 else "I"
            yield struct.unpack("<"+fmt*((size-8)//w), ct.string_at(ptr+8, size-8))


def stack_replay(path, pid, wanted, allocation_keys):
    stacks = defaultdict(set)
    occurrences = Counter()
    events = Counter()
    stack_identity = Counter()
    all_matches = {}
    ambiguous = object()
    def account(key, frames):
        k = (key[0] << 32) | key[1]
        if k not in allocation_keys:
            return
        user_frames = tuple(ip for ip in frames if 0 < ip < 1 << 63)
        if not user_frames:
            return
        # Intern equal tuples so a complete trace stores one stack object
        # per distinct call chain, rather than one per allocation address.
        stack_id = interned.setdefault(user_frames, len(interned))
        previous = all_matches.get(k)
        if previous is None or previous == stack_id:
            all_matches[k] = stack_id
        else:
            all_matches[k] = ambiguous
        if key in wanted:
            stacks[key].add(user_frames)
    interned = {}
    def visit(event):
        h = event.header
        provider = bytes(h.provider)
        op = h.descriptor_other[3]
        if provider == HEAP and h.pid == pid and op in (33, 34):
            key = (h.qpc, h.tid)
            if key in wanted:
                occurrences[key] += 1
            if event.extension_count:
                for frames in attached_stacks(event):
                    account(key, frames)
        elif provider == STACK:
            events[op] += 1
            if op != 32 or event.length < 16:
                return
            tick, stack_pid, tid = struct.unpack("<QII", ct.string_at(event.payload, 16))
            stack_identity["target" if stack_pid == pid else "excluded"] += 1
            key = (tick, tid)
            if stack_pid != pid:
                return
            w = width(event)
            n, rem = divmod(event.length-16, w)
            if rem:
                raise ValueError("Malformed StackWalk payload.")
            fmt = "Q" if w == 8 else "I"
            frames = struct.unpack("<"+fmt*n, ct.string_at(event.payload+16, n*w))
            if frames:
                account(key, frames)
    read_etl(path, visit)
    record_quality = Counter(exact=0, missing=0, ambiguous_user_stacks=0,
                             colliding_qpc_pid_tid_keys=0, events_with_colliding_key=0)
    by_opcode = defaultdict(Counter)
    for k, op in allocation_keys.items():
        if op < 0:
            record_quality["colliding_qpc_pid_tid_keys"] += 1
            record_quality["events_with_colliding_key"] += -op
            continue
        matched = all_matches.get(k)
        status = "missing" if matched is None else ("ambiguous_user_stacks" if matched is ambiguous else "exact")
        record_quality[status] += 1
        by_opcode[op & 63][status] += 1
    record_quality["events"] = sum((-op if op < 0 else 1) for op in allocation_keys.values())
    record_quality["distinct_qpc_pid_tid_keys"] = len(allocation_keys)
    record_quality["exact_fraction"] = record_quality["exact"] / max(1, record_quality["events"])
    return (stacks, occurrences, events, stack_identity,
            dict(overall=record_quality, unambiguous_keys_by_opcode=by_opcode), all_matches)


def check_unit_cadence(ledger, all_matches, labels, hz):
    # Follow up the 80 equal-sized blocks noticed in the first complete capture.
    # Select by the observed count/size, then check that entire raw stack and
    # size against every allocation over the complete trace, including controls.
    work = "block02_direct_work"
    stable = ledger.windows.get("block02_direct_after", ())
    groups = defaultdict(list)
    for b in stable:
        if b.phase == work and b.kind == "alloc" and b.size == 272:
            site = all_matches.get((b.key[0] << 32) | b.key[1])
            if isinstance(site, int):
                groups[site].append(b)
    candidates = {site: births for site, births in groups.items() if len(births) == 80}
    if not candidates:
        return []
    phase_start = {name: start for start, stop, name in ledger.spans}
    work_start = phase_start[work]
    observed = {name for start, stop, name in ledger.spans if start <= ledger.last and stop >= ledger.first}
    observations = defaultdict(lambda: defaultdict(list))
    for k, packed in ledger.allocation_keys.items():
        if packed < 0 or packed >> 6 != 272 or all_matches.get(k) not in candidates:
            continue
        tick = k >> 32
        i = bisect_right(ledger.starts, tick) - 1
        phase = ledger.spans[i][2] if i >= 0 and tick < ledger.spans[i][1] else "between_windows"
        observations[all_matches[k]][phase].append((tick, packed & 63))
    results = []
    for site, births in candidates.items():
        phases = observations[site]
        times = sorted(t for t, op in phases[work] if op == 33)
        intervals = [(b-a)*1000/hz for a,b in zip(times, times[1:])]
        offsets = [(t-work_start)*1000/hz for t in times]
        residuals = [v-offsets[0]-100*i for i,v in enumerate(offsets)]
        birth_set = set(births)
        final = [b for b in ledger.windows["trace_end"] if b in birth_set]
        results.append(dict(stack=labels[births[0].key], exact_size_B=272,
                            by_window={p:dict(alloc=sum(op==33 for t,op in phases[p]),
                                              realloc=sum(op==34 for t,op in phases[p]))
                                       for p in sorted(observed|{"between_windows"})},
                            work_birth_offsets_ms=offsets, gap_min_ms=min(intervals), gap_median_ms=median(intervals),
                            gap_max_ms=max(intervals), offset_error_relative_to_first_and_100ms_ms=[min(residuals),max(residuals)],
                            still_alive_after_stable=len(births), still_alive_at_end=len(final)))
    return results


def summarize(births, owner, app_modules, top=15):
    sites = defaultdict(Counter)
    app_sites = defaultdict(Counter)
    origins = defaultdict(Counter)
    for x in births:
        sig = owner(x.key)
        sites[sig]["blocks"] += 1
        sites[sig]["bytes"] += x.size
        app = next((ip for ip in sig if ip.partition("+")[0].casefold() in app_modules), "no_game_folder_frame")
        app_sites[app]["blocks"] += 1
        app_sites[app]["bytes"] += x.size
        origins[x.phase]["blocks"] += 1
        origins[x.phase]["bytes"] += x.size
        origins[x.phase][x.kind+"_bytes"] += x.size
    order = sorted(sites.items(), key=lambda item: -item[1]["bytes"])
    apps = sorted(app_sites.items(), key=lambda item: -item[1]["bytes"])
    return dict(blocks=len(births), bytes=sum(row.size for row in births), origin=origins,
                top_game_folder_frames=[dict(frame=frame, **v) for frame, v in apps[:top]],
                top=[dict(stack=s, **v) for s, v in order[:top]])


def report(etl, meta, log):
    run, pid, hz = meta["run"], int(meta["pid"]), int(meta["qpc_frequency_hz"])
    if pid <= 0 or not int(meta["creation_filetime"]) or hz <= 0:
        raise ValueError("Missing target game identity or QPC frequency.")
    capped = (meta["stop_result"] == 1502 and meta["stop_reason"] == "size_guard" and
              meta["guard_exit_code"] == 0 and meta["etl_bytes"] >= meta["limit_bytes"])
    if meta["start_result"] != 0 or (meta["stop_result"] != 0 and not capped):
        raise ValueError("Expected a closed ETL or a guarded file-limit stop.")
    before = {(row["path"].lower(), number(row["base"]), number(row["size"])): row
              for row in meta["modules_before"]}
    after = {(row["path"].lower(), number(row["base"]), number(row["size"]))
             for row in meta["modules_after"]}
    stable_modules = [row for key, row in before.items() if key in after]
    images = [Path(row["path"]) for row in stable_modules if row["name"].lower() == "game_x64h.exe"]
    if len(images) != 1:
        raise ValueError("Missing unambiguous target game image in stable PID modules.")
    # On this distribution the game EXE is installed at game/<exe> or Engine/Binaries/Win64/<exe>.
    game_dir = next((folder for folder in images[0].parents if folder.name.casefold() == "game"), images[0].parent)
    game_modules = {row["name"].casefold() for row in stable_modules if Path(row["path"]).is_relative_to(game_dir)}
    ledger = Ledger(native_intervals(log, run, hz), pid)
    header = read_etl(etl, ledger.event)
    if header["qpc_frequency_hz"] != hz or header["clock_type"] & 3 != 1:
        raise ValueError(f"Original ETL clock disagrees with recorder QPC: {header}")
    if ledger.first is None:
        raise ValueError("No target-PID heap events in ETL.")
    ledger.snapshot("trace_end")
    wanted = {birth.key for rows in ledger.windows.values() for birth in rows}
    stacks, occurrences, stack_events, stack_identity, all_quality, all_matches = stack_replay(etl, pid, wanted, ledger.allocation_keys)
    label = module_resolver(stable_modules)
    labels = {}
    quality = Counter()
    for key in wanted:
        candidates = {tuple(label(ip) for ip in stack if 0 < ip < (1 << 63)) for stack in stacks[key]}
        candidates.discard(())
        if occurrences[key] != 1:
            status = "ambiguous_heap_event"
        elif not candidates:
            status = "missing_user_stack"
        elif len(candidates) > 1:
            status = "ambiguous_user_stack"
        else:
            status = "exact"
        quality[status] += 1
        labels[key] = next(iter(candidates)) if status == "exact" else (status,)
    windows = {}
    for name, rows in ledger.windows.items():
        windows[name] = dict(all_observed=summarize(rows, labels.__getitem__, game_modules))
        if name != "trace_end":
            windows[name]["born_in_window"] = summarize([r for r in rows if r.phase == name], labels.__getitem__, game_modules)
    last = ledger.windows["trace_end"]
    final_by_origin = {phase: summarize([r for r in last if r.phase == phase], labels.__getitem__, game_modules)
                       for phase in ledger.stats}
    complete_work = {}
    for start, stop, phase in ledger.spans:
        if not phase.endswith("_work") or not (ledger.first <= start < stop <= ledger.last):
            continue
        prefix = phase.removesuffix("work")
        first = ledger.windows.get(prefix+"before")
        work = ledger.windows.get(phase)
        after = ledger.windows.get(prefix+"after")
        if first is None or work is None or after is None:
            continue
        initial_keys = {b.key for b in first}
        final_keys = {b.key for b in after}
        born = [b for b in after if b.phase == phase]
        complete_work[phase] = dict(
            observed_live_bytes_before=sum(b.size for b in first),
            observed_live_bytes_work_end=sum(b.size for b in work),
            observed_live_bytes_after_stable_window=sum(b.size for b in after),
            born_during_work_live_at_work_end=sum(b.size for b in work if b.phase == phase),
            born_during_work_live_at_stable_end=summarize(born, labels.__getitem__, game_modules),
            before_births_still_live_at_stable_end=sum(b.size for b in after if b.key in initial_keys),
            before_births_released_by_stable_end=sum(b.size for b in first if b.key not in final_keys))
    with etl.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    spans = [dict(phase=name, start_qpc=a, end_qpc=b, fully_observed=ledger.first<=a and b<=ledger.last)
             for a,b,name in ledger.spans if a <= ledger.last and b >= ledger.first]
    loss = {name: meta[name] for name in ("events_lost", "log_buffers_lost")}
    loss.update({name: count for name, count in header.items() if "lost" in name})
    collision_count = sum(row["allocated_over_live_address"] for row in ledger.stats.values())
    clean_stream = not capped and all(value == 0 for value in loss.values()) and not collision_count
    return dict(run=run, pid=pid, creation_filetime=meta["creation_filetime"], etl_sha256=digest,
                trace_header=header, recorder={key: val for key, val in meta.items() if key not in ("modules_before", "modules_after")},
                stable_modules=len(stable_modules), modules_only_before=len(before)-len(stable_modules),
                game_folder_for_module_group=str(game_dir),
                modules_only_after=len(after)-len(stable_modules), loss=loss,
                file_limit_reached=capped, no_reported_loss_or_live_overwrites=clean_stream,
                first_heap_qpc=ledger.first, last_heap_qpc=ledger.last,
                schemas=ledger.events, excluded_non_target_heap_schemas=ledger.excluded_heap_schemas,
                stack_opcodes=stack_events, stackwalk_payload_pid_counts=stack_identity,
                stack_registration_for_all_alloc_realloc_events=all_quality,
                stack_registration_for_snapshot_allocations=quality, overlap=spans,
                phase_activity=ledger.stats, snapshots=windows, fully_covered_work_and_cleanup=complete_work,
                post_hoc_unit_cadence_candidates=check_unit_cadence(ledger, all_matches, labels, hz),
                trace_end_by_birth_phase=final_by_origin)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("etl", type=Path)
    parser.add_argument("--meta", required=True, type=Path)
    parser.add_argument("--log", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    meta = json.loads(args.meta.read_text(encoding="utf-8-sig"))
    result = report(args.etl, meta, args.log)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    print("Heap schemas:", result["schemas"])
    print("QPC/stack quality:", result["trace_header"], result["stack_registration_for_snapshot_allocations"])
