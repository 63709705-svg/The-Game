-- Run from the project root with Lua 5.4. Native objects are simulated at the SDK boundary.
package.path='maps/EntryMap/script/?.lua;'..package.path
arg=arg or {}
local Build=require 'mifa_spell_build'
local Combat=require 'mifa_combat'
local Progression=require 'mifa_progression'
local function noop() end
local function yes() return true end
local function no() return false end
local function point(x,y)
    local p={get_x=function()return x end,get_y=function()return y end}
    p.handle=p
    function p:get_point_offset_vector()return point(x+100,y)end
    return p
end
local function unit(x,y)
    local u={p=point(x,y),hp=100,alive=true}
    u.event=function()return {remove=noop}end
    u.is_exist,u.is_moving,u.can_walk_to,u.has_state=yes,no,yes,no
    u.get_facing=function()return 0 end
    u.get_attr=function()return 100 end
    u.set_attr,u.stop=noop,noop
    function u:remove() self.alive=false end
    function u:is_alive()return self.alive end
    function u:get_point()return self.p end
    function u:get_hp()return self.hp end
    function u:set_hp(v)self.hp=v end
    return u
end
y3={game={event=noop},particle={create=function()
    return {remove=noop,set_point=noop,set_animation_speed=noop}
end}}
local tick,round,serial=0,1,0
local volleys,splits=0,0
local world={expanded_spells=true,tick=function()return tick end,round=function()return round end,
    point=point,fx=1,layout={contains=yes,obstacles={}},record=function(kind,text)
        if kind=='CARDINAL_VOLLEY' and text:find('source=1 ') and text:find('volley=1 ') then volleys=volleys+1 end
        if kind=='ORB_SPLIT' then splits=splits+1 end
    end}
local combat=Combat.new(world)
local player={is_alive=yes}
local function hero(id,x,y)return combat.register_hero({id=id,player=player,unit=unit(x,y)})end
local h=hero(1,0,0)
local p2=hero(2,-2000,1800)
local xp=Progression.new(world,combat,{pace='tuned'})
local function draw_level()
    local current=xp.state().level
    while xp.state().level==current do
        serial=serial+1
        local drop=assert(xp.on_enemy_death({id=30+serial,kind='EN_005',team='enemy',round=1,life=1,death_recorded=true},0,0))
        tick=tick+1
        assert(xp.try_pickup(drop.id,1))
        for _=1,8 do tick=tick+1;xp.step() end
    end
end
local submit_level=dofile('playtest_assets/submit_level_card.lua')
local function choose(seat,id)
    local s=xp.choice_state(seat)
    return submit_level(xp,seat,s,id)
