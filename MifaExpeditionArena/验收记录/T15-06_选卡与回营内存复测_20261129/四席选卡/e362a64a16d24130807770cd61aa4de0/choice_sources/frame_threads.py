"""Sample thread CPU/state only for a four-seat test and expose each run-owned window."""
import ctypes as ct
from ctypes import wintypes as wt
import json
from pathlib import Path
import struct
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
from performance_memory import enum_windows, foreground_window, get_rect, is_minimized, is_visible
from performance_memory import set_dpi, WINDOW_CALLBACK, window_pid


THREAD=struct.Struct("<qqqI4xQQQiiIII4x")
ROW=struct.Struct("<dIIQQIHH")


def expose(owners):
    user=ct.WinDLL("user32",use_last_error=True)
    user.GetWindowRect.argtypes=[wt.HWND,ct.POINTER(wt.RECT)]
    user.SetWindowPos.argtypes=[wt.HWND,wt.HWND,ct.c_int,ct.c_int,ct.c_int,ct.c_int,wt.UINT]
    user.WindowFromPoint.argtypes=[wt.POINT]
    user.WindowFromPoint.restype=wt.HWND
    old=set_dpi(-4)
    try:
        width,height=user.GetSystemMetrics(0),user.GetSystemMetrics(1)
        candidates={}
        @WINDOW_CALLBACK
        def scan(hwnd,_):
            pid=wt.DWORD()
            window_pid(hwnd,ct.byref(pid))
            if pid.value in owners and is_visible(hwnd) and not is_minimized(hwnd):
                rect=wt.RECT()
                if get_rect(hwnd,ct.byref(rect)) and rect.right>0 and rect.bottom>0:
                    item=(rect.right*rect.bottom,int(hwnd),rect.right,rect.bottom)
                    candidates[pid.value]=max(candidates.get(pid.value,item),item)
            return True
        enum_windows(scan,0)
        if set(owners)!=set(candidates):
            raise ValueError("Could not find all four real game windows")
        old_foreground=int(foreground_window() or 0)
        report={}
        for pid,seat in owners.items():
            _,hwnd,w,h=candidates[pid]
            rect=wt.RECT()
            assert user.GetWindowRect(hwnd,ct.byref(rect))
            xdir=-1 if seat in (1,3) else 1
            ydir=-1 if seat in (1,2) else 1
            x=(width-(rect.right-rect.left))//2+xdir*96
            y=(height-(rect.bottom-rect.top))//2+ydir*96
            assert user.SetWindowPos(hwnd,None,x,y,0,0,0x0015) # NOSIZE | NOZORDER | NOACTIVATE
            report[seat]=dict(pid=pid,hwnd=hwnd,before_xy=[rect.left,rect.top],requested_xy=[x,y],
                              client_before=[w,h],point=[48 if xdir<0 else width-49,48 if ydir<0 else height-49])
        def witness():
            previous=set_dpi(-4)
            try:
                for item in report.values():
                    current=wt.DWORD()
                    window_pid(user.WindowFromPoint(wt.POINT(*item["point"])),ct.byref(current))
                    rect=wt.RECT()
                    assert get_rect(item["hwnd"],ct.byref(rect))
                    item.update(client_after=[rect.right,rect.bottom],corner_owner=current.value)
                return {seat:item.copy() for seat,item in report.items()}
            finally:
                if previous:
                    set_dpi(previous)
        result=witness()
        return result,old_foreground,witness
    finally:
        if old:
            set_dpi(old)


def sample(run):
    folder=run/"performance"
    owners={item["pid"]:int(key) for key,item in json.loads((folder/"seat_processes.json").read_text())["seats"].items()}
    assert len(owners)==4 and ct.sizeof(ct.c_void_p)==8 and THREAD.size==80
    before,foreground,witness=expose(owners)
    started=time.perf_counter()
    placement=dict(started_qpc_s=started,foreground_before=foreground,first=before)
    (folder/"window-exposure.json").write_text(json.dumps(placement,indent=2),encoding="utf-8")
    ntdll=ct.WinDLL("ntdll")
    query=ntdll.NtQuerySystemInformation
    query.argtypes=[wt.DWORD,ct.c_void_p,wt.ULONG,ct.POINTER(wt.ULONG)]
    buffer=ct.create_string_buffer(8*1024*1024)
    length=wt.ULONG()
    samples=[]
    all_rows=bytearray()
    next_witness=0.0
    with (folder/"window-exposure-samples.csv").open("x",encoding="utf-8") as ui:
        ui.write("qpc_s,seat,corner_owner,client_w,client_h\n")
        while time.perf_counter()-started<250 and not (folder/"stop_present").exists():
            begin=time.perf_counter()
            status=query(5,buffer,len(buffer),ct.byref(length))
            if status:
                raise OSError("NtQuerySystemInformation: 0x%08x"%(status&0xffffffff))
            offset=0
            while True:
                next_offset,number=struct.unpack_from("<II",buffer,offset)
                pid=struct.unpack_from("<Q",buffer,offset+80)[0]
                if pid in owners:
                    for i in range(number):
                        kernel,user,created,wait,address,owner,tid,prio,base,switches,state,reason=THREAD.unpack_from(
                            buffer,offset+256+i*THREAD.size)
                        assert owner==pid and state<16
                        all_rows.extend(ROW.pack(begin,pid,tid,kernel,user,switches,state,reason))
                if not next_offset:
                    break
                offset+=next_offset
            if begin>=next_witness:
                for seat,item in witness().items():
                    w,h=item["client_after"]
                    ui.write(f"{begin},{seat},{item['corner_owner']},{w},{h}\n")
                ui.flush()
                next_witness=begin+1
            spent=time.perf_counter()-begin
            samples.append(spent)
            time.sleep(max(.001,.10-spent))
    (folder/"seat-threads.bin").write_bytes(all_rows)
    placement.update(polls=len(samples),sample_cost_mean_ms=1000*sum(samples)/max(1,len(samples)),
                     sample_cost_max_ms=1000*max(samples,default=0),
                     thread_row_struct=ROW.format,fields=["qpc_s","pid","tid","kernel_100ns","user_100ns",
                                                          "context_switches","thread_state","wait_reason"])
    (folder/"window-exposure.json").write_text(json.dumps(placement,indent=2),encoding="utf-8")


if __name__=="__main__":
    sample(Path(sys.argv[1]))
