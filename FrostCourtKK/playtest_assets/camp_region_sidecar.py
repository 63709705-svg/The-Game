"""Sample only virtual-region metadata before five supervised Y3 camp measurement windows."""
import argparse
import ctypes as ct
from ctypes import wintypes as wt
import hashlib
import json
import os
from pathlib import Path
import re
import time
from memory_attribution import COMMIT, RESERVE, TYPES, Region, SystemInfo, system_info, virtual_query
from performance_memory import creation_filetime
from y3_test_job import api, checked, close_handle, kernel, open_process

IMAGE = api(kernel, "QueryFullProcessImageNameW", wt.BOOL, wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD))
RUNS = Path(__file__).resolve().parents[1] / "maps" / "EntryMap" / "script" / ".log"
CYCLES = range(6, 11)


def snapshot(handle, config, tokens, committed_ranges_for=()):
    start = time.perf_counter()
    cursor = regions = 0
    summary, by_base, committed_ranges = {}, {}, {}
    rec = Region()
    while cursor <= config.maximum:
        size = virtual_query(handle, cursor, ct.byref(rec), ct.sizeof(rec))
        if not size:
            raise ct.WinError(ct.get_last_error())
        base, length = rec.base or 0, rec.size
        if size != ct.sizeof(rec) or base > cursor or base + length <= cursor:
            raise RuntimeError("Invalid virtual region reported by Windows")
        cursor = base + length
        if rec.state not in (COMMIT, RESERVE):
            continue
        regions += 1
        kind = TYPES.get(rec.kind, "unclassified")
        state = "committed_B" if rec.state == COMMIT else "reserved_uncommitted_B"
        summary.setdefault(kind, {"committed_B": 0, "reserved_uncommitted_B": 0})[state] += length
        if kind == "private" and rec.allocation:
            by_base.setdefault(rec.allocation, {"committed_B": 0, "reserved_uncommitted_B": 0})[state] += length
            if committed_ranges_for and rec.state == COMMIT:
                runs = committed_ranges.setdefault(rec.allocation, [])
                offset = base - rec.allocation
                if runs and runs[-1][0] + runs[-1][1] == offset:
                    runs[-1][1] += length
                else:
                    runs.append([offset, length])
    end = time.perf_counter()
    private = {tokens(key): values for key, values in by_base.items()}
    result = dict(scan_start_qpc_s=start, scan_end_qpc_s=end, scan_ms=(end-start)*1000, regions=regions,
                  region_types=summary, private_allocations=private)
    if committed_ranges_for:
        result["private_commit_ranges"] = {}
        for allocation, entry in by_base.items():
            if sum(entry.values()) not in committed_ranges_for:
                continue
            runs = committed_ranges.get(allocation, [])
            if sum(length for _, length in runs) != entry["committed_B"]:
                raise RuntimeError("Committed ranges disagree with this game's reservation total")
            result["private_commit_ranges"][tokens(allocation)] = runs
        result["page_size_B"] = int(config.page_size)
    return result


class InheritedRegionObserver:
    """Use only the original process handle returned when the supervisor started its own Y3 client."""
    def __init__(self, handle, identity, folder, camp=False):
        from y3_test_job import process_id
        self.handle = handle
        self.identity = identity
        self.camp = camp
        self.path = folder / ("camp_regions.jsonl" if camp else "listener_regions.jsonl")
        self.marker_name = b" event=CAMP_MEMORY_BEGIN " if camp else b" event=LISTENER_REGION_BEGIN "
        self.salt = os.urandom(24)
        self.config = SystemInfo()
        system_info(ct.byref(self.config))
        self.disabled = None
        try:
            name, length = ct.create_unicode_buffer(32768), wt.DWORD(32768)
            checked(IMAGE(handle, 0, name, ct.byref(length)))
            if not (process_id(handle) == identity["pid"] and Path(name.value).name.lower() == "game_x64h.exe" and
                    creation_filetime(handle) == identity["creation_filetime"]):
                raise RuntimeError("Original handle does not match supervised Y3 identity")
        except (OSError, RuntimeError) as exc:
            self.disabled = str(exc)

    def token(self, base):
        return hashlib.blake2s(int(base).to_bytes(8,"little"), key=self.salt, digest_size=12).hexdigest()

    def marker(self, line):
        if self.marker_name not in line:
            return
        fields = dict(item.split(b"=", 1) for item in line.split(b"[MIFA]", 1)[1].split() if b"=" in item)
        if fields[b"run"].decode() != self.identity["run"] or fields[b"client"] != b"1":
            return
        now = time.perf_counter()
        row = dict(run=self.identity["run"], pid=self.identity["pid"], creation_filetime=self.identity["creation_filetime"],
                   seen_qpc_s=now, guard_start_qpc_s=int(fields[b"counter_ns"])/1e9)
        if self.camp:
            if fields[b"phase"] != b"prepare":
                return
            row["cycle"] = int(fields[b"cycle"])
        else:
            row.update(block=int(fields[b"block"]), arm=fields[b"arm"].decode(), stage=fields[b"stage"].decode())
        if self.disabled:
            row.update(status="unavailable", reason=self.disabled)
        elif now-row["guard_start_qpc_s"] > 1.1:
            row.update(status="skipped_late")
        else:
            try:
                row.update(snapshot(self.handle, self.config, self.token), status="sampled")
            except (OSError, RuntimeError) as exc:
                self.disabled = str(exc)
                row.update(status="unavailable", reason=self.disabled)
        with self.path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(row, separators=(",",":"))+"\n")


