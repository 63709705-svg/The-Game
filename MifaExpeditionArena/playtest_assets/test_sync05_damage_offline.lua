-- Production damage resolver, rescue clock, projectile collision and progression potion claims.
-- The fixture supplies the SDK health/state interface and synchronous RNG.
local fixture, unit, point = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Rescue = require 'mifa_rescue'
local Progression = require 'mifa_progression'
local Potions = require 'mifa_potions'
local f = fixture(true)
local c, w = f.c, f.world
c.set_autocast(false)
local patient, helper = f:hero(1), f:hero(2,-120,0)
local attacker = f:enemy(0,80,5000)
local rescue = Rescue.new(w,c)
local growth = Progression.new(w,c,{choices=false,potions=true})
local seed, face, draws = 0, 100, 0
y3.math = {get_random_seed=function() return seed end}
GameAPI = {get_random_int=function(low,high)
    assert(low==1 and high==100)
    draws = draws+1
    return face
end}
function patient.unit:set_point(p) self.p=p end
function patient.unit:reborn(p) self.p=p; self.hp=self:get_attr('最大生命') end
function patient.unit:add_state(name) self.flags[name]=true end
function patient.unit:remove_state(name) self.flags[name]=nil end
w.on_hero_death = function(h)
    assert(h==patient)
    h.ghost, h.ghost_unit = true, unit(0,0)
end
w.on_hero_revive = function(h)
    rescue.on_revive(h.id)
    h.ghost_unit:remove()
    h.ghost_unit=nil
end
w.on_enemy_death = growth.on_enemy_death

local function step()
    f.t=f.t+1
    rescue.expire_shields()
    c.step()
    rescue.step()
end
local function near(value,expected)
    value=assert(tonumber(value),'missing numeric field')
    assert(math.abs(value-expected)<.00001,('observed %.9f expected %.9f'):format(value,expected))
end
local function keyed(name,key)
    for i=#f.events,1,-1 do
        local e=f.events[i]
        if e.event==name and e.key==key then return e end
    end
    error('absent '..name..' '..key)
end
local function check_damage(row,raw,armor,multiplier,before,after)
    assert(row.target==tostring(patient.id) and row.invulnerable=='0')
    near(row.raw,raw)
    near(row.direct,raw)
    near(row.armor,armor)
    near(row.after_armor,raw*.99^armor)
    near(row.friendly_multiplier,multiplier)
    near(row.hp_before,before)
    near(row.hp_after,after)
    near(row.hp_loss,before-after)
    near(row.overkill,math.max(0,raw*.99^armor*multiplier-before))
end
local function heal(row,base,multiplier,before,after,overflow)
    near(row.before,before)
    near(row.after,after)
    near(row.heal_base,base)
    near(row.heal_multiplier,multiplier)
    near(row.heal_requested,base*multiplier)
    near(row.heal_restored,after-before)
    near(row.heal_overflow,overflow)
end

local ok, why, death = c.melee(attacker,patient,150,180)
assert(ok and why=='applied' and patient.deaths==1 and patient.ghost)
check_damage(keyed('DAMAGE_APPLIED',death),150,0,1,100,0)
for _=1,60 do step() end
assert(patient.life==2 and patient.unit:get_hp()==50 and patient.unit:has_state('无敌'))
local completion=assert(f:records('RESCUE_COMPLETE')[1])
assert(tonumber(completion.shield_until)==f.t+20 and completion.remaining=='1')
assert(c.apply_upgrade(patient,'UG_003',1) and c.apply_upgrade(patient,'UG_004',1))
patient.build.relics={RL_007=true,RL_009=true,RL_012=true}
growth.on_event_success({round=f.r,tick=f.t,event='EV_002'})
assert(require('mifa_relics').healing_bonus(patient.build)==30)
local spitter=c.register_enemy(unit(0,320),'EN_005',200)
local dart=('r%d.v%d.1'):format(f.r,spitter.id)
assert(c.open_ranged(spitter,dart))
local melee
ok,why,melee=c.melee(attacker,patient,40,180)
assert(not ok and why=='invulnerable')
ok,why=c.ranged(spitter,patient,40,dart)
assert(not ok and why=='invulnerable')
for _,key in ipairs({melee,dart}) do
    local blocked=keyed('HIT_REJECTED',key)
    assert(blocked.invulnerable=='1' and blocked.target=='1')
    near(blocked.raw,40); near(blocked.hp_before,50); near(blocked.hp_after,50); near(blocked.hp_loss,0)
