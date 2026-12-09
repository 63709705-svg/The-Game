"""Release only the five verified, threadless COW clones from the first stack calibration."""
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import json
import sys

project=next(p for p in Path(__file__).resolve().parents if (p/'header.project').is_file())
sys.path.insert(0,str(project/'playtest_assets'))
from mifa_choice_wct import api,close,open_proc,time_id,require,image_name,kernel
from y3_test_job import terminate_process,wait_handle
class Entry(C.Structure):
    _fields_=[('size',W.DWORD),('cnt',W.DWORD),('pid',W.DWORD),('heap',C.c_size_t),
              ('mod',W.DWORD),('threads',W.DWORD),('parent',W.DWORD),('priority',W.LONG),
              ('flags',W.DWORD),('image',W.WCHAR*260)]
snap=api(kernel,'CreateToolhelp32Snapshot',W.HANDLE,W.DWORD,W.DWORD)
first=api(kernel,'Process32FirstW',W.BOOL,W.HANDLE,C.POINTER(Entry))
more=api(kernel,'Process32NextW',W.BOOL,W.HANDLE,C.POINTER(Entry))
ids={76268:(70276,134404753326628888,'Game_x64h.exe'),76276:(70276,134404753328304682,'Game_x64h.exe'),
     64944:(64736,134404747398275108,'python.exe'),65376:(64736,134404747398027548,'python.exe'),
     64328:(64736,134404747397753327,'python.exe')}
def row(pid):
    h=snap(2,0)
    if h==C.c_void_p(-1).value:raise C.WinError()
    try:
        x=Entry();x.size=C.sizeof(x);ok=first(h,C.byref(x))
        while ok:
            if x.pid==pid:return x.pid,x.parent,x.threads,x.image
            ok=more(h,C.byref(x))
    finally:close(h)

def main():
    results=[]
    for pid,(owner,born,name) in ids.items():
        found=row(pid)
        if found is None:
            results.append(dict(pid=pid,state='already_absent'));continue
        if found!=(pid,owner,0,name):
            raise ValueError('A clone identity changed')
        h=open_proc(0x1000|0x100000|1,False,pid)
        require(h)
        try:
            path=C.create_unicode_buffer(32768);length=W.DWORD(len(path))
            require(image_name(h,0,path,C.byref(length)))
            if time_id(h)!=born or Path(path.value).name.lower()!=name.lower() or row(pid)!=found or pid==owner:
                raise ValueError('Refusing to act on a non-clone')
            require(terminate_process(h,0))
            wait=wait_handle(h,2000)
            results.append(dict(pid=pid,parent=owner,thread_count=0,creation=born,terminated=True,wait=wait))
            if wait!=0:raise RuntimeError('Clone did not signal exit')
        finally:close(h)
    Path(__file__).with_name('首次五个零线程克隆退出回执.json').write_text(json.dumps(results,indent=2),encoding='utf8')
    print(results)
if __name__=='__main__':main()
