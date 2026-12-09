-- Exercise the regular growth HUD entry points without creating native particles or UI.
local View=require 'mifa_growth_view'
local tick,elapsed,local_ui=0,0,false
local effects,births,retirements={},{},{}
local missing_handle=false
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
    get_window_height=function() return 720 end},point={get_by_handle=function(p) return p end},
    py_converter={register_py_to_lua=noop,register_lua_to_py=noop}}
local classes=require 'y3.tools.class'
Class,New,Delete=classes.declare,classes.new,classes.delete
y3.particle=require 'y3.object.runtime_object.particle'
GameAPI={get_ui_resolution_y=function() return 720 end,set_ui_comp_swallow=noop,
    api_world_pos_to_camera_pos_2d=function(p) return p end,
    sfx_is_exist=function(h)
        assert(not local_ui and not h.removed)
        h.queries=h.queries+1
        return elapsed<h.expires
    end,
    create_sfx_on_point=function(_,_,_,_,_,time,immediate)
        assert(not local_ui and time==1.1 and immediate)
        local handle={queries=0,expires=elapsed+time,removed=false}
        effects[#effects+1]=handle
        if not missing_handle then return handle end
    end,
    delete_sfx=function(handle,immediate,system_default)
        assert(not local_ui and not handle.removed and elapsed<handle.expires,'invalid native removal')
        assert(immediate==nil and system_default==true)
        handle.removed=true
    end}
local function point(x,y)
    local p={get_x=function() return x end,get_y=function() return y end}
    p.handle=p
    return p
end
local context={tick=function() return tick end,point=point,
    record=function(event,detail)
        assert(not local_ui)
        if event=='PICKUP_FX_BORN' then births[#births+1]=detail
        else assert(event=='PICKUP_FX_RETIRE'); retirements[#retirements+1]=detail end
    end}
local scene=View.new(context)
local state={round=1,level=1,xp=4,threshold=100}
local function award(id)
    local shard={id=id,x=100,y=80,amount=4}
    scene.drop(shard); scene.pickup(shard,1,state); scene.step(tick)
    return effects[#effects]
end

local expired=award('a')
scene.set_paused(true); elapsed=1.5; scene.set_paused(false)
tick,elapsed=20,2.5; scene.step(tick); scene.step(tick); scene.reset()
assert(expired.queries==2 and not expired.removed and label_removals==1)
assert(births[1]:find('born_handle=1 born_live=1',1,true))
assert(retirements[1]:find('reason=age native_exists=0 removed=0 born_handle=1 born_live=1 retire_handle=1',1,true))

local live=award('b')
tick,elapsed=40,3.5; scene.step(tick); scene.reset()
assert(live.queries==2 and live.removed and label_removals==2)
assert(retirements[2]:find('reason=age native_exists=1 removed=1',1,true))

local early=award('c')
elapsed=3.7; scene.reset(); scene.reset()
assert(early.queries==2 and early.removed and label_removals==3)
assert(retirements[3]:find('reason=reset native_exists=1 removed=1',1,true))

local already_ended=award('d')
elapsed=5.2; scene.reset(); scene.reset(); scene.step(tick)
assert(already_ended.queries==2 and not already_ended.removed and label_removals==4)
assert(retirements[4]:find('reason=reset native_exists=0 removed=0',1,true) and #retirements==4)

missing_handle=true
local missing=award('e'); scene.reset(); scene.reset()
assert(missing.queries==0 and not missing.removed and label_removals==5)
assert(births[5]:find('born_handle=0 born_live=0',1,true))
assert(retirements[5]:find('native_exists=0 removed=0 born_handle=0 born_live=0 retire_handle=0',1,true))

-- The potion stays at its world point. Each viewer projects it again as the camera moves.
function widgets:is_visible() return not rawget(self,'removed') end
function widgets:set_absolute_pos(x,y) self.x,self.y=x,y end
function widgets:get_absolute_x() return self.x end
function widgets:get_absolute_y() return self.y end
local camera_x=0
GameAPI.api_world_pos_to_camera_pos_2d=function(p) return point(p:get_x()-camera_x,p:get_y()) end
local bottle={id='camera_potion',x=160,y=80}
scene.reset(state)
scene.drop_potion(bottle)
scene.step(60)
local visible,x=scene.inspect_orb(bottle.id)
assert(visible and x==160)
camera_x=48;scene.step(62)
visible,x=scene.inspect_orb(bottle.id)
assert(visible and x==112)
camera_x=400;scene.step(64)
assert(not scene.inspect_orb(bottle.id))
camera_x=0;scene.step(66)
assert(scene.inspect_orb(bottle.id))
scene.remove(bottle)
assert(not scene.inspect_orb(bottle.id))
print('PASS potion marker follows the local camera projection, hides offscreen, reappears on return and disappears after removal.')

missing_handle=false; arg.lua_mifa_pickup_fx_audit=nil
scene=View.new(context)
local ordinary=award('f'); assert(ordinary.queries==0)
scene.reset(); assert(ordinary.queries==1 and ordinary.removed and #births==5 and #retirements==5)
print('PASS pickup FX: live to expired, live to removed, reset, repeated cleanup, missing handle, local labels, audit-off query count')