end
local old=Build.new()
assert(not Build.preview(old,'SP_006') and not Build.preview(old,'AU_014'))
assert(not combat.cast_spell(h,'SP_006') and not combat.preview_upgrade(h,'AU_014'))
draw_level()
assert(choose(1,'UG_006') and choose(2,'UG_007'))
draw_level()
assert(choose(1,'SP_006') and choose(2,'SP_013'))
xp.on_seal_success({event='EV_002',round=1,tick=tick})
xp.activate_pending()
assert(not choose(2,'AU_014'))
assert(choose(1,'AU_014') and choose(2,'AU_007'))
assert(not combat.preview_upgrade(h,'AU_014') and not combat.preview_upgrade(p2,'AU_014'))
assert(combat.apply_upgrade(h,'AU_008') and combat.apply_upgrade(h,'AU_007'))
assert(combat.apply_upgrade(h,'SP_006') and combat.apply_upgrade(h,'UG_007'))
local st=combat.spell_stats(h,'SP_006')
assert(math.abs(st.damage-142.78)<1e-6 and math.abs(st.radius-26.88)<1e-6 and st.burst_count==2 and st.cast_range==640)
assert(st.split_count==0 and combat.spell_stats(h,'SP_003').split_count==2)
assert(combat.apply_upgrade(h,'SP_007') and combat.apply_upgrade(h,'SP_013') and #h.build.slots==4)
assert(combat.apply_upgrade(h,'AU_009'))
for _,spell in ipairs({'SP_007','SP_013'}) do
    local area=combat.spell_stats(h,spell)
    assert(area.burst_count==1 and area.split_count==0 and area.hunt_rank==0)
end
assert(combat.apply_upgrade(h,'SP_006') and #h.build.slots==4)
for _=4,7 do assert(combat.apply_upgrade(h,'SP_006')) end
assert(xp.on_spell_level(1,'SP_006',6,7))
xp.activate_pending()
assert(choose(1,'EL_1'))
local enemy=combat.register_enemy(unit(80,0),'EN_001',3000)
combat.set_autocast(false)
local rays=assert(combat.cast_spell(h,'SP_006'))
assert(#rays==4 and rays[1].dx==1 and rays[2].dy==1 and rays[3].dx==-1 and rays[4].dy==-1)
assert(rays[1].snapshot.element1=='EL_1' and rays[1].snapshot.spell_level==7)
local damage=rays[1].damage
assert(combat.apply_upgrade(h,'UG_006'))
combat.set_paused(true)
for _=1,8 do combat.step() end
assert(combat.cardinal.pending()==1 and rays[1].x==0 and not combat.cast_spell(h,'SP_006'))
combat.set_paused(false)
for _=1,2 do tick=tick+1;combat.step() end
assert(rays[1].hit_actor==enemy and math.abs(enemy.unit.hp-(3000-damage))<1e-6 and splits==0)
for _=1,2 do tick=tick+1;combat.step() end
local follow=0
for _,ray in ipairs(combat.projectiles()) do
    if ray.ordinal==2 then follow=follow+1;assert(ray.damage==damage and ray.snapshot==rays[1].snapshot) end
end
assert(follow==4 and combat.pending_bursts()==0)
assert(combat.cast_spell(h,'SP_006') and combat.set_ghost(h,true))
assert(combat.pending_bursts()==0 and not combat.cast_spell(h,'SP_006'))
assert(combat.set_ghost(h,false))
combat.clear('reset')
round,tick,volleys=2,0,0
xp.reset()
local next_hero=hero(1,0,0)
assert(#next_hero.build.slots==1 and not combat.preview_upgrade(next_hero,'AU_014') and #combat.projectiles()==0)
assert(combat.apply_upgrade(next_hero,'SP_006'))
combat.set_autocast(true)
for _=1,200 do tick=tick+1;combat.step() end
assert(volleys==14 and combat.pending_bursts()==0)
local automatic_groups=volleys
assert(combat.apply_upgrade(next_hero,'AU_014') and combat.cast_spell(next_hero,'SP_006'))
combat.begin_boss()
assert(combat.pending_bursts()==0 and #combat.projectiles()==0)
assert(combat.cast_spell(next_hero,'SP_006') and combat.leave_seat(1,'test_departure'))
assert(combat.pending_bursts()==0 and not combat.cast_spell(next_hero,'SP_006'))
combat.finish_round()
assert(#combat.projectiles()==0)
world.expanded_spells=false
tick,round=0,1
combat=Combat.new(world)
hero(1,0,0)
hero(2,-2000,1800)
xp=Progression.new(world,combat,{pace='tuned'})
draw_level()
assert(choose(1,'UG_006') and choose(2,'UG_007'))
draw_level()
local base_cards=xp.choice_state(1).choices
assert(#base_cards==3 and base_cards[1].id=='SP_007' and base_cards[2].id=='SP_013' and base_cards[3].id=='SP_003')
assert(not choose(1,'SP_006') and choose(1,'SP_007') and choose(2,'SP_013'))
xp.on_seal_success({event='EV_002',round=1,tick=tick})
xp.activate_pending()
local base_imprints=xp.choice_state(1).choices
assert(#base_imprints==2 and base_imprints[1].id=='AU_007' and base_imprints[2].id=='AU_008')
print(('level_2_damage=%.3f level_2_radius_cm=%.3f level_7_burn_first_hit=%.3f repeat_rays=%d automatic_groups_in_200_ticks=%d')
    :format(st.damage,st.radius,damage,follow,automatic_groups))
print('PASS production reward queue and combat with simulated SDK objects: base and expanded pools, seat ownership, rank cap, four slots, attunement, first hit, orb isolation, pause, repeat snapshot, ghost, boss entry, departure, reset, and autocast')
