-- Run from the MifaExpeditionArena project directory with Lua 5.4.
local fixture, unit, point = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Arena = require 'mifa_arena'
local Layout = require 'mifa_map_layout'
local Expedition = require 'mifa_expedition'
local Progression = require 'mifa_progression'
local Rite = require 'mifa_fire_rite'
GameAPI = {get_random_int=function(_, hi) return hi end}

local function roster()
    local f = fixture(true,6400)
    local w,c = f.world,f.c
    w.layout = Layout
    w.expedition = Expedition.new(w,c)
    local heroes = {f:hero(1),f:hero(2)}
    w.hero=function(id) return heroes[id] and heroes[id].unit end
    c.set_autocast(false)
    local g=Progression.new(w,c,{pace='tuned'})
    local rite=Rite.new(w,c)
    w.choice_paused=g.paused
    w.on_fire_rite_success=g.on_event_success
    w.on_enemy_death=function(a,x,y,msg) return Arena.enemy_died(nil,rite,g,a,x,y,msg) end
    rite.start_round(2)
    f.t=8000
    rite.before_combat()
    local center=assert(rite.state().center)
    assert(rite.state().total==4)
    return f,heroes,g,rite,center
end

local function trial(distance,first,retire)
    local f,heroes,g,rite,center=roster()
    local c=f.c
    local body=unit(center.x+distance,center.y)
    function body:set_reward_exp(value) assert(value==0) end
    local enemy=c.register_enemy(body,'EN_012',40)
    -- Both attackers stand farther out than the victim; only the death coordinates count.
    heroes[1].unit.p=point(center.x+distance+10,center.y+65)
    heroes[2].unit.p=point(center.x+distance+10,center.y-65)
    local function step() f.t=f.t+1;c.step() end
    for _=1,3 do assert(c.cast(heroes[first],enemy));step() end
    assert(enemy.unit:get_hp()==10 and not enemy.death_recorded, ('after three casts: hp=%s hits=%s'):format(enemy.unit:get_hp(),enemy.hits))
    local second=3-first
    assert(c.cast(heroes[first],enemy))
    assert(c.cast(heroes[second],enemy))
    if retire then c.remove(enemy,'boss') end
    step()
    if retire then
        assert(#f:records('ACTOR_REMOVED')==1 and #f:records('UNIT_DIED')==0)
        assert(not Arena.enemy_died(nil,rite,g,enemy,center.x,center.y))
        assert(#f:records('XP_ORB_DROP')==0 and #f:records('FIRE_RITE_KILL')==0)
        assert(rite.state().collected==0 and #g.orbs()==0)
        print('CLEANUP two in-flight casts with live flower removed: 0 deaths, 0 shards, 0 event progress')
        return
    end
    local deaths=f:records('UNIT_DIED')
    local drops=f:records('XP_ORB_DROP')
    assert(#deaths==1 and enemy.deaths==1 and #drops==1)
    assert(deaths[1].source==tostring(first))
    assert(drops[1].amount=='6' and drops[1].source==tostring(enemy.id))
    assert(drops[1].parent_message_id==deaths[1].message_id)
    assert(tonumber(drops[1].death_x)==center.x+distance and tonumber(drops[1].death_y)==center.y)
    -- Retry with the opposite side of the rim. A death outside cannot be moved inside retroactively.
    local _,reason=Arena.enemy_died(nil,rite,g,enemy,center.x+(distance==300 and 301 or 300),center.y,enemy.death_message_id)
    assert(reason=='already_dropped')
    local expected=distance<=300 and 1 or 0
    assert(#f:records('FIRE_RITE_KILL')==expected and rite.state().collected==expected)
    assert(#f:records('XP_ORB_DROP')==1 and #g.orbs()==1)
    if expected==1 then
        local kill=f:records('FIRE_RITE_KILL')[1]
        assert(kill.target==deaths[1].target and kill.player==deaths[1].source and kill.life==deaths[1].life)
    end
    f.r=f.r+1
    g.reset()
    rite.reset('restart',2)
    rite.before_combat()
    _,reason=Arena.enemy_died(nil,rite,g,enemy,center.x,center.y,enemy.death_message_id)
    assert(reason=='not_current_death' and #g.orbs()==0 and rite.state().collected==0)
    print(('FLOWER first=P%d radius=%d death=%s drop=%s xp=6 kill_credit=%d replay=already_dropped next_round=0'):format(
        first,distance,deaths[1].message_id,drops[1].id,expected))
end

for first=1,2 do
    trial(300,first,false)
    trial(301,first,false)
end
trial(300,1,true)
