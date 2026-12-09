"""Reuse the existing Lua 5.4 UI test model and compare actual G and H offers on both views."""
from pathlib import Path
import os
import ctypes as ct
import json

HERE=Path(__file__).resolve().parent
os.chdir(HERE)
lib=ct.CDLL(r'D:\Program Files\y3\games\2.0\game\Package\ExternalResource\mock_mls\lua54.dll')
pointer,raw=ct.c_void_p,ct.c_char_p
for name,typ,args in [('luaL_newstate',pointer,[]),('luaL_openlibs',None,[pointer]),('lua_close',None,[pointer]),
    ('luaL_loadbufferx',ct.c_int,[pointer,raw,ct.c_size_t,raw,raw]),
    ('lua_pcallk',ct.c_int,[pointer,ct.c_int,ct.c_int,ct.c_int,ct.c_ssize_t,pointer]),
    ('lua_tolstring',raw,[pointer,ct.c_int,pointer])]:
    func=getattr(lib,name);func.restype=typ;func.argtypes=args
kernel=ct.windll.kernel32
kernel.SetPriorityClass(kernel.GetCurrentProcess(),0x40)
source=(HERE.parent/'replay.lua').read_text('utf8').split('    local function capture(tag)')[0]
source=source.replace("../../../maps/EntryMap/script/","../../../../maps/EntryMap/script/")
source=source.replace('run(file,seat,glyph_dump)','run(file,seat,label,prep,probe,limit)')
source=source.replace('local width,height,resolution','local changes={}\n    local width,height,resolution')
source=source.replace('self.values[method]=args',"""self.values[method]=args
                if method~='set_visible' then
                    changes[#changes+1]=self.handle..'/'..method..'/'..serial(args)
                end""")
source=source.replace("arg={lua_mifa_natural_party='yes'}","arg={lua_mifa_natural_party='yes',lua_mifa_choice_visibility=probe and 'yes' or nil}")
source+=(HERE/'replay_cases.lua').read_text('utf8')
for label,prep,probe,limit in [('G',120,False,0),('H',120,False,0),('G',0,True,12),('H',13,True,12)]:
    chunk=(f"local replay_label='{label}'; local replay_prep={prep}; local replay_probe={str(probe).lower()}; local replay_limit={limit}\n"+source).encode()
    st=lib.luaL_newstate();lib.luaL_openlibs(st)
    try:
        rc=lib.luaL_loadbufferx(st,chunk,len(chunk),b'@choice-visibility-replay',None)
        if not rc:rc=lib.lua_pcallk(st,0,0,0,0,None)
        if rc:raise RuntimeError(lib.lua_tolstring(st,-1,None).decode('utf8'))
    finally:lib.lua_close(st)
