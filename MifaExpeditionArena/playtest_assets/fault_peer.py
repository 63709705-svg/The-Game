"""Inject one scoped client interruption when both native clients reach the same UI wait."""
import json
import re
import time

from multiplayer_present import holders
from y3_test_job import TestJob


class PeerInterruption:
    def __init__(self, job, args):
        if not isinstance(job, TestJob) or args.players != 2:
            raise ValueError("The disconnect test requires a private two-client job.")
        self.job = job
        self.args = args
        self.armed = {}
        self.stopped = False
        self.completion_reason = None

    def observe(self, path, client, line):
        if self.stopped or b"event=FAULT_PEER_ARMED " not in line or b"[MIFA] " not in line:
            return
        values = dict(re.findall(r"(\w+)=([^\s]+)", line.split(b"[MIFA] ", 1)[1].decode("utf-8").strip()))
        kind = "level" if self.args.suite == "dropchoice" else "event"
        expected = dict(event="FAULT_PEER_ARMED", run=self.args.log_dir.name, client=str(client),
                        peer="2", suite=self.args.suite, kind=kind, p1_submitted="1", p2_waiting="1")
        if client not in (1, 2) or any(values.get(key) != value for key, value in expected.items()):
            raise RuntimeError("Fault injection marker does not match the current client and stage.")
        token = (path, values["batch"], values["frozen"])
        if client in self.armed and self.armed[client] != token:
            raise RuntimeError("Unexpected second fault injection request for one client.")
        self.armed[client] = token

    def interrupt_when_ready(self, screenshots_ready):
        if self.stopped or set(self.armed) != {1, 2} or not screenshots_ready:
            return
        if self.armed[1][1:] != self.armed[2][1:]:
            raise RuntimeError("The two clients disagree on the batch or battle clock at interruption.")
        owners = {}
        for seat, (path, _, _) in self.armed.items():
            renderers = [owner for owner in holders(path) if (owner["image"] or "").lower() == "game_x64h.exe"]
            if len(renderers) != 1:
                raise RuntimeError(f"Could not identify a unique renderer holding the P{seat} log.")
            owners[seat] = renderers[0]
        if owners[1]["pid"] == owners[2]["pid"]:
            raise RuntimeError("The two native logs are owned by the same renderer.")
        self.args.check_owner()
        peer = owners[2]
        qpc, wall = time.perf_counter(), time.time()
        self.job.interrupt_client(peer["pid"], peer["process_start_filetime"], 65)
        receipt = dict(run=self.args.log_dir.name, suite=self.args.suite, peer=2, pid=peer["pid"],
                       creation_filetime=peer["process_start_filetime"], job_root_pid=self.job.root_pid,
                       method="terminate_verified_job_member", survivor_pid=owners[1]["pid"],
                       armed_logs={str(seat): data[0].name for seat, data in self.armed.items()},
                       batch=self.armed[2][1], stopped=True, exit_code=65, qpc_s=qpc, requested_qpc_s=qpc,
                       stopped_qpc_s=time.perf_counter(), unix_s=wall)
        with (self.args.log_dir / "peer-interruption.json").open("x", encoding="utf-8") as target:
            json.dump(receipt, target, indent=2, ensure_ascii=False)
        self.stopped = True
        print(f"Interrupted P2 for {self.args.suite}; P1 remains under supervision.", flush=True)
