"""Read OS-assigned descriptions only for threads in already-verified test processes. No profiler/debugger."""
import ctypes as C
from ctypes import wintypes as W

lib=C.WinDLL("kernel32",use_last_error=True)
def api(dll,name,rv,*args):
    f=getattr(dll,name);f.restype=rv;f.argtypes=list(args);return f
open_thread=api(lib,"OpenThread",W.HANDLE,W.DWORD,W.BOOL,W.DWORD)
owner_of=api(lib,"GetProcessIdOfThread",W.DWORD,W.HANDLE)
thread_times=api(lib,"GetThreadTimes",W.BOOL,W.HANDLE,*([C.POINTER(W.FILETIME)]*4))
get_name=api(lib,"GetThreadDescription",C.c_long,W.HANDLE,C.POINTER(C.c_void_p))
free_name=api(lib,"LocalFree",W.HANDLE,W.HANDLE)
close=api(lib,"CloseHandle",W.BOOL,W.HANDLE)

def name_if_owned(allowed_pids,pid,tid,expected_creation_filetime):
    if len(allowed_pids)!=4 or pid not in allowed_pids: raise ValueError("only the four live seat PIDs are accepted")
    h=open_thread(0x0800,False,tid)  # THREAD_QUERY_LIMITED_INFORMATION
    if not h:return "thread_gone_or_unavailable",""
    try:
        if owner_of(h)!=pid:return "thread_id_reused",""
        created,ended,kernel,user=(W.FILETIME() for _ in range(4))
        if not thread_times(h,C.byref(created),C.byref(ended),C.byref(kernel),C.byref(user)):
            return "thread_unavailable",""
        value=(created.dwHighDateTime<<32)|created.dwLowDateTime
        if value!=expected_creation_filetime:return "thread_id_reused",""
        target=C.c_void_p()
        hr=get_name(h,C.byref(target))
        try:
            if hr<0:return "description_unavailable",""
            name=C.wstring_at(target) if target.value else ""
            return ("named" if name else "unnamed"),name
        finally:
            if target.value:free_name(target)
    finally:
        close(h)


if __name__=="__main__":
    try:name_if_owned({1,2,3,4},5,123,456)
    except ValueError:pass
    else:raise AssertionError("incorrect PID accepted")
    print("API symbols and target predicate verified; no thread was opened.")
