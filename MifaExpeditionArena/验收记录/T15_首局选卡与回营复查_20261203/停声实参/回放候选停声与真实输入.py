"""Run the real project adapter and Lua SDK with native-call spies, including the delayed-voice path."""
import importlib.util
from pathlib import Path
import sys


HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
script=PROJECT/"maps/EntryMap/script"
spec=importlib.util.spec_from_file_location("run_actual_sdk",HERE/"核对SDK实参及四席调用.py")
bridge=importlib.util.module_from_spec(spec);spec.loader.exec_module(bridge)
lua=Path("D:/Program Files/y3/games/2.0/game/Package/ExternalResource/mock_mls/lua54.dll")
setup=b"""
local sound_methods={}
Class=function(name) assert(name=='Sound');return sound_methods end
New=function(name)
    assert(name=='Sound')
    return function(handle)
        local voice=setmetatable({},{__index=sound_methods})
        voice:__init(handle);return voice
    end
end
local stopped,volume={}
local player={handle='p1'}
local point={handle='pos'}
local allow3d=true
GameAPI={
    play_sound_for_player=function(p,key,loop,i,o,v)
        assert(p=='p1' and key==134299899 and not loop and i==0 and o==0 and v==48)
        return 'native2d'
    end,
    play_3d_sound_for_player=function(p,key,loc,height,a,b,ensure,loop,v)
        assert(p=='p1' and loc=='pos' and height==30 and a==0 and b==0 and ensure and not loop and v==48)
        return allow3d and 'native3d' or nil
    end,
    stop_sound=function(p,h,immediate) stopped[#stopped+1]={p,h,immediate} end,
    set_sound_volume=function(p,h,v) volume={p,h,v} end}
"""
actual=(script/"y3/object/runtime_object/sound.lua").read_bytes()
test=b"""
local class_stop=sound_methods.stop
local other=sound_methods.get_by_handle('other')
local function expect(n,handle,flag)
    local r=assert(stopped[n]);assert(r[1]=='p1' and r[2]==handle and r[3]==flag)
end
local a,path = feedback.play_native(player,134299899,nil,48,false); assert(path=='2d')
local b,path = feedback.play_native(player,134299899,point,48,false); assert(path=='3d')
allow3d=false
local c,path,r3,r2 = feedback.play_native(player,134299899,point,48,false);assert(path=='2d' and r3=='nil' and r2=='ok')
assert(a.handle=='native2d' and b.handle=='native3d' and class_stop==sound_methods.stop)
assert(rawget(a,'stop')==nil and rawget(b,'stop')==nil and rawget(c,'stop')==nil)
local original=feedback.stop_native;local observed=0
feedback.stop_native=function(...) observed=observed+1;return original(...) end
feedback.stop_voice(player,a);expect(1,'native2d',true)
feedback.stop_voice(player,b);expect(2,'native3d',true)
feedback.stop_voice(player,c);expect(3,'native2d',true)
local proxy={stop=function(_,owner,flag)assert(flag);return feedback.stop_native(owner,a) end}
feedback.stop_voice(player,proxy);expect(4,'native2d',true)
a:stop(player,false);expect(5,'native2d',true)
a:stop(player);expect(6,'native2d',true)
other:stop(player,true);expect(7,'other',false)
b:set_volume(player,0);assert(volume[1]=='p1' and volume[2]=='native3d' and volume[3]==0)
assert(observed==4 and class_stop==sound_methods.stop)
local time=1000000000
python={debug_ns_timestamp=function()return time end}
function player:get_id() return 1 end
package.loaded.mifa_feedback=feedback
local events={}
local experiment=study.new(function(event,details)events[#events+1]=details end,feedback.play_native)
local pending,route=experiment.play(player,134299899,48,'cancel-before-play')
assert(route=='study_deferred')
feedback.stop_voice(player,pending)
assert(events[#events]:find('canceled_before_native') and #stopped==7 and observed==4)
local instant,route=experiment.play(player,134299899,48,'already-playing')
assert(route=='2d')
feedback.stop_voice(player,instant);expect(8,'native2d',true)
local delayed,route=experiment.play(player,134299899,48,'stop-after-deferred')
assert(route=='study_deferred')
time=time+500000000
experiment.step(player)
feedback.stop_voice(player,delayed);expect(9,'native2d',true)
assert(observed==6 and rawget(instant,'stop')==nil and class_stop==sound_methods.stop)
return 'PASS 2D/3D/fallback, owner and handle, real deferred cancel/stop, late tracing, legacy false/omitted, volume, SDK isolation'
"""
candidate=(HERE/"候选_mifa_feedback.lua").read_bytes()
audio_study=(HERE/"候选_mifa_choice_audio_study.lua").read_bytes()
code=(setup+b"\ny3={sound=(function()\n"+actual+b"\nend)()}\nlocal feedback=(function()\n"+candidate+
      b"\nend)()\nlocal study=(function()\n"+audio_study+b"\nend)()\n"+test)
