"""Run the reference-counted fixture harness using the project's local Lua 5.4 library."""
import ctypes as C
import os,sys
from pathlib import Path
here=Path(__file__).resolve().parent
snap=here.parent/'来源快照'
os.chdir(snap if snap.is_dir() else here)
lib=C.CDLL(sys.argv[1]);P=C.c_void_p
lib.luaL_newstate.restype=P
lib.luaL_openlibs.argtypes=[P]
lib.luaL_loadbufferx.argtypes=[P,C.c_char_p,C.c_size_t,C.c_char_p,C.c_char_p]
lib.lua_pcallk.argtypes=[P,C.c_int,C.c_int,C.c_int,C.c_ssize_t,P]
lib.lua_tolstring.argtypes=[P,C.c_int,P];lib.lua_tolstring.restype=C.c_char_p
lib.lua_close.argtypes=[P]
L=lib.luaL_newstate();lib.luaL_openlibs(L)
try:
    script=(here/'batch_selftest.lua').read_bytes()
    status=lib.luaL_loadbufferx(L,script,len(script),b'@batch_selftest.lua',None) or lib.lua_pcallk(L,0,0,0,0,None)
    if status:raise RuntimeError(lib.lua_tolstring(L,-1,None).decode('utf-8','replace'))
finally:lib.lua_close(L)
