"""Calibrate the bundled Tracy reader, after the native memory experiment has ended."""
import ctypes as c
from ctypes import wintypes as w
import json
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import time

run_dir, out, tracy = map(Path, sys.argv[1:4])
out.mkdir(parents=True, exist_ok=True)
target = json.loads((run_dir / "performance" / "target.json").read_text(encoding="utf-8-sig"))
pid = int(target["pid"])
assert target["run"] == run_dir.name and target["image"].lower() == "game_x64h.exe"
kernel = c.WinDLL("kernel32", use_last_error=True)
kernel.OpenProcess.restype = w.HANDLE
handle = kernel.OpenProcess(0x1000, False, pid)
if not handle:
    raise OSError(c.get_last_error(), "could not bind target")
times = [w.FILETIME() for _ in range(4)]
assert kernel.GetProcessTimes(w.HANDLE(handle), *(c.byref(t) for t in times))
created = times[0].dwLowDateTime | (times[0].dwHighDateTime << 32)
assert created == int(target["creation_filetime"])
kernel.CloseHandle(w.HANDLE(handle))
tcp = c.WinDLL("iphlpapi").GetExtendedTcpTable

def listen():
    size = w.DWORD()
    tcp(None, c.byref(size), False, 2, 3, 0)
    for _ in range(4):
        buf = c.create_string_buffer(size.value)
        rc = tcp(buf, c.byref(size), False, 2, 3, 0)
        if rc == 0:
            break
        if rc != 122:
            raise OSError(rc, "TCP owner table")
    else:
        raise RuntimeError("TCP owner table changing")
    raw = buf.raw
    count, = struct.unpack_from("<I", raw)
    return {socket.ntohs(port & 65535)
            for state, addr, port, dst, dp, owner in struct.iter_unpack("<6I", raw[4:4+24*count])
            if owner == pid and state == 2}

log = run_dir / "lua_player01_test_account1.log"
initial = listen()
receipt = {"run": run_dir.name, "pid": pid, "creation_filetime": created, "before_ports": sorted(initial)}
capture = out / "calibration.tracy"
start = time.monotonic()
last = set(initial)
markers = []
while time.monotonic() - start < 480:
    body = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    markers = re.findall(r"event=COLD_PROFILE_[^\r\n]+", body)
    if any("COLD_PROFILE_ENABLED" in m for m in markers):
        last = listen()
        new = last - initial
        ports = sorted(p for p in new if 8086 <= p <= 8090)
        if len(ports) == 1:
            port = ports[0]
            receipt["observed_port"] = port
            try:
                result = subprocess.run([str(tracy/"capture.exe"), "-a","127.0.0.1","-p",str(port),
                                         "-o",str(capture),"-s","4"], capture_output=True, timeout=12)
                (out/"capture_output.txt").write_bytes(result.stdout+result.stderr)
                receipt["exit_code"] = result.returncode
            except subprocess.TimeoutExpired as exc:
                (out/"capture_output.txt").write_bytes((exc.stdout or b"")+(exc.stderr or b""))
                receipt["capture_timeout"] = True
            break
    if any("COLD_PROFILE_END" in m for m in markers) or "event=LIFETIME_END" in body:
        break
    time.sleep(0.2 if markers else 1.0)
receipt.update(when_enabled_ports=sorted(last), markers_when_checked=markers,
               trace_bytes=capture.stat().st_size if capture.exists() else 0)
if receipt["trace_bytes"] and receipt.get("exit_code") == 0:
    with (out/"zones_summary.csv").open("wb") as zones, (out/"export_stderr.txt").open("wb") as errors:
        exported = subprocess.run([str(tracy/"csvexport.exe"),str(capture)], stdout=zones,stderr=errors, timeout=30)
        receipt["export_exit_code"] = exported.returncode
(out/"calibration.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2),encoding="utf-8")
print(json.dumps({k:v for k,v in receipt.items() if k != "markers_when_checked"}, ensure_ascii=False))
