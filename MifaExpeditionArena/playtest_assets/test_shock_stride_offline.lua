local fixture,unit=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(true)
local c=f.c
c.set_autocast(false)
local owner,peer=f:hero(1),f:hero(2,35,0)
local enemy=f:enemy(60,0,1000)
owner.build.relics={RL_010=true}
for _,h in ipairs({owner,peer}) do h.unit:set_attr('移动速度',200,'基础') end
local function speed(h)return h.unit:get_attr('移动速度') end
local function near(a,b)assert(math.abs(a-b)<.0001,('%g vs %g'):format(a,b)) end
local function boosts()return #f:records('SHOCK_STRIDE_TRIGGER') end
assert(c.apply_upgrade(owner,'UG_004',1))
local roll,rolls=1,0
GameAPI={get_random_int=function()rolls=rolls+1;return roll end}
local ok,why,key=c.melee(enemy,owner,1,160)
assert(ok and why=='dodged' and owner.unit:get_hp()==100 and speed(owner)==200 and boosts()==0)
assert(not c.resolve(key,'melee',enemy,owner,1,160) and rolls==1)
roll=100
assert(c.melee(enemy,peer,1,160));near(speed(peer),200)
assert(boosts()==0)
owner.unit.flags['无敌']=true
assert(not c.melee(enemy,owner,1,160) and boosts()==0)
owner.unit.flags['无敌']=nil
-- A small accepted hit can round away when the native unit stores its HP.
local set_hp=owner.unit.set_hp
owner.unit.set_hp=function(u,hp)set_hp(u,math.floor(hp*100+.5)/100) end
assert(c.melee(enemy,owner,.0001,160) and owner.unit:get_hp()==100 and boosts()==0)
owner.unit.set_hp=set_hp
local t=f.t
ok,why,key=c.melee(enemy,owner,1,160)
assert(ok and why=='applied' and owner.unit:get_hp()==99 and boosts()==1)
near(speed(owner),260);near(c.shock_stride_state(owner).ready_at,t+140)
assert(not c.resolve(key,'melee',enemy,owner,1,160) and boosts()==1 and rolls==3)
for _=1,12 do c.refresh_armor_edges() end
near(speed(owner),260)
c.set_paused(true)
for _=1,40 do c.step() end
c.set_paused(false)
near(speed(owner),260)
f:step(39);near(speed(owner),260)
assert(c.melee(enemy,owner,1,160) and boosts()==1)
f:step(1);near(speed(owner),200)
assert(c.melee(enemy,owner,1,160) and boosts()==1)
f:step(99);assert(c.melee(enemy,owner,1,160) and boosts()==1)
f:step(1);assert(c.melee(enemy,owner,1,160) and boosts()==2);near(speed(owner),260)
-- Ordinary movement bonuses grow and expire underneath the timed layer.
assert(c.apply_upgrade(owner,'UG_005',1))
local card=owner.card_speed_bonus
near(speed(owner),(200+card)*1.3)
owner.build.relics.RL_003=true
owner.unit:set_hp(20);c.health_changed(owner)
local fast=(200+card)*1.3*1.21
near(speed(owner),fast)
for _=1,10 do c.refresh_armor_edges();near(speed(owner),fast) end
f:step(40);near(speed(owner),(200+card)*1.21)
near(speed(peer),200)
f:step(100)
assert(c.melee(enemy,owner,1000,160) and boosts()==2)
near(c.shock_stride_state(owner).bonus,0)
c.finish_round();c.clear('reset');f.r=f.r+1
owner=f:hero(1)
local state=c.shock_stride_state(owner)
assert(state.bonus==0 and state.expires==0 and state.ready_at==0)
print('PASS enemy HP loss, duplicate, dodge, invulnerability, non-holder, paused ticks, 39/40/139/140 effective ticks, card speed and risk-stride stacking, lethal damage and reset.')

-- A real friendly projectile that costs the bystander HP is outside RL_010.
f=fixture(true);c=f.c;c.set_autocast(false)
local caster=f:hero(1)
owner=f:hero(2,39,0);owner.build.relics={RL_010=true}
enemy=f:enemy(75,0,1000)
assert(c.apply_upgrade(caster,'SP_011') and c.cast_spell(caster,'SP_011',enemy))
f:step(3)
assert(owner.unit:get_hp()<100 and boosts()==0)
print('PASS ordinary friendly spell deals actual damage without granting the enemy-hit sprint.')

local shooter=c.register_enemy(unit(60,0),'EN_005',100)
local ticket=('r%d.v%d.1'):format(f.r,shooter.id)
assert(c.open_ranged(shooter,ticket))
assert(c.ranged(shooter,owner,1,ticket) and boosts()==1)
assert(not c.ranged(shooter,owner,1,ticket) and boosts()==1)
print('PASS accepted damage rounded to zero does not trigger. A hostile projectile triggers once and consumes its hit ticket.')
