"""Use the historical room's actual balances and click windows; run both project views in Y3 Lua 5.4."""
import argparse
from bisect import bisect_left
import csv
import ctypes as ct
import hashlib
import json
import os
from pathlib import Path
import re
from statistics import median

def audit(log):
    folder=log.parent
    trace=[]
    visits=[]
    windows={}
    for line in log.open(encoding='utf-8'):
        if 'event=' not in line:continue
        event=line.split('event=',1)[1].split()[0]
        if event not in ('CAMP_MEMORY_BEGIN','CAMP_MEMORY_END','SOAK30_CYCLE_END','SOAK30_SAMPLE','ACCOUNT_OPERATION','HERO','META_VIEW','ROUND_INPUT_SENT'):continue
        d=dict(re.findall(r'\b(\w+)=([^\s]+)',line))
        i=int(d['round'])
        if event=='CAMP_MEMORY_BEGIN':
            w=windows.setdefault(int(d['cycle']),{})
            w['gc']=int(d['counter_ns'])/1e9;w['lua_KiB']=float(d['lua_kib'])
        elif event=='CAMP_MEMORY_END':
            w=windows[int(d['cycle'])];w['end']=int(d['counter_ns'])/1e9
            visits.append(int(d['balance']))
        elif event=='SOAK30_CYCLE_END':
            windows.setdefault(i,{})['click']=int(d['counter_ns'])/1e9
        elif event=='SOAK30_SAMPLE' and d['phase']=='result':
            windows.setdefault(i,{}).setdefault('result',int(d['counter_ns'])/1e9)
        if event in ('HERO','ACCOUNT_OPERATION','META_VIEW','ROUND_INPUT_SENT') and (int(d['tick'])==0 or d.get('action')=='return'):
            trace.append(d)
    rows=list(csv.DictReader((folder/'performance/process.csv').open(encoding='utf-8-sig')))
    assert len({r['pid'] for r in rows})==1
    ticks=[float(r['qpc_s']) for r in rows]
    values=[int(r['private_B']) for r in rows]
    completed=[]
    for cycle in range(1,len(visits)):
        w=windows[cycle]
        t=w['click']
        counts={k:len([x for x in trace if int(x['round'])==cycle+1 and x['event']==ev and
            (not check or x.get(check[0])==check[1])]) for k,ev,check in [
                ('hero_birth','HERO',None),('archive_load','ACCOUNT_OPERATION',('action','load')),
                ('loading_ui','META_VIEW',('status','loading')),('ready_ui','META_VIEW',('status','ready'))]}
        assert set(counts.values())=={1}
        prior=median(v for q,v in zip(ticks,values) if max(t-4,w['result'])<=q<t)
        stable=median(v for q,v in zip(ticks,values) if w['end']-4<=q<=w['end'])
        index=bisect_left(ticks,t)
        early=[(q,v) for q,v in zip(ticks[index:],values[index:]) if q<=t+3]
        peak=max(v for q,v in early)
        completed.append({'cycle':cycle,'click_qpc':t,'gc_delay_s':round(w['gc']-t,6),'stable_end_qpc':w['end'],
            'early_sample_count':len(early),'early_3s_peak_delta_B':peak-prior,'stable_delta_B':stable-prior,
            'released_from_peak_B':peak-stable,'post_GC_lua_KiB':w['lua_KiB'],**counts})
    assert len(completed)==9 and len(visits)==10
    return visits,completed

def lua_check(dll,files,visits):
    lua=ct.CDLL(str(dll));p=ct.c_void_p
    lua.luaL_newstate.restype=p
    lua.luaL_openlibs.argtypes=[p]
    lua.luaL_loadbufferx.argtypes=[p,ct.c_char_p,ct.c_size_t,ct.c_char_p,ct.c_char_p]
    lua.lua_pcallk.argtypes=[p,ct.c_int,ct.c_int,ct.c_int,ct.c_longlong,p]
    lua.lua_tolstring.argtypes=[p,ct.c_int,p];lua.lua_tolstring.restype=ct.c_char_p
    lua.lua_setglobal.argtypes=[p,ct.c_char_p];lua.lua_close.argtypes=[p]
    state=lua.luaL_newstate();lua.luaL_openlibs(state)
    def run(src,name,dest=None):
        err=lua.luaL_loadbufferx(state,src,len(src),name.encode(),None)
        err=err or lua.lua_pcallk(state,0,1 if dest is not None else 0,0,0,None)
        if err:raise RuntimeError(name+': '+lua.lua_tolstring(state,-1,None).decode())
        if dest:lua.lua_setglobal(state,dest.encode())
    try:
        run(b"""function require(name)
            if package.loaded[name] then return package.loaded[name] end
            local value=assert(loadfile('maps/EntryMap/script/'..name:gsub('%.','/')..'.lua'))()
            package.loaded[name]=value
            return value
        end""",'path')
        for name,path in files.items():run(path.read_bytes(),name,name)
        run(('return {'+','.join(map(str,visits))+'}').encode(),'visits','visits')
        src=b"""local all={}
        for _,mode in ipairs({'replace','append'}) do
            for _,v in ipairs({{'old',Old},{'new',New}}) do
                local values=Verify(v[2],visits,mode)
                for _,row in ipairs(values) do
                    all[#all+1]=table.concat({mode,v[1],row.round,row.registrations,row.dispatches,row.start_count,row.widgets,row.bound_start_handle},',')
                end
            end
        end
        return table.concat(all,'\\n')"""
        run(src,'comparison','')
        return lua.lua_tolstring(state,-1,None).decode().splitlines()
    finally:lua.lua_close(state)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dll',type=Path)
    args=parser.parse_args()
    here=Path(__file__).resolve().parent
    project=next(p for p in here.parents if (p/'header.project').is_file())
    dll=args.dll.resolve()
    log=next((here.parent.parent).glob('11_*/第二轮*/lua_player01_*.log'))
    visits,completed=audit(log)
    os.chdir(project)
    files={'Old':here/'修改前/mifa_meta_view.lua','New':project/'maps/EntryMap/script/mifa_meta_view.lua',
           'Verify':here/'重放营地按钮.lua'}
    data=lua_check(dll,files,visits)
    (here/'按钮逐次注册与投递.csv').write_text('binding_model,module,visit,registered,dispatched,start_count,widgets,start_handle\n'+'\n'.join(data)+'\n',encoding='utf-8-sig')
    with (here/'九次真实回营与三秒峰值.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=completed[0].keys());w.writeheader();w.writerows(completed)
    print(data[9],data[19],data[29],data[39])
    for r in completed:
        print(r['cycle'],*(round(r[k]/2**20,4) for k in ('early_3s_peak_delta_B','stable_delta_B','released_from_peak_B')))
    paths=[log,log.parent/'performance/process.csv',project/'maps/EntryMap/script/y3/object/scene_object/ui.lua',dll,*files.values(),Path(__file__)]
    (here/'离线输入SHA256.json').write_text(json.dumps({str(p.relative_to(project) if p.is_relative_to(project) else p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':main()
