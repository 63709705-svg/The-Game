local feedback=assert(loadfile(assert(os.getenv('MIFA_VORTEX_VIEW'))))()
arg={lua_mifa_capture='yes'}
local calls={}
local owner={handle=19,get_id=function()return 1 end}
y3={player={with_local=function(fn)fn(owner)end},sound={get_by_handle=function(h)return {handle=h}end}}
local special=134299896
GameAPI={
    play_3d_sound_for_player=function(p,key,point,height,fadein,fadeout,ensure,loop,volume)
        assert(p==19 and point==23 and fadein==0 and fadeout==0)
        assert(ensure==(key~=special) and loop==(key==special))
        calls[#calls+1]='play'..key
        return key
    end,
    set_sound_volume=function(p,h,volume)
        assert(p==19 and h==special and volume==0)
        calls[#calls+1]='mute'
    end,
    stop_sound=function(p,h,immediate)
        assert(p==19 and immediate)
        if h==special then assert(calls[#calls]=='mute') end
        calls[#calls+1]='stop'..h
    end,
}
local p={handle=23}
local api=feedback.new{record=function()end}
api.loop_start('r1.field',p,1)
assert(api.inspect().loops==1)
api.cue('barrage',p,1,'r1.boss')
assert(api.inspect().loops==0)
assert(table.concat(calls,' ')==('play%d mute stop%d play134299890'):format(special,special))
api.clear('round_ended')
assert(api.inspect().active==0 and api.inspect().demands==0)
calls={}
api=feedback.new{record=function()end}
api.loop_start('r2.field',p,1)
api.loop_end('r2.field','expired')
assert(table.concat(calls,' ')==('play%d mute stop%d'):format(special,special))
assert(api.inspect().active==0 and api.inspect().demands==0)
api.loop_start('r2.again',p,1)
api.clear('reset')
assert(calls[#calls-1]=='mute' and calls[#calls]=='stop'..special)
assert(api.inspect().active==0 and api.inspect().demands==0)
print('Vortex alone opts out of guaranteed 3D playback. Priority, expiry and reset all muted the matching handle before immediate retirement. Barrage retained its original 3D route.')
