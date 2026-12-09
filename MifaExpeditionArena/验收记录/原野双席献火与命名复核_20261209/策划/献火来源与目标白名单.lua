-- Offline integration through the production seal, combat, rite and XP entry points.
local _, unit, point = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local room = assert(loadfile('playtest_assets/test_flower_sentry_offline.lua'))('fixtures_only')
local Arena = require 'mifa_arena'
local Seal = require 'mifa_seal'
local Rite = require 'mifa_fire_rite'
local Layout = require 'mifa_map_layout'
local Expedition = require 'mifa_expedition'

local f, heroes, enemies, growth = room(false)
local world, combat = f.world, f.c
world.layout = Layout
world.expedition = Expedition.new(world,combat)
world.roster = function() return {1,2,3,4} end
world.hero = function(id) return combat.hero(id).unit end
world.spawn_seal_enemy = enemies.spawn
local create = y3.unit.create_unit
y3.unit.create_unit = function(...)
    local body = create(...)
    function body:set_scale() end
    function body:set_point(position) self.p=position end
    return body
end
for i,h in ipairs(heroes) do h.unit.p=point(-1300, -1200-i*160) end
local seal,rite=Seal.new(world,combat,true),Rite.new(world,combat)
world.on_objective_death=seal.on_death
world.on_enemy_death=function(a,x,y,msg)
    return Arena.enemy_died(nil,rite,growth,a,x,y,msg)
end

f.t=world.expedition.seal_start
seal.before_combat()
local mark=assert(seal.state().targets[1])
local original_statue=assert(mark.actor)
local function shoot(actor,x,y,n)
    heroes[1].unit.p=point(x-75,y)
    for _=1,n do
        local shot=assert(combat.cast(heroes[1],actor))
        f:step(2)
        assert(shot.hit_actor==actor)
    end
end
shoot(original_statue,mark.x,mark.y,3)
local source=assert(f:records('SEAL_RELEASE')[1])
local released=assert(enemies.targets()[1])
assert(released.kind=='EN_001' and tonumber(source.target)==released.id and tonumber(source.seal)==original_statue.id)
assert(original_statue.death_recorded and #f:records('XP_ORB_DROP')==0)
seal.clear('handoff')

rite.start_round(4)
f.t=8000
rite.before_combat()
local center=assert(rite.state().center)
local function counts() return rite.state().collected,#f:records('XP_ORB_DROP') end
local function check(credit,orbs)
    local c,o=counts();assert(c==credit and o==orbs,('expected %d/%d got %d/%d'):format(credit,orbs,c,o))
end

local function ordinary(kind,x,y,hp)
    local body=unit(x,y)
    function body:set_reward_exp() end
    return combat.register_enemy(body,kind,hp or 10)
end
-- Place the surviving event-released crawler beside a separately registered wave crawler.
released.unit.p=point(center.x,center.y)
shoot(released,center.x,center.y,3)
check(1,1)
local same=assert(enemies.spawn(center.x+110,center.y,{kind='EN_001',fixture=true}))
shoot(same,center.x+110,center.y,3)
check(2,2)
local d=f:records('XP_ORB_DROP')
assert(d[1].amount=='4' and d[2].amount=='4' and d[1].id~=d[2].id)
assert(f:records('FIRE_RITE_KILL')[1].target==tostring(released.id))
assert(f:records('FIRE_RITE_KILL')[2].target==tostring(same.id))

local raw=ordinary('EN_001',center.x+160,center.y)
raw.unit:kill_by();f:step(1)
assert(raw.death_recorded and not raw.last_source)
check(2,3)
assert(f:records('XP_ORB_DROP')[3].amount=='4')
local unknown=ordinary('TEST_UNLISTED',center.x+180,center.y)
shoot(unknown,center.x+180,center.y,1)
assert(unknown.death_recorded and unknown.last_source==1)
check(2,3)
local ward=unit(center.x+210,center.y)
function ward:set_reward_exp() end
local objective=combat.register_objective(ward,'OB_009',10)
shoot(objective,center.x+210,center.y,1)
assert(objective.death_recorded and objective.team=='objective')
check(2,3)
-- Replay earlier real facts as if another subsystem delivered the same notification.
for _,a in ipairs({released,same,raw,unknown,objective}) do
    Arena.enemy_died(nil,rite,growth,a,center.x,center.y,a.death_message_id)
end
check(2,3)
assert(#f:records('FIRE_RITE_REWARD_QUEUED')==0)
print(('SEAL released %s -> EN_001/%d: +1 event, +4 XP drop; ordinary EN_001/%d: +1 event, +4 XP drop'):format(
    tostring(original_statue.id),released.id,same.id))
print('UNATTRIBUTED EN_001: +0 event/+4 XP drop; hero kill of unlisted test enemy: +0/+0; OB_009: +0/+0')
print('REPLAY 5 deaths: progress still 2/8, 3 unique shards totaling 12, 0 event rewards')
