local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(false)
f.world.run='combat-trace'
local combat=f.c
combat.set_autocast(false)

-- Deliver the SDK death event synchronously from kill_by and allow replay of that same callback.
local function observed_unit(x,y)
    local u=unit(x,y)
    local handlers={}
    function u:event(name,callback)
        handlers[name]=callback
        return {remove=function() handlers[name]=nil end}
    end
    function u:kill_by(source)
        self:set_hp(0)
        handlers['单位-死亡'](nil,{source_unit=source})
    end
    function u:reborn(p)
        self.p=p
        self:set_hp(100)
        handlers['单位-复活']()
    end
    return u,handlers
end

local hero_unit,hero_events=observed_unit(0,0)
local hero=combat.register_hero({id=1,unit=hero_unit,player={is_alive=function() return true end}})
local other=f:hero(2,0,300)
local aim=f:enemy(350,0,70)
local hit_unit,enemy_events=observed_unit(100,0)
local victim=combat.register_enemy(hit_unit,'EN_001',7)
local notices={}
f.world.on_enemy_death=function(actor,x,y,message_id)
    notices[#notices+1]=message_id
    assert(actor==victim and x==100 and y==0 and actor.death_message_id==message_id)
end
local shot=assert(combat.cast_spell(hero,'SP_003',aim))
hero_unit:kill_by(nil)
assert(hero.death_message_id=='death.hero.1.l1' and combat.revive(hero,point(0,0)))
hero_events['单位-死亡'](nil,{})
assert(combat.alive(hero) and hero.life==2 and hero.deaths==1 and hero.death_message_id==nil)
f:step(6)

local cast=f:records('CAST_COMMITTED')[1]
local hit=f:records('HIT_RESOLVED')[1]
local damage=f:records('DAMAGE_APPLIED')[1]
local deaths=f:records('UNIT_DIED')
local death=assert(deaths[2])
assert(shot.resolved and shot.hit_actor==victim and shot.snapshot.instance==cast.instance)
assert(cast.message_id=='cast.'..shot.key and cast.parent_message_id=='-' and tonumber(cast.target)==aim.id)
assert(hit.message_id=='hit.'..shot.key and hit.parent_message_id==cast.message_id and hit.instance==cast.instance)
assert(tonumber(hit.aim)==aim.id and tonumber(hit.target)==victim.id and hit.source_life=='1' and hit.target_life=='1')
assert(damage.message_id=='damage.'..shot.key and damage.parent_message_id==hit.message_id)
assert(tonumber(damage.before)==7 and tonumber(damage.actual)==0 and tonumber(damage.amount)==7)
assert(death.message_id==('death.enemy.%d.l1'):format(victim.id) and death.parent_message_id==damage.message_id)
assert(hit.tick==damage.tick and damage.tick==death.tick and cast.tick<hit.tick)
assert(cast.match_id=='combat-trace.r1' and hit.match_id==cast.match_id and damage.match_id==cast.match_id and death.match_id==cast.match_id)

for _,target in ipairs({victim,aim}) do
    local ok,reason=combat.resolve(shot.key,'spell',hero,target,shot.damage)
    assert(not ok and reason=='duplicate')
end
enemy_events['单位-死亡'](nil,{source_unit=other.unit})
assert(#notices==1 and notices[1]==death.message_id and #f:records('UNIT_DIED')==2)
assert(#f:records('HIT_RESOLVED')==1 and #f:records('DAMAGE_APPLIED')==1)
assert(victim.last_source==hero.id and victim.hits==1 and victim.deaths==1 and aim.hits==0 and aim.unit:get_hp()==70)
print('PASS SP_003 combat trace: intercepted target, cast life across revive, native death/redelivery, one HP debit and one enemy death')
