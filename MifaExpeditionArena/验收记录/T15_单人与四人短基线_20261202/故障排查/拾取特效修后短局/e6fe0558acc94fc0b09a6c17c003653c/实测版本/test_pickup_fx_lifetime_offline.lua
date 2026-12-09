-- Exercise the regular growth HUD entry points without creating native particles or UI.
local View=require 'mifa_growth_view'
local tick,elapsed,local_ui=0,0,false
local effects,retirements={},{}
local label_removals=0
local function noop() end
local widgets={}
function widgets:create_child()
    return setmetatable({}, {__index=function(_,key) return widgets[key] or noop end})
end
function widgets:set_text(text) self.text=text end
function widgets:remove()
    assert(local_ui and not rawget(self,'removed'))
    self.removed=true
    if self.text=='+4 经验' then label_removals=label_removals+1 end
end
local viewer={handle=1}
arg={lua_mifa_pickup_fx_audit='yes'}
y3={player={with_local=function(callback)
    assert(not local_ui)
    local_ui=true; callback(viewer); local_ui=false
end},ui={get_ui=function() return widgets end,get_window_width=function() return 1280 end,
    get_window_height=function() return 720 end},point={get_by_handle=function(p) return p end},particle={}}
GameAPI={get_ui_resolution_y=function() return 720 end,set_ui_comp_swallow=noop,
    api_world_pos_to_camera_pos_2d=function(p) return p end,
    sfx_is_exist=function(h)
        assert(not local_ui and not h.removed)
        h.queries=h.queries+1
        return elapsed<h.expires
    end}
function y3.particle.create(config)
    assert(not local_ui and config.time==1.1)
    local handle={queries=0,expires=elapsed+config.time,removed=false}
    local effect={get_handle=function() return handle end}
    function effect:remove()
        assert(not local_ui and not handle.removed and elapsed<handle.expires,'invalid native removal')
        handle.removed=true
    end
    effects[#effects+1]=handle
    return effect
end
local function point(x,y)
    local p={get_x=function() return x end,get_y=function() return y end}
    p.handle=p
    return p
end
local scene=View.new{tick=function() return tick end,point=point,
    record=function(event,detail)
        assert(not local_ui and event=='PICKUP_FX_RETIRE')
        retirements[#retirements+1]=detail
    end}
local state={round=1,level=1,xp=4,threshold=100}
local function award(id)
    local shard={id=id,x=100,y=80,amount=4}
    scene.drop(shard); scene.pickup(shard,1,state); scene.step(tick)
    return effects[#effects]
end

local expired=award('a')
scene.set_paused(true); elapsed=1.5; scene.set_paused(false)
tick,elapsed=20,2.5; scene.step(tick); scene.step(tick); scene.reset()
assert(expired.queries==1 and not expired.removed and label_removals==1)
assert(retirements[1]:find('reason=age native_exists=0 removed=0',1,true))

local live=award('b')
tick,elapsed=40,3.5; scene.step(tick); scene.reset()
assert(live.queries==1 and live.removed and label_removals==2)
assert(retirements[2]:find('reason=age native_exists=1 removed=1',1,true))

local early=award('c')
elapsed=3.7; scene.reset(); scene.reset()
assert(early.queries==1 and early.removed and label_removals==3)
assert(retirements[3]:find('reason=reset native_exists=1 removed=1',1,true))

local already_ended=award('d')
elapsed=5.2; scene.reset(); scene.reset(); scene.step(tick)
assert(already_ended.queries==1 and not already_ended.removed and label_removals==4)
assert(retirements[4]:find('reason=reset native_exists=0 removed=0',1,true) and #retirements==4)
print('PASS pickup FX: age/live, age/expired, reset/live, reset/expired, repeated cleanup, local labels')
