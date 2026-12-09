-- Execute the very same checks as -Solo -CheckCombat. The SDK methods below are
-- loaded verbatim from Y3; only its handle and engine registrations are replaced.
local room=assert(loadfile('playtest_assets/test_crawler_hitbox_offline.lua'))('fixtures_only')
local f,party,mobs,_,ai=room(110,70)
local c,w,hero=f.c,f.world,party[1]
local function noop() end
local sdk_env=setmetatable({
    Class=function(name) assert(name=='Unit');return {} end,
    Extends=noop,New=function(name) assert(name=='Ref');return function() return {} end end,
    y3={py_converter={register_py_to_lua=noop,register_lua_to_py=noop},helper={tonumber=tonumber}},
},{__index=_G})
local sdk=assert(loadfile('maps/EntryMap/script/y3/object/editable_object/unit.lua','t',sdk_env))()
local handle={sx=1,sy=1,sz=1,unit_scale=1,model_scalar=1,navigation=70}
-- This adapter covers only the two observed uniform commands. No rule is assumed for mixed axes.
function handle:api_set_unit_scale(x,y,z)
    assert(x==y and y==z)
    self.sx,self.sy,self.sz=x,y,z
    self.navigation=70*x
end
function handle:api_get_x_scale() return self.sx end
function handle:api_get_y_scale() return self.sy end
function handle:api_get_z_scale() return self.sz end
function handle:api_set_scale(scale)
    self.unit_scale=scale
    self.navigation=70*scale
end
function handle:api_get_scale() error('unavailable on this native creature') end
function handle:api_get_model_scale() return self.model_scalar end
function handle:api_get_unit_collision_radius() return self.navigation end
local u=hero.unit
u.handle=handle
u.set_scale,u.set_unit_scale=sdk.set_scale,sdk.set_unit_scale
u.get_scale,u.get_collision_radius=sdk.get_scale,sdk.get_collision_radius
function u:set_point(p) self.p=p end
for _,mob in ipairs(mobs) do c.remove(mob,'fixture') end
for seat=2,4 do c.remove(party[seat],'fixture') end
ai.set_ai(false)
c.set_autocast(false)
local growth=require('mifa_progression').new(w,c,{pace='tuned'})
w.on_enemy_death=growth.on_enemy_death
local cases=0
require('mifa_geometry_check').run{
    combat=c,enemies=ai,growth=growth,hero=hero,point=w.point,
    wait=function(n)
        for _=1,n do
            f.t=f.t+1
            ai.step(f.t);c.step();growth.step(true)
        end
    end,
    record=function(name,detail) print(name..' '..detail) end,
    check=function(name,ok,detail)
        assert(ok,name..' '..detail)
        cases=cases+1
    end,
}
assert(cases==27 and handle.sx==1 and handle.sy==1 and handle.sz==1 and u:get_scale()==1)
-- Only CH_002's configured crawler hit radius changes here. Both roles use the same SDK navigation radius.
for _,distance in ipairs({97.49,97.5,97.51}) do
    local _,actors,_,advance=room(distance,50)
    advance(15)
    local normal,small=actors[1],actors[2]
    assert(normal.role_id=='CH_001' and small.role_id=='CH_002')
    assert(normal.unit:get_hp()==94 and small.unit:get_hp()==(distance<=97.5 and 94 or 100))
    print(('GEOMETRY_ROLE distance=%.2f navigation=50 ch001_reach=110 ch001_hp=%g ch002_reach=97.5 ch002_hp=%g')
        :format(distance,normal.unit:get_hp(),small.unit:get_hp()))
end
print(('SYNC05_GEOMETRY PASS cases=%d spell=SP_003 role=CH_001 original=1 reduced=0.60 restored=1'):format(cases))
