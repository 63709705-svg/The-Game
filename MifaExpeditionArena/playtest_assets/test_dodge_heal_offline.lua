local fixture,unit=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(true)
local c=f.c
c.set_autocast(false)
local hero,peer=f:hero(1),f:hero(2,30,0)
hero.build.relics={RL_009=true}
local enemy=f:enemy(60,0)
assert(c.apply_upgrade(hero,'UG_004',1) and c.apply_upgrade(peer,'UG_004',1))
local roll,rolls=1,0
GameAPI={get_random_int=function(a,b) assert(a==1 and b==100);rolls=rolls+1;return roll end}
local function near(value,want) assert(math.abs(value-want)<1e-6,('%g vs %g'):format(value,want)) end
local function melee(label,target,face,raw,prior,delta,heals)
    roll=face
    target.unit:set_hp(prior);c.health_changed(target)
    local n=#f:records('RELIC_DODGE_HEAL')
    local draws=rolls
    local ok,why,key=c.melee(enemy,target,raw,150)
    assert(ok and why==(face==1 and 'dodged' or 'applied') and rolls==draws+1)
    near(target.unit:get_hp(),prior+delta)
    assert(not c.resolve(key,'melee',enemy,target,raw,150))
    assert(rolls==draws+1 and #f:records('RELIC_DODGE_HEAL')==n+heals)
    near(target.unit:get_hp(),prior+delta)
    print(('MEASURE %s attack=%g before=%.6f after=%.6f delta=%+.6f roll=%d replay=refused')
        :format(label,raw,prior,target.unit:get_hp(),delta,face))
end
melee('unarmored_hit',hero,100,40,65,-40,0)
melee('unarmored_dodge',hero,1,40,65,8,1)
melee('otherwise_lethal',hero,1,40,2,8,1)
melee('teammate_dodge',peer,1,40,65,0,0)
assert(c.apply_upgrade(hero,'UG_003',1) and c.hero_armor(hero)==16)
local defended=40*.99^16
melee('armored_hit',hero,100,40,65,-defended,0)
melee('armored_dodge',hero,1,40,65,defended*.2,1)
melee('near_max',hero,1,40,98,2,1)
melee('full',hero,1,40,100,0,1)

-- A rising health tier must change the armor used by the next attack this same tick.
hero.build.relics.RL_023=true
melee('cross_tier',hero,1,40,60,40*.99^46*.2,1)
assert(c.hero_armor(hero)==16)
local hp=hero.unit:get_hp()
melee('after_tier',hero,100,1,hp,-.99^16,0)
hero.build.relics.RL_023=nil

local spitter=c.register_enemy(unit(150,0),'EN_005',100)
local ticket=('r1.v%d.1'):format(spitter.id)
assert(c.open_ranged(spitter,ticket))
hero.unit:set_hp(50)
roll=1
local n=#f:records('RELIC_DODGE_HEAL')
local done,reason=c.ranged(spitter,hero,40,ticket)
assert(done and reason=='dodged')
assert(not c.ranged(spitter,hero,40,ticket) and not c.open_ranged(spitter,ticket))
near(hero.unit:get_hp(),50+defended*.2)
assert(#f:records('RELIC_DODGE_HEAL')==n+1)

-- Friendly projectile contact performs the usual dodge roll but cannot refund enemy damage.
f=fixture(true);c=f.c;c.set_autocast(false)
local caster=f:hero(1)
hero=f:hero(2,39,0)
hero.build.relics={RL_009=true};hero.unit:set_hp(60)
assert(c.apply_upgrade(hero,'UG_004',1) and c.apply_upgrade(caster,'SP_011'))
local foe=f:enemy(75,0,1000)
local shot=assert(c.cast_spell(caster,'SP_011',foe))
f:step(3)
assert(hero.unit:get_hp()==60 and #f:records('RELIC_DODGE_HEAL')==0)
local dodges=f:records('HIT_DODGED')
assert(#dodges==1 and dodges[1].source=='1' and dodges[1].target=='2' and dodges[1].key==shot.key..'.t2')

c.finish_round();c.clear('reset');f.r=f.r+1
hero=f:hero(2);enemy=f:enemy(40,0)
assert(c.apply_upgrade(hero,'UG_004',1))
melee('new_run',hero,1,40,65,0,0)
print('PASS ordinary and ranged enemy hits, armor and HP tier sampling, friendly dodge exclusion, seat ownership, capped healing, replay and reset.')