print(bridge.run_lua(lua,code))

# The test below checks scheduling, recorder fields and actual SDK argument selection, apart from audible engine output.
harness=b"""
local t,queue=0,{}
local owner={handle=1,get_id=function() return 1 end,exit_game=function()return true end}
local played,requested,completed,native_ops={},{},0,{}
local function add(delay,fn)queue[#queue+1]={at=t+delay,fn=fn}end
local function number_ns()return math.floor(t*1000000000+.5)end
python={debug_ns_timestamp=number_ns}
log={info=function(s)
    local event=s:match('event=(%w+_%w+_%w+)')
    if event=='SOUND_STOP_PLAY' then
        local seq=tonumber(s:match('seq=(%d+)'));assert(not played[seq])
        played[seq]={arm=s:match(' arm=(%S+)'),time=t,fade=tonumber(s:match('fade_out=(%S+)'))}
    elseif event=='SOUND_STOP_REQUEST' then
        local seq=tonumber(s:match('seq=(%d+)'));assert(played[seq] and not requested[seq]);requested[seq]=t
    elseif event=='SOUND_STOP_END' then assert(s:find('pass=1 failures=0 windows=20'));completed=completed+1 end
end}
y3={ctimer={wait=add},player={with_local=function(fn)fn(owner)end}}
local sound_methods={}
Class=function()return sound_methods end
New=function()return function(h)local s=setmetatable({},{__index=sound_methods});s:__init(h);return s end end
GameAPI={get_battle_bgm_state=function()return true end,get_battle_volume=function()return 100 end,
    play_sound_for_player=function(p,key,loop,i,o,v)
        assert(p==1 and key==134299899 and not loop and i==0 and v==48);return #played+1
    end,
    stop_sound=function(p,h,flag)assert(p==1 and native_ops[h]==nil);native_ops[h]=flag and 'true' or 'false' end}
"""
probe=(HERE/"mifa_sound_stop_probe.lua").read_bytes()
checks=b"""
probe.start(string.rep('a',32))
while #queue>0 do
    table.sort(queue,function(a,b)return a.at<b.at end)
    local item=table.remove(queue,1);t=item.at;item.fn()
end
assert(completed==1 and #played==20 and #requested==20)
local counts={}
for seq,call in ipairs(played) do
    assert(math.abs(requested[seq]-call.time-.55)<1e-8)
    assert(call.fade==(seq<=12 and 0 or .8))
    local key=('%g/%s'):format(call.fade,call.arm);counts[key]=(counts[key] or 0)+1
    if call.arm=='natural' then assert(not native_ops[seq])
    else assert(native_ops[seq]==(call.arm=='direct_true' and 'true' or 'false')) end
end
for _,arm in ipairs{'direct_true','direct_false','sdk_true','natural'} do
    assert(counts['0/'..arm]==3 and counts['0.8/'..arm]==2)
end
return 'PASS 20 scheduled plays, 20 request markers, 12 original and 8 fade calibration, 15 actual stop calls'
"""
print(bridge.run_lua(lua,harness+b"\ny3.sound=(function()\n"+actual+b"\nend)()\nlocal probe=(function()\n"+probe+b"\nend)()\n"+checks))
