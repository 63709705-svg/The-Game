"""Exercise the isolated native Lua driver against a deterministic four-seat callback replay."""
import ctypes as ct
from pathlib import Path
import ast

HERE=Path(__file__).resolve().parent
for path in HERE.glob('*.py'):ast.parse(path.read_text('utf8'))
lib=ct.CDLL(r'D:\Program Files\y3\games\2.0\game\Package\ExternalResource\mock_mls\lua54.dll')
p,s=ct.c_void_p,ct.c_char_p
for name,typ,args in [('luaL_newstate',p,[]),('luaL_openlibs',None,[p]),('lua_close',None,[p]),
    ('luaL_loadbufferx',ct.c_int,[p,s,ct.c_size_t,s,s]),('lua_pcallk',ct.c_int,[p,ct.c_int,ct.c_int,ct.c_int,ct.c_ssize_t,p]),('lua_tolstring',s,[p,ct.c_int,p])]:
    f=getattr(lib,name);f.restype=typ;f.argtypes=args
def run(chunk):
    st=lib.luaL_newstate();lib.luaL_openlibs(st)
    try:
        b=chunk.encode('utf8')
        rc=lib.luaL_loadbufferx(st,b,len(b),b'@early-tracy-replay',None)
        if not rc:rc=lib.lua_pcallk(st,0,0,0,0,None)
        if rc:raise ValueError(lib.lua_tolstring(st,-1,None).decode('utf8'))
    finally:lib.lua_close(st)
for f in ['mifa_early_tracy_check.lua','mifa_natural_party_check.lua']:
    run("assert(load([=====["+(HERE/f).read_text('utf8')+"]=====]))")
driver=(HERE/'mifa_early_tracy_check.lua').read_text('utf8')
run("""local diag=assert(load([=====["""+driver+"""]=====]))()
local rid=string.rep('a',32)
script_path='test/?'
for _,case in ipairs({'ok','no_handshake','capture_timeout','enable_error','disable_error'}) do
    for seat=1,4 do
        local tick,q,side,callback,toggles,profile,seen=0,2000000000,{},nil,{},false,{}
        python={debug_ns_timestamp=function() q=q+100;return q end}
        io.open=function(path,mode)
            assert(mode=='rb' and path:find(rid,1,true))
            local name=path:match('early_tracy_(%a+).txt$')
            if side[name] then return {read=function()return 'run='..rid..' stage='..name..' seat=1\\n'end,close=function()end} end
        end
        local owner=function(n) return {get_id=function()return n end} end
        y3={player={with_local=function(f)f(owner(seat))end},sync={
            onSync=function(_,f)callback=f end,send=function(ch,data)assert(seat==1);callback(data,owner(1))end}}
        enable_lua_profile=function(value)
            toggles[#toggles+1]=value
            if value and case=='enable_error' or not value and case=='disable_error' then error('expected toggle failure') end
            profile=value
        end
        local records={}
        local ctl=diag.new({run=rid,expected_players=4,record=function(tag,detail)
            records[#records+1]={tag,detail};if tag=='EARLY_TRACY_PROFILE' then seen[detail:match('stage=(%a+_?%a*)')]=true end end})
        local function wait()
            tick=tick+1;q=q+50000000
            if seat==1 then
                if tick==3 then side.armed=true end
                if tick==14 and case~='no_handshake' then side.connected=true end
            elseif tick==18 then callback({run=rid,stage='ready',ok=case~='enable_error' and case~='no_handshake'},owner(1)) end
        end
        local ok=pcall(ctl.prepare,wait)
        if case=='enable_error' or case=='no_handshake' then
            assert(not ok)
            if seat==1 then assert(seen.enable_return and (case=='enable_error' or seen.disable_return)) end
        else
            assert(ok)
            for n=1,4500 do
                wait()
                if n==200 then ctl.anchor('CHOICE_OPEN') end
                if n==3040 and case~='capture_timeout' then side.complete=true end
                if seat>1 and n==3045 then callback({run=rid,stage='done',ok=case=='ok'},owner(1)) end
                ctl.poll()
            end
            local accepted,done=pcall(ctl.finished)
            assert(case=='ok' and accepted and done or case~='ok' and not accepted)
            if seat==1 then assert(#toggles==2 and toggles[1] and not toggles[2] and seen.connected and seen.disable_return)
            else assert(#records==0 and #toggles==0) end
        end
    end
end""")
print('Local Lua 5.4 replay: four seat roles, handshake gate, 160-second capture, enable/disable errors and timeout verified.')
