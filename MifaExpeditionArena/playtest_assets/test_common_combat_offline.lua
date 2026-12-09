local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local f=fixture(false)
local c=f.c
c.set_autocast(false)
local hero,ally=f:hero(1),f:hero(2,-900,0)
local enemy=f:enemy(90,0)
local u=hero.unit
local base={['最大生命']=100,['移动速度']=200}
local extra={['最大生命']=0,['移动速度']=50} -- separately owned road modifier
function u:get_attr(name,layer)
    return layer=='基础' and base[name] or base[name]+extra[name]
end
function u:add_attr(name,value,layer)
    assert(layer=='增益')
    extra[name]=extra[name]+value
end
function u:reborn() self.hp=self:get_attr('最大生命') end
function u:get_owner() return hero.player end
local function near(actual,expected)
    assert(math.abs(actual-expected)<.000001,('%.9f vs %.9f'):format(actual,expected))
end
local roll,draws=nil,0
GameAPI={get_random_int=function(low,high)
    assert(low==1 and high==100 and roll,'unexpected RNG')
    draws=draws+1;return roll
end}

u:set_hp(71)
assert(c.apply_upgrade(hero,'UG_001',1))
assert(u:get_hp()==171 and u:get_attr('最大生命')==200)
assert(c.apply_upgrade(hero,'UG_001',2))
assert(u:get_hp()==371 and u:get_attr('最大生命')==400)
assert(c.apply_upgrade(hero,'UG_005',1))
assert(u:get_attr('移动速度')==266)
u:add_attr('移动速度',-50,'增益')
assert(u:get_attr('移动速度')==216)
assert(not c.apply_upgrade(hero,'UG_005',4))
assert(u:get_attr('移动速度')==216 and ally.build.UG_005==nil)
assert(c.apply_upgrade(hero,'UG_002',2))
f:step(19);assert(u:get_hp()==371)
c.set_paused(true);f:step(31);assert(u:get_hp()==371)
c.set_paused(false);f:step(1);assert(u:get_hp()==373)
assert(c.apply_upgrade(hero,'UG_002',1))
u:set_hp(399);f:step(20);assert(u:get_hp()==400)
assert(c.set_ghost(hero,true));u:set_hp(80);f:step(21);assert(u:get_hp()==80)
assert(c.set_ghost(hero,false))
f:step(20);assert(u:get_hp()==83)
assert(c.apply_upgrade(hero,'UG_003',1))
local before=u:get_hp()
assert(c.melee(enemy,hero,40,110))
near(before-u:get_hp(),40*.99^16)
assert(c.apply_upgrade(hero,'UG_004',1))
roll=4;before=u:get_hp()
local ok,reason,key=c.melee(enemy,hero,40,110)
assert(ok and reason=='dodged' and u:get_hp()==before and draws==1)
assert(not c.resolve(key,'melee',enemy,hero,40,110) and draws==1)
roll=5;assert(c.melee(enemy,hero,20,110))
near(before-u:get_hp(),20*.99^16)

local function spell_damage()
    local old=enemy.unit:get_hp()
    assert(c.cast(hero,enemy));f:step(2)
    return old-enemy.unit:get_hp()
end
roll=nil;near(spell_damage(),10)
assert(c.apply_upgrade(hero,'UG_009',1))
roll=4;near(spell_damage(),15)
roll=5;near(spell_damage(),10)
assert(c.apply_upgrade(hero,'UG_010',1))
roll=1;near(spell_damage(),16)
for _=2,7 do assert(c.apply_upgrade(hero,'SP_003')) end
assert(Build.attune(hero.build,'SP_003',7,'EL_1'))
local old_hp,old_draws=enemy.unit:get_hp(),draws
local direct=spell_damage()
near(direct,25.6)
roll=nil
f:step(30)
near(old_hp-enemy.unit:get_hp(),direct*2)
assert(draws==old_draws+1,'burn must preserve its originating critical damage without a second roll')
assert(Build.bonus(ally.build,'UG_003')==0 and Build.bonus(ally.build,'UG_009')==0)
roll=100;assert(c.melee(enemy,hero,1000,110));assert(u:get_hp()==0)
assert(c.apply_upgrade(hero,'UG_001',1) and u:get_hp()==0 and u:get_attr('最大生命')==500)
f:step(25);assert(u:get_hp()==0)
assert(c.revive(hero,u:get_point()));u:set_hp(250);f:step(20);assert(u:get_hp()==253)
assert(Build.bonus(hero.build,'UG_009')==4 and Build.bonus(hero.build,'UG_010')==10)
assert(c.leave_seat(1,'test'));f:step(21);assert(u:get_hp()==253 and not c.apply_upgrade(hero,'UG_001',2))
c.clear('reset');f.r=f.r+1;f.t=0
local fresh=f:hero(1)
for _,id in ipairs({'UG_001','UG_002','UG_003','UG_004','UG_005','UG_009','UG_010'}) do assert(Build.bonus(fresh.build,id)==0) end
print('PASS 7 combat cards, native attribute ownership, per-seat effects, duplicate and RNG boundaries, pause, death/ghost/rescue, leave and new round.')