def collect(run, output):
    if not re.fullmatch("[0-9a-f]{32}", run):
        raise ValueError("Expected an existing supervised Y3 run identifier")
    folder = RUNS / run
    identity = json.loads((folder / "performance" / "target.json").read_text(encoding="utf-8"))
    if identity["run"] != run or identity["image"].lower() != "game_x64h.exe" or (folder / "cleanup.json").exists():
        raise RuntimeError("Expected one active supervised Y3 client")
    # This sampler receives only PROCESS_QUERY_INFORMATION. It cannot read or write process contents.
    handle = checked(open_process(0x0400, False, identity["pid"]))
    try:
        path, length = ct.create_unicode_buffer(32768), wt.DWORD(32768)
        checked(IMAGE(handle, 0, path, ct.byref(length)))
        if Path(path.value).name.lower() != "game_x64h.exe" or creation_filetime(handle) != identity["creation_filetime"]:
            raise RuntimeError("The active process identity no longer matches its supervised run")
        config = SystemInfo()
        system_info(ct.byref(config))
        if ct.sizeof(ct.c_void_p) != 8 or ct.sizeof(Region) != 48:
            raise RuntimeError("This observer requires Windows x64")
        # An opaque run-local token preserves same-base comparisons without exporting addresses.
        salt = os.urandom(24)
        def token(base):
            return hashlib.blake2s(int(base).to_bytes(8, "little"), key=salt, digest_size=12).hexdigest()
        log, = folder.glob("lua_player01_*.log")
        found = set()
        with log.open("rb") as stream, output.open("x", encoding="utf-8") as dest:
            stream.seek(0, os.SEEK_END)
            deadline = time.monotonic() + 3900
            print(f"Observing supervised client {identity['pid']} with query-only handle", flush=True)
            while len(found) < len(CYCLES):
                if time.monotonic() >= deadline or (folder / "cleanup.json").exists():
                    raise RuntimeError(f"Client stopped or timed out before all sparse snapshots: {sorted(found)}")
                line = stream.readline()
                if not line.endswith(b"\n"):
                    if line:
                        stream.seek(-len(line), os.SEEK_CUR)
                    time.sleep(.03)
                    continue
                if b"event=ACCOUNT_OPERATION seat=1 action=load status=loaded " not in line:
                    continue
                values = dict(item.split(b"=",1) for item in line.split(b"[MIFA]",1)[1].split() if b"=" in item)
                cycle = int(values[b"revision"])
                if cycle not in CYCLES or cycle in found:
                    continue
                if int(values[b"round"]) != cycle+1 or values[b"run"].decode() != run or int(values[b"tick"]) != 0:
                    raise RuntimeError("Account reload does not match scheduled camp")
                result = snapshot(handle, config, token)
                result.update(cycle=cycle, pid=identity["pid"], run=run, creation_filetime=identity["creation_filetime"])
                dest.write(json.dumps(result, separators=(",",":"))+"\n")
                dest.flush()
                found.add(cycle)
                print(f"Camp {cycle}: {result['regions']} regions in {result['scan_ms']:.1f} ms", flush=True)
    finally:
        close_handle(handle)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    collect(args.run,args.out)
