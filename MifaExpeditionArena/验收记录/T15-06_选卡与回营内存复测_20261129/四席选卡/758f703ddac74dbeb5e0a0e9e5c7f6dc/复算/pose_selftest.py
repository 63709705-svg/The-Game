import ctypes as C,os,sys
from pathlib import Path
here=Path(__file__).resolve().parent
sources=here.parent/'choice_sources'
flat=sources.is_dir()
if not flat:sources=here/'staged/maps/EntryMap/script'
os.chdir(sources)
lua=C.CDLL(sys.argv[1])
def fn(n,rt,*args):
    f=getattr(lua,n);f.argtypes=args;f.restype=rt;return f
P=C.c_void_p;I=C.c_int;S=C.c_char_p
new=fn('luaL_newstate',P);close=fn('lua_close',None,P);libs=fn('luaL_openlibs',None,P)
load=fn('luaL_loadfilex',I,P,S,S);run=fn('lua_pcallk',I,P,I,I,I,C.c_ssize_t,P);top=fn('lua_settop',None,P,I)
buffer=fn('luaL_loadbufferx',I,P,S,C.c_size_t,S,S)
msg=fn('lua_tolstring',S,P,I,P)
L=new();libs(L)
try:
 for f in ('mifa_arena.lua','mifa_natural_party_check.lua','mifa_choice_pose_study.lua','y3/tools/collector.lua'):
    if load(L,os.fsencode(Path(f).name if flat else f),None):raise ValueError(msg(L,-1,None))
    top(L,0)
 script=(here/'pose_selftest.lua').read_bytes()
 if buffer(L,script,len(script),b'@pose_selftest.lua',None) or run(L,0,0,0,0,None):raise ValueError(msg(L,-1,None))
finally:close(L)

