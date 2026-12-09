-- Actual map class, particle, performance wrapper and rescue view. Only GameAPI
-- is simulated: delete_sfx intentionally leaves sfx_is_exist true during fade.
local classes=require 'y3.tools.class'
Class,New,Delete=classes.declare,classes.new,classes.delete
local function noop() end
local from_native,to_native
y3={const={SfxRotateType={}},py_converter={
    register_py_to_lua=function(_,f) from_native=f end,
    register_lua_to_py=function(_,f) to_native=f end,
},timer={loop=function() return {remove=noop} end},
    player={with_local=function(f) f() end},ui={get_window_width=function() return 0 end,
                                               get_window_height=function() return 0 end}}
local native={}
local next_handle,probes,deletions=nil,0,0
local function create()
    if next_handle~=nil then native[next_handle]={live=true,deletes=0} end
    return next_handle
end
GameAPI={create_sfx_on_point=create,create_sfx_on_unit_new=create,add_sfx_to_camera_with_return=create,
    sfx_is_exist=function(h)
        assert(h~=nil); probes=probes+1
        return native[h].live
    end,
    delete_sfx=function(h,immediate,read_default)
        local target=native[h]
        assert(target.live and target.deletes==0 and immediate==nil and read_default==true)
        target.deletes=target.deletes+1; deletions=deletions+1
    end}
local Particle=require 'y3.object.runtime_object.particle'
y3.particle=Particle
local point={type='point',handle=1}
local unit={type='unit',handle=2,get_point=function() return point end}
local function at_point(h) next_handle=h; return Particle.create{type=11,target=point} end
local function remove(effect,removed,observed)
    local actual,exists=effect:remove()
    assert(actual==removed and exists==observed)
    assert(not classes.isValid(effect))
end

local handle={}
local original=at_point(handle)
local alias=from_native(handle)
assert(alias~=original and to_native(alias)==handle)
remove(original,true,true)
remove(original,false,nil)
Delete(original)
assert(original:get_handle()==handle and native[handle].live)
remove(alias,false,nil)
local late_alias=Particle.get_by_handle(handle)
remove(late_alias,false,nil)
assert(probes==1 and deletions==1)

local expired=at_point(51)
native[51].live=false
remove(expired,false,false)
remove(expired,false,nil)
remove(at_point(nil),false,nil)
assert(probes==2 and deletions==1)

-- Each factory announces a new generation even if the engine reuses an ID.
-- Keep an old wrapper alive and try it both before and after the replacement.
local stale=at_point(52)
next_handle=52
local replacement=Particle.create{type=11,target=unit}
local replaced_alias=from_native(52)
remove(stale,false,nil)
assert(probes==2 and native[52].deletes==0)
local newest=Particle.create_screen{type=11,time=1}
remove(replacement,false,nil)
remove(replaced_alias,false,nil)
local live_alias=from_native(52)
Delete(live_alias)
assert(not classes.isValid(live_alias) and native[52].deletes==1)
remove(newest,false,nil)
assert(probes==3 and deletions==2)

-- The registry does not own fire-and-forget effects or pin numeric IDs.
local weak=setmetatable({}, {__mode='v'})
do
    local timed=at_point(53)
    weak[1],weak[2]=timed,timed._release_state
end
collectgarbage('collect'); collectgarbage('collect')
assert(weak[1]==nil and weak[2]==nil and native[53].live and native[53].deletes==0)

-- A stale wrapper cannot remove its replacement from the opt-in particle count.
python={debug_ns_timestamp=function() return 0 end}
local original_create,original_remove=Particle.create,Particle.remove
local sample,phase
local counts={}
y3.timer.loop=function(_,callback) sample=callback; return {remove=noop} end
local function empty() return {} end
local stop=require('mifa_perf_check').start({
    record=function(kind,detail)
        if kind=='PERF_OBJECTS' then counts[#counts+1]=tonumber(detail:match(' particles=(%d+)')) end
    end,
    training={phase=function() return phase end},tick=function() return 1 end,
    combat={projectiles=empty},area={instances=empty},
    enemies={targets=empty,ranged_counts=function() return 0,0 end},
})
local measured=at_point(54)
native[54].live=false
remove(measured,false,false)
remove(at_point(55),true,true)
local old_measured=at_point(59)
local new_measured=at_point(59)
remove(old_measured,false,nil)
phase='first'; sample()
remove(new_measured,true,true)
phase='second'; sample()
stop()
assert(counts[1]==1 and counts[2]==0 and #counts==2)
assert(Particle.create==original_create and Particle.remove==original_remove)

-- Exercise revival's finite TTL, age cleanup, replacement and reset.
local tick=0
local rescue=require('mifa_rescue_view').new({fx=11,tick=function() return tick end})
local hero={id=1,unit=unit}
next_handle=56; rescue.revived(hero)
native[56].live=false; tick=20
rescue.update({}); rescue.reset()
assert(native[56].deletes==0)
next_handle=57; rescue.revived(hero)
next_handle=58; rescue.revived(hero)
rescue.reset(); rescue.reset()
assert(native[57].deletes==1 and native[58].deletes==1)
assert(probes==11 and deletions==6)
print('PASS Particle release: real Delete, expiry, absent handle, delayed aliases, handle reuse, GC, perf forwarding and census, rescue age/replace/reset')
