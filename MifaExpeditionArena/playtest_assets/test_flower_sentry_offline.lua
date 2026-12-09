-- EN_012 takes one ranged slot; use real director, enemy AI, ticketed projectiles and shared XP.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Enemy=require 'mifa_enemy'
local Expedition=require 'mifa_expedition'
local Progression=require 'mifa_progression'
local function noop() end
arg.lua_mifa_legacy_enemy_models='yes'
GameAPI={get_random_int=function(_,hi) return hi end}
y3.player.get_by_id=function(id) assert(id==31);return {} end
y3.game.set_object_color=noop
local function nav_point(x,y)
    local p=point(x,y)
    function p:get_angle_with(q) return math.deg(math.atan(q:get_y()-y,q:get_x()-x)) end
    return p
end
local function room(natural,progression_options)
    local f=fixture(false,4000,{{x=0,y=250,radius=75}})
    local c,w=f.c,f.world
    c.set_autocast(false)
    w.point=nav_point
    w.layout.regions={spawn={x=3400,y=3400,radius=20}}
    w.layout.road_distance=function() return 900 end
    w.layout.enemy_spawn_points={{id='north',x=0,y=0},{id='east',x=900,y=0},{id='west',x=-900,y=0}}
    w.heroes,w.alive,w.targetable,w.register_enemy,w.melee=c.heroes,c.alive,c.targetable,c.register_enemy,c.melee
    w.open_ranged,w.close_ranged,w.ranged=c.open_ranged,c.close_ranged,c.ranged
    local serial=100
    y3.unit={create_unit=function(_,_,p)
        local u=unit(p:get_x(),p:get_y())
        serial=serial+1
        u.id,u.p,u.orders=serial,p,0
        function u:get_id() return self.id end
        function u:replace_model(model) self.model=model end
        function u:get_model() return self.model end
        function u:add_state(state) self.flags[state]=true end
        function u:move_to_pos(dest) self.orders=self.orders+1;self.dest=dest end
        function u:stop() self.dest=nil end
        u.get_collision_radius=function() return 50 end
        u.play_animation,u.stop_animation,u.set_animation_speed,u.set_facing=noop,noop,noop,noop
        u.set_name,u.set_blood_bar_type,u.set_name_show_type,u.set_alert_range,u.set_reward_exp=noop,noop,noop,noop,noop
        return u
    end}
    local positions={{761,0},{0,500},{-760,0},{100,50}}
    local h={}
    for seat,pos in ipairs(positions) do
        h[seat]=f:hero(seat,table.unpack(pos))
        if natural then h[seat].unit.p=point(2000,seat*200) end
    end
    if natural then w.expedition=Expedition.new(w,c) end
    local ai=Enemy.new(w)
    local growth=Progression.new(w,c,progression_options or {})
    w.on_enemy_death=growth.on_enemy_death
    local function until_tick(t)
        while f.t<t do f.t=f.t+1;ai.step(f.t);c.step() end
    end
    return f,h,ai,growth,until_tick
end

if ...=='fixtures_only' then return room end
local f,h,ai,growth,until_tick=room(false)
ai.set_spawning(false)
assert(f.c.set_ghost(h[4],true))
local sentry=assert(ai.spawn(0,0,{kind='EN_012',fixture=true}))
assert(sentry.unit:get_hp()==40 and sentry.unit:has_state('禁止移动'))
local second,why=ai.spawn(500,0,{kind='EN_012',fixture=true})
assert(not second and why=='sentry_cap')
until_tick(5)
assert(ai.target(sentry)==h[3] and #f:records('SPIT_WARN')==1)
until_tick(55)
assert(#f:records('SPIT_FIRE')==1 and #f:records('SPIT_END')==1)
assert(h[1].unit:get_hp()==100 and h[2].unit:get_hp()==100 and h[3].unit:get_hp()==92 and h[4].unit:get_hp()==100)
print('MEASURE P1 761 cm / P2 behind rock / P3 visible at 760 cm / P4 ghost: HP 100/100/92/100')

h[3].unit.p=point(0,580)
h[1].unit.p=point(-450,0)
until_tick(70)
assert(ai.target(sentry)==h[1] and #f:records('SPIT_WARN')==2)
h[1].unit.p=point(-761,0)
until_tick(140)
assert(not ai.target(sentry) and #f:records('SPIT_FIRE')==1)
assert(f:records('SPIT_WARN_CANCEL')[1].reason=='out_of_sight')
h[2].unit.p=point(0,-760)
until_tick(195)
assert(ai.target(sentry)==h[2] and h[2].unit:get_hp()==92 and #f:records('SPIT_FIRE')==2)
h[2].unit.p=point(0,850)
until_tick(290)
assert(not ai.target(sentry) and #f:records('SPIT_WARN')==3)
assert(sentry.unit.orders==0 and sentry.unit.p:get_x()==0 and sentry.unit.p:get_y()==0)
print('PASS retargeted to P2 for 8 damage; moving outside the radius cancelled a pending shot; no chase or blind fire')

ai.set_ai(false)
h[1].unit.p=point(20,0)
for _=1,4 do
    assert(f.c.cast(h[1],sentry))
    until_tick(f.t+1)
end
assert(sentry.death_recorded and #f:records('XP_ORB_DROP')==1 and sentry.xp_orb_id)
assert(not growth.on_enemy_death(sentry,0,0))
until_tick(f.t+1)
assert(growth.try_pickup(sentry.xp_orb_id,1))
for _=1,10 do f.t=f.t+1;growth.step() end
assert(growth.state().total==6 and #f:records('XP_TEAM')==1)
assert(not growth.try_pickup(sentry.xp_orb_id,2))
print('PASS four 10-damage hits killed one sentry, 1 shard, shared XP 6, duplicate death/collection rejected')

-- Reset with a live projectile. Its ticket, marker and possible future damage belong to this round only.
local fresh=assert(ai.spawn(0,0,{kind='EN_012',fixture=true}))
h[1].unit.p=point(-500,0)
ai.set_ai(true)
until_tick(f.t+25)
local warnings,shots=ai.ranged_counts()
assert(warnings==0 and shots==1 and fresh.unit.orders==0)
ai.reset()
warnings,shots=ai.ranged_counts()
assert(warnings==0 and shots==0 and #ai.visible_lanes()==0)
ai.set_spawning(false)
local hp=h[1].unit:get_hp()
until_tick(f.t+60)
assert(h[1].unit:get_hp()==hp)

f,h,ai=room(true)
ai.set_ai(false)
f.t=2400;ai.step(f.t)
assert(f.world.expedition.state().last.kind=='EN_005')
f.t=4800;ai.step(f.t)
local first=f.world.expedition.state().last
assert(first.kind=='EN_012' and first.sentry_alive==0 and first.result=='ok')
for t=4801,4960 do f.t=t;ai.step(t) end
local flowers,mobiles=0,0
for _,a in ipairs(ai.targets()) do
    if a.kind=='EN_012' then flowers=flowers+1 elseif a.kind=='EN_005' then mobiles=mobiles+1 end
end
assert(flowers==1 and mobiles>=2)
for _,r in ipairs(f:records('EXPEDITION_SPAWN')) do
    if r.selected=='EN_012' and r.result=='ok' then assert(r.sentry_alive=='0' and r.stage=='3') end
    if r.selected~='EN_001' then assert(tonumber(r.ranged_alive)<tonumber(r.ranged_cap)) end
end
print('PASS stage 2 still spawns EN_005; stage 3 substitutes a single EN_012 within ranged capacity; reset cleared live projectile')
