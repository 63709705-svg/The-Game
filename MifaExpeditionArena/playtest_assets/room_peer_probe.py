"""Observe one isolated editor room and interrupt only its verified second seat."""
import ctypes as ct
from ctypes import wintypes as wt
import json
import os
import re
import socket
import struct
import subprocess
import time
from pathlib import Path

from fault_exit import SessionExitObserver, exit_code
from fault_peer import PeerInterruption
from y3_test_job import WAIT_TIMEOUT, api, checked, wait_handle


class TcpRow(ct.Structure):
    _fields_=[(k,wt.DWORD) for k in ("state","local","port","remote","remote_port","pid","offload")]


def room_connections(members):
    """Keep established IPv4 loopback rows belonging to this private test job only."""
    iphelper=ct.WinDLL("iphlpapi")
    get=api(iphelper,"GetTcpTable2",wt.DWORD,ct.c_void_p,ct.POINTER(wt.DWORD),wt.BOOL)
    size=wt.DWORD(0)
    code=get(None,ct.byref(size),False)
    while code==122:
        buf=ct.create_string_buffer(size.value)
        code=get(buf,ct.byref(size),False)
    if code: raise ct.WinError(code)
    count=wt.DWORD.from_buffer(buf).value
    rows=(TcpRow*count).from_buffer_copy(buf,ct.sizeof(wt.DWORD))
    return [(r.pid,socket.inet_ntoa(struct.pack("=I",r.local)),socket.ntohs(r.port),
             socket.inet_ntoa(struct.pack("=I",r.remote)),socket.ntohs(r.remote_port))
            for r in rows if r.state==5 and r.pid in members and (r.local&255)==127 and (r.remote&255)==127]


def peer_links(rows,host,peer):
    by_end={(a,pa,b,pb):pid for pid,a,pa,b,pb in rows}
    host_links={(by_end.get((b,pb,a,pa)),b,pb) for pid,a,pa,b,pb in rows if pid==host}
    found=[]
    for pid,a,pa,b,pb in rows:
        if pid!=peer: continue
        server=by_end.get((b,pb,a,pa))
        if server==host or (server not in (None,peer) and (server,b,pb) in host_links):
            found.append({"p2_pid":peer,"local_ip":a,"local_port":pa,"remote_ip":b,"remote_port":pb,
                          "remote_pid":server,"topology":"direct_p1" if server==host else "shared_room_listener"})
    return found


def endpoint_counts(host,peer):
    # UDP has no peer column in the endpoint table. Counts are diagnostic only.
    try:
        table = subprocess.run(
            [str(Path(os.environ["SystemRoot"]) / "System32/netstat.exe"), "-ano"],
            capture_output=True, timeout=6, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"unavailable": type(error).__name__}
    if table.returncode:
        return {"unavailable": table.returncode}
    counts={str(i):{} for i in (host,peer)}
    for line in table.stdout.splitlines():
        fields=line.split()
        if len(fields)<4 or fields[0] not in (b"TCP",b"UDP"): continue
        pid=fields[-1].decode("ascii",errors="ignore")
        if pid not in counts: continue
        label=fields[0].decode()+("6" if fields[1].startswith(b"[") else "4")
        counts[pid][label]=counts[pid].get(label,0)+1
    return counts


