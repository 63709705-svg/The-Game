import argparse, ctypes, os, json
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('project',type=Path);p.add_argument('script');p.add_argument('dll',type=Path);p.add_argument('--trace',action='store_true');p.add_argument('--external',type=Path)
a=p.parse_args()
file=os.path.relpath(a.external.resolve(),a.project.resolve()).replace('\\','/') if a.external else f'playtest_assets/{a.script}.lua'
engine=ctypes.CDLL(str(a.dll.resolve()));os.chdir(a.project)
P=ctypes.c_void_p
engine.luaL_newstate.restype=P;engine.luaL_openlibs.argtypes=[P];engine.luaL_loadstring.argtypes=[P,ctypes.c_char_p]
engine.lua_pcallk.argtypes=[P,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_longlong,P]
engine.lua_tolstring.argtypes=[P,ctypes.c_int,P];engine.lua_tolstring.restype=ctypes.c_char_p
engine.lua_close.argtypes=[P]
vm=engine.luaL_newstate();engine.luaL_openlibs(vm)
assert a.script.isidentifier()
setup="""function require(n)
 if package.loaded[n] then return package.loaded[n] end
 local file=n:gsub('%.','/')
 local value=assert(loadfile('maps/EntryMap/script/'..file..'.lua'))()
 package.loaded[n]=value return value end
"""
if a.trace:
    setup+="""local combat=require 'mifa_combat'
local previous=combat.new
function combat.new(ctx)
 local original=ctx.record
 ctx.record=function(kind,msg)
  print(('TRACE %d %d %s %s'):format(ctx.round(),ctx.tick(),kind,msg))
  return original(kind,msg)
 end
 return previous(ctx)
end
"""
setup+="""local ok,err=xpcall(function() dofile(%s) end,debug.traceback)
 if not ok then error(err,0) end"""%json.dumps(file,ensure_ascii=False)
rc=engine.luaL_loadstring(vm,setup.encode()) or engine.lua_pcallk(vm,0,0,0,0,None)
if rc:print(engine.lua_tolstring(vm,-1,None).decode('utf-8'))
engine.lua_close(vm)
raise SystemExit(rc)
