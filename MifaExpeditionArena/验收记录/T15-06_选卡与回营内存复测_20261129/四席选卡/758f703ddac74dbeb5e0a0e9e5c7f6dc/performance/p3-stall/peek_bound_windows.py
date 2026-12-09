import ctypes as C, csv, json, time
from ctypes import wintypes as W
from pathlib import Path
root=Path('MifaExpeditionArena/maps/EntryMap/script/.log/758f703ddac74dbeb5e0a0e9e5c7f6dc/performance')
seats=json.loads((root/'seat_processes.json').read_text(encoding='utf-8-sig'))['seats']
u=C.WinDLL('user32',use_last_error=True)
cbtype=C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
u.EnumThreadWindows.argtypes=(W.DWORD,cbtype,W.LPARAM)
u.GetWindowThreadProcessId.argtypes=(W.HWND,C.POINTER(W.DWORD))
u.IsWindowVisible.argtypes=(W.HWND,)
u.IsHungAppWindow.argtypes=(W.HWND,)
with (root/'choice-cpu'/'thread-identities.csv').open(encoding='utf-8-sig',newline='') as f:
    raw=[r for r in csv.DictReader(f) if r.get('seat') in ('2','3') and r.get('pid')==str(seats[r['seat']]['pid'])]
ans={}
@cbtype
def cb(window,param):
    owner=W.DWORD();tid=u.GetWindowThreadProcessId(window,C.byref(owner))
    if owner.value in (34320,35724):
        rc=W.RECT();u.GetClientRect(W.HWND(window),C.byref(rc))
        ans[int(window)]=dict(pid=owner.value,tid=tid,hwnd=int(window),visible=u.IsWindowVisible(window),
            width=rc.right-rc.left,height=rc.bottom-rc.top)
    return True
for r in raw:
    u.EnumThreadWindows(int(r['tid']),cb,0)
p=root/'p3-stall'/'p2-p3-bound-thread-windows.json'
counts={str(pid):sum(r['pid']==str(pid) for r in raw) for pid in (34320,35724)}
ids=[w for w in ans.values() if w['visible'] and w['width']>=640 and w['height']>=480]
obs=[]
for i in range(41 if ids else 1):
    for win in ids:
        obs.append(dict(qpc_s=time.perf_counter(),**win,window_hung=int(u.IsHungAppWindow(W.HWND(win['hwnd'])))))
    if ids and i<40: time.sleep(.25)
p.write_text(json.dumps(dict(bound_thread_records=counts,windows=list(ans.values()),samples=obs),indent=2)+'\n',encoding='utf-8')
print('windows',list(ans.values()),'samples',len(obs))
if obs:
    for w in ids: print(w['pid'],w['hwnd'],{r['window_hung'] for r in obs if r['hwnd']==w['hwnd']})
