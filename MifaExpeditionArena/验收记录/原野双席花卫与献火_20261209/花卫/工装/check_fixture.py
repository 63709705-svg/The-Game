"""Run the design's production regression and the private fixture's map placement/compile checks using the local Y3 Lua runtime."""
import argparse, ctypes, os
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--dll',type=Path,required=True)
args=p.parse_args()
kit=Path(__file__).resolve().parent
project=next(x for x in kit.parents if (x/'Playtest.ps1').exists())
lua=ctypes.CDLL(str(args.dll))
P=ctypes.c_void_p
C=ctypes.c_char_p
I=ctypes.c_int
def fn(name,result,*params):
    f=getattr(lua,name)
    f.restype=result
    f.argtypes=list(params)
    return f
state=fn('luaL_newstate',P)()
openlibs=fn('luaL_openlibs',None,P)
loadstring=fn('luaL_loadstring',I,P,C)
call=fn('lua_pcallk',I,P,I,I,I,ctypes.c_ssize_t,P)
last=fn('lua_tolstring',C,P,I,P)
close=fn('lua_close',None,P)
def run(code):
    if loadstring(state,code.encode()) or call(state,0,0,0,0,None):
        raise RuntimeError(last(state,-1,None).decode('utf-8','replace'))
os.chdir(project)
openlibs(state)
try:
    run("arg={}; package.path='maps/EntryMap/script/?.lua;'..package.path; local ok,why=xpcall(assert(loadfile('playtest_assets/test_flower_sentry_offline.lua')),debug.traceback); assert(ok,why)")
    replay=(kit/'offline_pause.lua').read_text(encoding='utf-8')
    run("local ok,why=xpcall(assert(load([====["+replay+"]====])),debug.traceback); assert(ok,why)")
    # Compile actual private script from its bytes. The fixture uses these same functions on its natural source actor.
    code=(kit/'mifa_flower_sentry_pair_check.lua').read_text(encoding='utf-8')
    run("flower_fixture=assert(load([====["+code+"]====]))()")
    driver=(kit/'offline_driver.lua').read_text(encoding='utf-8')
    run("local ok,why=xpcall(assert(load([====["+driver+"]====])),debug.traceback); assert(ok,why)")
    waves=(kit/'offline_waves.lua').read_text(encoding='utf-8')
    run("local ok,why=xpcall(assert(load([====["+waves+"]====])),debug.traceback); assert(ok,why)")
    run("""
local sites
for n=1,12 do
    local key,value=debug.getupvalue(flower_fixture.start,n)
    if key=='sites' then sites=value end
end
assert(type(sites)=='function')
local layout=require('mifa_map_layout')
local spitter=require('mifa_spitter')
local allowed=0
for _,home in ipairs(layout.enemy_spawn_points) do
    local s=sites({layout=layout},home.x,home.y)
    if s then
        assert(spitter.can_aim(layout,home.x,home.y,s.clear.x,s.clear.y))
        assert(not spitter.can_aim(layout,home.x,home.y,s.edge.x,s.edge.y))
        assert(not spitter.can_aim(layout,home.x,home.y,s.rock.x,s.rock.y))
        local t,kind=spitter.first_terrain(layout,home.x,home.y,s.rock.x-home.x,s.rock.y-home.y)
        assert(kind=='rock' and t>0 and t<1)
        print('PASS legal 760/761 cm positions and rock occlusion',home.id,t)
        allowed=allowed+1
    end
end
assert(allowed>0)
print('PASS legal boundary and rock sites at',allowed,'of',#layout.enemy_spawn_points,'ordinary candidate entries; no simulated client evidence')
""")
finally:
    close(state)
