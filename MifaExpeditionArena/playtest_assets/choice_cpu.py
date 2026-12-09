"""Sample the four verified Y3 renderers during the dedicated card-choice comparison."""
from contextlib import ExitStack
import csv
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path
import re
import struct
import sys
import time

ASSETS = Path(__file__).resolve().parent
sys.path.insert(0, str(ASSETS))
from choice_thread_identity import ThreadIdentities
from frame_threads import THREAD, ROW
from performance_memory import creation_filetime, exit_code, process_times
from y3_test_job import close_handle, open_process, PROCESS_QUERY_LIMITED_INFORMATION


def ticks(value):
    return value.dwHighDateTime << 32 | value.dwLowDateTime


def run_trial(room, seconds=1150):
    from choice_d3d11 import image_name, snapshot
    room = room.resolve(strict=True)
    root = ASSETS.parent / 'maps/EntryMap/script/.log'
    if room.parent != root or not re.fullmatch('[a-f0-9]{32}', room.name):
        raise ValueError('Expected one supervised project run directory')
    perf = room / 'performance'
    manifest = json.loads((perf / 'seat_processes.json').read_text(encoding='utf-8'))
    seats = manifest['seats']
    if (manifest['run'] != room.name or manifest['players'] != 4 or set(seats) != set('1234')
            or any(item['image'].lower() != 'game_x64h.exe' for item in seats.values())
            or len({item['pid'] for item in seats.values()}) != 4 or (perf / 'stop_present').exists()):
        raise ValueError('Four live bound renderers are required')
    folder = perf / 'choice-cpu'
    folder.mkdir()
    started = time.perf_counter()
    reason = 'duration'
    polls = 0
    with ExitStack() as stack:
        owners = {}
        for seat, item in seats.items():
            pid = item['pid']
            handle = open_process(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not handle:
                raise C.WinError(C.get_last_error())
            stack.callback(close_handle, handle)
            buf = C.create_unicode_buffer(32768)
            length = W.DWORD(len(buf))
            if (creation_filetime(handle) != item['process_start_filetime']
                    or not image_name(handle, 0, buf, C.byref(length))
                    or Path(buf.value).name.lower() != 'game_x64h.exe'):
                raise ValueError('Renderer identity changed for seat ' + seat)
            owners[pid] = seat, handle
        identities = ThreadIdentities(seats, folder, snapshot)
        stack.callback(identities.close)
        raw = stack.enter_context((folder / 'threads.bin').open('xb'))
        process_file = stack.enter_context((folder / 'cpu.csv').open('x', encoding='utf-8', newline=''))
        writer = csv.writer(process_file)
        writer.writerow(('qpc_s seat pid kernel_100ns user_100ns hard_faults_cumulative threads sample_cost_ms').split())
        query = C.WinDLL('ntdll').NtQuerySystemInformation
        query.argtypes = [W.DWORD, C.c_void_p, W.ULONG, C.POINTER(W.ULONG)]
        buf = C.create_string_buffer(8 * 1024 * 1024)
        used = W.ULONG()
        if C.sizeof(C.c_void_p) != 8 or THREAD.size != 80:
            raise ValueError('This CPU schema requires Windows x64')
        while time.perf_counter() - started <= seconds:
            if (perf / 'stop_present').exists():
                reason = 'run_finished'
                break
            now = time.perf_counter()
            status = query(5, buf, len(buf), C.byref(used))
            if status:
                raise OSError('Process counter snapshot 0x%08x' % (status & 0xffffffff))
            pos = 0
            alive = 0
            batch = bytearray()
            while True:
                step, count = struct.unpack_from('<II', buf, pos)
                pid = struct.unpack_from('<Q', buf, pos + 80)[0]
                if pid in owners:
                    seat, handle = owners[pid]
                    code = W.DWORD()
                    if exit_code(handle, C.byref(code)) and code.value == 259:
                        alive += 1
                        hard_faults = struct.unpack_from('<I', buf, pos + 16)[0]
                        for i in range(count):
                            k, u, created, _, entry, owner, tid, _, _, switches, state, wait = THREAD.unpack_from(
                                buf, pos + 256 + i * THREAD.size)
                            if owner != pid or state >= 16:
                                raise ValueError('Unexpected thread record')
                            batch.extend(ROW.pack(now, pid, tid, k, u, switches, state, wait))
                            identities.offer(now, pid, tid, created, entry)
                        born, ended, k, u = (W.FILETIME() for _ in range(4))
                        if not process_times(handle, C.byref(born), C.byref(ended), C.byref(k), C.byref(u)):
                            raise C.WinError(C.get_last_error())
                        writer.writerow([round(now, 7), seat, pid, ticks(k), ticks(u), hard_faults, count,
                                         round((time.perf_counter() - now) * 1000, 3)])
                if not step:
                    break
                pos += step
            if not alive:
                reason = 'renderers_exited'
                break
            raw.write(batch)
            identities.drain()
            if polls % 8 == 0:
                raw.flush()
                process_file.flush()
            polls += 1
            time.sleep(max(.005, .25 - (time.perf_counter() - now)))
    receipt = dict(run=room.name, pids=sorted(owners), start_qpc_s=started, end_qpc_s=time.perf_counter(),
                   period_s=.25, polls=polls, stop_reason=reason, row_schema=ROW.format)
    (folder / 'receipt.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room', type=Path)
    parser.add_argument('--seconds', type=int, default=1150)
    args = parser.parse_args()
    run_trial(args.room, args.seconds)
