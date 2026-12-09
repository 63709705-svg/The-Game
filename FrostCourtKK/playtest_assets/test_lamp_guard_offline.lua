-- Exercise the seal reward, four independent builds, and the shared damage resolver.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression=require 'mifa_progression'
local card_id='AU_044'
-- Hold dodge outside its success range to measure the HP loss on a landed hit.
GameAPI={get_random_int=function(lo,hi) assert(lo==1 and hi==100);return 100 end}
local f=fixture(false)
local c=f.c
c.set_autocast(false)
local heroes={}
for seat=1,4 do heroes[seat]=f:hero(seat,0,0) end
c.select_role(1,'CH_002')
c.select_role(3,'CH_002')
assert(c.apply_upgrade(heroes[3],'SP_003'))
local growth=Progression.new(f.world,c,{pace='tuned',card_roll=function() return 0 end})
local function seal()
    growth.on_seal_success({round=f.r,tick=f.t,event='EV_002'})
    growth.activate_pending()
end
seal()
local pending={}
for seat=1,4 do
    local s=growth.choice_state(seat)
    assert(s.kind=='event' and s.offer_kind=='imprint' and s.reward_id)
    local guard
    for _,card in ipairs(s.choices) do if card.id==card_id then guard=card end end
    if seat==1 or seat==3 then
        assert(guard and guard.name=='灯障' and guard.before==0 and guard.after==20 and guard.spell_id=='SP_018')
    else
        assert(not guard and not growth.submit(seat,f.r,s.batch_id,s.reward_id,card_id,'local_test'))
    end
    pending[seat]=s
end
local function choose(seat,id)
    local s=pending[seat]
    return growth.submit(seat,f.r,s.batch_id,s.reward_id,id,'local_test')
end
assert(not growth.submit(2,f.r,pending[1].batch_id,pending[1].reward_id,card_id,'local_test'))
assert(choose(1,card_id))
for seat=2,4 do assert(choose(seat,'AU_007')) end
local ok,reason=choose(1,card_id)
assert(ok and reason=='already_submitted' and heroes[1].build[card_id]==1)
assert(not c.preview_upgrade(heroes[1],card_id))
seal()
assert(not growth.paused() and #f:records('CHOICE_APPLIED')==4)
print('PASS normal seal reward in four seats, only spell holders eligible, owner and duplicate validation; one guard granted')

local shooter=c.register_enemy(unit(1000,0),'EN_005',1000)
local solar_radius,expanded_radius=296.59,323.35 -- 223 cm with Hezhao's 33% and a further 12% from UG_007.
local trigger=f:enemy(solar_radius+1,0,1000)
c.register_objective(unit(0,0),'seal',1000)
local serial=0
local function shot(target)
    serial=serial+1
    local key=('r%d.v%d.%d'):format(f.r,shooter.id,serial)
    assert(c.open_ranged(shooter,key))
    return c.ranged(shooter,target,40,key)
end
local function measure(label,seat,armor)
    local hero=heroes[seat]
    hero.unit:set_hp(100)
    assert(shot(hero))
    local loss=100-hero.unit:get_hp()
    assert(math.abs(loss-40*.99^armor)<1e-6,('%s: damage %.6f; expected armor %d'):format(label,loss,armor))
    print(('MEASURE %s seat=%d armor=%d raw=40 hp_after=%.6f loss=%.6f'):format(label,seat,armor,hero.unit:get_hp(),loss))
end
measure('empty_field_with_allies_and_objective',1,0)
trigger.unit.p=point(solar_radius,0)
for seat=1,4 do measure('edge_four_seats',seat,seat==1 and 20 or 0) end
local other=f:enemy(20,0,1000)
measure('two_enemies',1,20)
trigger.unit.p=point(solar_radius+1,0)
c.remove(other,'guard_test')
measure('last_enemy_exits',1,0)
assert(c.apply_upgrade(heroes[1],'UG_007',2))
trigger.unit.p=point(expanded_radius,0)
measure('expanded_edge',1,20)
heroes[1].unit.p=point(-1,0)
measure('holder_moves_out',1,0)
heroes[1].unit.p=point(0,0)
assert(c.apply_upgrade(heroes[1],'UG_003',1))
measure('with_16_armor',1,36)
trigger.unit:set_hp(0)
measure('dead_enemy',1,16)
local boss=c.register_boss(unit(100,0),1000)
measure('living_boss',1,36)
c.remove(boss,'guard_test')
measure('removed_boss',1,16)
c.set_paused(true)
local before=heroes[1].unit:get_hp()
f:step(24)
assert(before==heroes[1].unit:get_hp())
c.set_paused(false)
measure('resume_empty',1,16)

local close=f:enemy(80,0,1000)
assert(c.melee(close,heroes[1],1000,110) and heroes[1].death_recorded)
heroes[1].unit.reborn=function(self,p) self.p,self.hp=p,50 end
assert(c.revive(heroes[1],point(0,0)))
measure('revived_with_enemy',1,36)
c.remove(close,'guard_test')
measure('revived_empty',1,16)
c.clear('reset')
f.r=f.r+1
f.t=0
heroes[1]=f:hero(1)
c.select_role(1,'CH_002')
shooter=c.register_enemy(unit(1000,0),'EN_005',1000)
f:enemy(40,0,1000)
assert(not heroes[1].build[card_id] and c.preview_upgrade(heroes[1],card_id))
measure('fresh_round',1,0)

-- A different starter can learn the field. Its seal offer coexists with
-- both imprints for the other equipped spell in the expanded reward pool.
local expanded=fixture(true)
local learner=expanded:hero(1)
assert(expanded.c.apply_upgrade(learner,'SP_018'))
assert(expanded.c.apply_upgrade(learner,'SP_009'))
local reward=Progression.new(expanded.world,expanded.c,{pace='tuned'})
reward.on_seal_success({round=expanded.r,tick=expanded.t,event='EV_002'})
reward.activate_pending()
local offer=reward.choice_state(1)
local visible={}
for _,card in ipairs(offer.choices) do visible[card.id]=true end
assert(visible.AU_076 and visible.AU_077 and visible[card_id])
assert(reward.submit(1,expanded.r,offer.batch_id,offer.reward_id,card_id,'local_test'))
assert(learner.build[card_id]==1 and expanded.c.spell_stats(learner,'SP_018').lamp_guard_armor==20)
print('PASS learned field grants lamp guard to a different starter alongside both other eligible spell branches')
