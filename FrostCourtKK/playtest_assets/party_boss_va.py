"""Export page-matchable VA bounds for the opt-in, fifteen-second P1 warm-boss window."""
import csv
import hashlib
import json


CAPACITY = 16580608
GRANULARITY = 65536


def token(key,address):
    return hashlib.blake2s(address.to_bytes(8,"little"),key=key,digest_size=12).hexdigest()


class BossVaWindow:
    def __init__(self,stack,room,owner):
        self.path=room/"performance/party-boss-va-window.json"
        self.owner=owner
        self.room=room.name
        self.key=bytes.fromhex(room.name)
        self.window=None
        self.flushed_after_window=False
        self.dst=stack.enter_context((room/"performance/party-boss-va.csv").open("x",encoding="utf-8",newline=""))
        self.writer=csv.writer(self.dst)
        self.writer.writerow(["qpc_ticks","pid","tid","op","flags","size_B","first_block_token","start_in_block_B",
                              "last_block_token","large_commit_block_tokens"])

    def accepts(self,qpc,pid,hz):
        if pid!=self.owner["pid"]:
            return False
        if self.window is None:
            if not self.path.is_file():
                return False
            v=json.loads(self.path.read_text(encoding="utf-8"))
            if (v["run"]!=self.room or v["pid"]!=pid or v["creation_filetime"]!=self.owner["process_start_filetime"]
                    or not 0<v["end_qpc"]-v["start_qpc"]<=16):
                raise ValueError("VA window is not bound to this P1 process")
            self.window=(v["start_qpc"],v["end_qpc"])
        if qpc/hz>self.window[1] and not self.flushed_after_window:
            self.dst.flush()
            self.flushed_after_window=True
        return self.window[0]<=qpc/hz<=self.window[1]

    def record(self,qpc,pid,tid,op,flags,size,address):
        if pid!=self.owner["pid"] or not address or size<0:
            raise ValueError("Invalid target VA range")
        lo=address//GRANULARITY*GRANULARITY
        hi=(address+max(1,size)-1)//GRANULARITY*GRANULARITY
        blocks=""
        if op==98 and flags==0x1000 and 1048576<=size<=64*1048576:
            blocks=" ".join(token(self.key,n) for n in range(lo,hi+1,GRANULARITY))
        self.writer.writerow([qpc,pid,tid,op,flags,size,token(self.key,lo),address-lo,token(self.key,hi),blocks])
        if self.flushed_after_window:
            self.dst.flush()