end
assert(draws==0 and #f:records('HIT_DODGED')==0 and patient.unit:get_hp()==50)

-- Two dropped potions use ordinary enemy death -> ground item -> one authoritative claim.
local function potion(before,after,overflow,ally_requested)
    local supply=f:enemy(0,0,1)
    seed=0
    while Potions.roll(seed,f.r,supply.id,supply.life)>50 do seed=seed+1 end
    assert(c.resolve('fixture.supply.'..supply.id,'spell',helper,supply,2))
    local drops=growth.potions()
    assert(#drops==1)
    local p=drops[1]
    step()
    assert(growth.try_pickup_potion(p.id,1))
    local pickups=f:records('POTION_PICKUP')
    local row=pickups[#pickups]
    assert(row.id==p.id and row.player=='1')
    heal(row,20,1.3,before,after,overflow)
    local shares=f:records('POTION_SHARE')
    local share=shares[#shares]
    assert(share.id==row.id and share.ally=='2')
    heal(share,after-before,.5,100,100,ally_requested)
    ok,why=growth.try_pickup_potion(p.id,1)
    assert(not ok and why=='gone' and patient.unit:get_hp()==after and #f:records('POTION_PICKUP')==#pickups)
    print(('SYNC05_POTION tick=%d target=1 id=%s base=%s factor=%s requested=%s hp=%s->%s actual=%s overflow=%s share_overflow=%s replay=%s')
        :format(f.t,row.id,row.heal_base,row.heal_multiplier,row.heal_requested,row.before,row.after,row.heal_restored,row.heal_overflow,share.heal_overflow,why))
end
potion(50,76,0,13)
potion(76,100,2,12)

-- Both an ordinary guided orb and a piercing arrow fly past an untargetable teammate.
assert(c.apply_upgrade(helper,'SP_011'))
local back=f:enemy(260,0,800)
local orb=assert(c.cast_spell(helper,'SP_003',back))
local arrow=assert(c.cast_spell(helper,'SP_011',back))
for _=1,10 do step() end
assert(orb.hit_actor==back and arrow.pierced[back.id] and not arrow.pierced[patient.id])
assert(back.unit:get_hp()==650 and patient.unit:get_hp()==100 and draws==0)
while f.t<tonumber(completion.shield_until)-1 do step() end
assert(patient.unit:has_state('无敌'))
local last_tick_key
ok,why,last_tick_key=c.melee(attacker,patient,40,180)
assert(not ok and why=='invulnerable' and draws==0)
step()
assert(not patient.unit:has_state('无敌') and #f:records('RESCUE_SHIELD_END')==1)
for _,key in ipairs({melee,last_tick_key}) do
    ok,why=c.melee(attacker,patient,40,180,key)
    assert(not ok and why=='duplicate')
end
ok,why=c.ranged(spitter,patient,40,dart)
assert(not ok and why=='closed_projectile' and draws==0 and patient.unit:get_hp()==100)
print(('SYNC05_IMMUNITY target=1 death=%s overkill=50 revived=50 applied_tick=%d last_tick=%d expired_tick=%d blocked_melee=%s blocked_ranged=%s post_expiry_draws=%d immune_sweep_hp=100 downstream_hp=650')
    :format(death,tonumber(completion.shield_until)-20,f.t-1,f.t,melee,dart,draws))

-- A physically invalid attack has not made contact. Its valid in-range delivery is still allowed.
local rejected
ok,why,rejected=c.melee(attacker,patient,40,20)
assert(not ok and why=='range' and draws==0)
face=100
ok,why=c.melee(attacker,patient,40,180,rejected)
assert(ok and why=='applied' and draws==1)
local reduced=40*.99^16
local after=100-reduced
local hit=keyed('DAMAGE_APPLIED',rejected)
check_damage(hit,40,16,1,100,after)
assert(not c.melee(attacker,patient,40,180,rejected) and draws==1)
near(patient.unit:get_hp(),after)

face=1
local dodge
ok,why,dodge=c.melee(attacker,patient,40,180)
assert(ok and why=='dodged' and draws==2)
local denied=keyed('HIT_DODGED',dodge)
near(denied.raw,40); near(denied.armor,16); near(denied.hp_before,after); near(denied.hp_after,after); near(denied.hp_loss,0)
local healed=after+reduced*.2*1.3
heal(keyed('RELIC_DODGE_HEAL',dodge),reduced*.2,1.3,after,healed,0)
assert(not c.melee(attacker,patient,40,180,dodge) and draws==2)
near(patient.unit:get_hp(),healed)

-- Send a fresh arrow through the very same teammate after immunity expires.
face=100
local friendly=assert(c.cast_spell(helper,'SP_011',back))
for _=1,10 do step() end
assert(friendly.pierced[patient.id] and friendly.pierced[back.id] and draws==3)
local friendly_loss=140*.99^16*.1
local friendly_key=friendly.key..'.t'..patient.id
local rh=keyed('DAMAGE_APPLIED',friendly_key)
check_damage(rh,140,16,.1,healed,healed-friendly_loss)
near(patient.unit:get_hp(),healed-friendly_loss)
assert(not c.resolve(friendly_key,'spell',helper,patient,140) and draws==3)
print(('SYNC05_DAMAGE target=1 raw=40 armor=16 actual=%s after=%s dodge_key=%s dodge_actual=0 heal=%.9f friendly_raw=140 friendly_factor=%s friendly_actual=%s final_hp=%.9f')
    :format(hit.hp_loss,hit.hp_after,dodge,healed-after,rh.friendly_multiplier,rh.hp_loss,patient.unit:get_hp()))
print('SYNC05_DAMAGE PASS')