class RoomPeerProbe(PeerInterruption):
    def __init__(self,job,args):
        super().__init__(job,args)
        self.handles={seat:SessionExitObserver(job,args) for seat in (1,2)}
        self.proof={"run":args.log_dir.name,"suite":args.suite,"mode":args.peer_loss,
                    "job_root_pid":job.root_pid,"seat":2,"seats":{}}
        self.exit_mark=None
        self.window=None

    def save(self):
        (self.args.log_dir/"peer-transport.json").write_text(json.dumps(self.proof,indent=2),encoding="utf-8")

    def observe(self,path,client,line):
        super().observe(path,client,line)
        if client not in self.handles or b"[MIFA] " not in line:
            return
        if b"event=READY " in line or b"event=FAULT_PEER_EXIT_CALL " in line:
            fields=dict(re.findall(rb"(\w+)=([^\s]+)",line.split(b"[MIFA] ",1)[1]))
            if fields.get(b"run")!=self.args.log_dir.name.encode() or fields.get(b"client")!=str(client).encode(): return
            binding=self.handles[client]
            if fields.get(b"event")==b"READY" and fields.get(b"roster")==b"1,2" and fields.get(b"players")==b"2":
                binding.path=path
                binding._bind()
            elif client==2 and fields.get(b"api")==b"player.exit_game" and fields.get(b"seat")==b"2":
                self.exit_mark=time.perf_counter()
                self.proof["p2_native_call_ns"]=int(fields[b"counter_ns"])

    def interrupt_when_ready(self,screenshots_ready):
        if self.stopped or not screenshots_ready or set(self.armed)!={1,2}: return
        if self.armed[1][1:]!=self.armed[2][1:]: raise RuntimeError("Peer checkpoint mismatch")
        for seat,b in self.handles.items():
            b._bind()
            if not b.handle: return
            self.proof["seats"][str(seat)]={"pid":b.pid,"creation_filetime":b.created,"log":b.path.name}
        host,peer=self.handles[1],self.handles[2]
        if host.pid==peer.pid or not host.owned_and_alive(): raise RuntimeError("Survivor identity changed")
        self.proof.update(batch=self.armed[1][1],frozen=self.armed[1][2],armed_qpc_s=time.perf_counter())
        if self.args.peer_loss=="native":
            self.proof.update(method="native_exit_requested_by_p2",transport_cut=False)
        else:
            if not peer.owned_and_alive(): raise RuntimeError("P2 left before transport test")
            members=self.job._members()
            rows=room_connections(members)
            links=peer_links(rows,host.pid,peer.pid)
            self.proof.update(links_before=links,p2_loopback_rows=sum(r[0]==peer.pid for r in rows))
            if len(links)==1:
                link=links[0]
                if not (peer.owned_and_alive() and host.owned_and_alive() and
                        peer_links(room_connections(self.job._members()),host.pid,peer.pid)==links):
                    raise RuntimeError("Room connection changed before interruption")
                address=lambda value:struct.unpack("=I",socket.inet_aton(value))[0]
                row=(wt.DWORD*5)(12,address(link["local_ip"]),socket.htons(link["local_port"]),
                                 address(link["remote_ip"]),socket.htons(link["remote_port"]))
                delete=api(ct.WinDLL("iphlpapi"),"SetTcpEntry",wt.DWORD,ct.c_void_p)
                code=delete(ct.byref(row))
                if code: raise ct.WinError(code)
                after=peer_links(room_connections(members),host.pid,peer.pid)
                self.proof.update(method="reset_verified_room_loopback",transport_cut=link not in after,
                                  links_after=after,p2_alive_after=peer.owned_and_alive())
            else:
                # No uniquely attributable connection: exercise abrupt process loss separately.
                # No external IP, UDP endpoint or system-wide network setting is modified.
                self.job.interrupt_client(peer.pid,peer.created,65)
                self.proof.update(method="abrupt_p2_process_only",transport_cut=False,
                                  reason="no_unique_room_tcp_link",p2_exit_code=65)
        self.stopped=True
        self.proof["action_qpc_s"]=time.perf_counter()
        self.save()

    def poll(self):
        for b in self.handles.values():
            if b.path and not b.handle: b._bind()
        if "endpoint_counts" not in self.proof and all(b.handle for b in self.handles.values()):
            self.proof["endpoint_counts"]=endpoint_counts(self.handles[1].pid,self.handles[2].pid)
        if not self.stopped: return
        b=self.handles[2]
        if "p2_observed_exit_qpc_s" in self.proof: return
        if wait_handle(b.handle,0)==WAIT_TIMEOUT:
            if self.args.peer_loss=="native" and self.exit_mark and b.owned_and_alive():
                if not self.window:
                    from solo_exit_window import SoloExitWindow
                    self.window=SoloExitWindow(self.args.log_dir,b.pid,b.created,b.path.name,suite=self.args.suite,seat=2)
                self.window.inspect(self.exit_mark,b.owned_and_alive)
            return
        status=wt.DWORD()
        checked(exit_code(b.handle,ct.byref(status)))
        self.proof.update(p2_observed_exit_qpc_s=time.perf_counter(),p2_exit_code=status.value)
        self.save()

    def finish(self):
        try:
            self.poll()
            self.proof["before_cleanup"]=True
            self.proof["p2_alive_before_cleanup"]=bool(self.handles[2].handle and self.handles[2].owned_and_alive())
            self.save()
        finally:
            for b in self.handles.values(): b.close()
