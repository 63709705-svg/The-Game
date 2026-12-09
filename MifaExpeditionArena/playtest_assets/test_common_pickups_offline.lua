-- Per-seat magnet bounds and the team's fractional XP both use the normal pickup paths.
local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local f=fixture(false)
local p1,p2=f:hero(1),f:hero(2)
local growth=require('mifa_progression').new(f.world,f.c,{choices=false})
local receipts={}
f.world.on_orb_remove=function(shard,why,seat)
    if why=='pickup' then receipts[#receipts+1]={gained=shard.amount,base=shard.base_amount,seat=seat} end
end
local serial=0
local function drop()
    serial=serial+1
    return assert(growth.on_enemy_death({id=40+serial,round=f.r,team='enemy',kind='EN_001',life=1,death_recorded=true},0,0))
end
local function advance(n)
    for i=1,n do f.t=f.t+1;growth.step() end
end
local shard=drop()
p1.unit.p=point(shard.x+259.201,shard.y)
p2.unit.p=point(shard.x-245,shard.y)
assert(Build.apply(p1.build,'UG_011',1))
advance(8)
assert(not growth.orbs()[1].collector)
assert(not growth.try_pickup(shard.id,1) and not growth.try_pickup(shard.id,2))
p1.unit.p=point(shard.x+259.2,shard.y)
advance(2)
assert(growth.orbs()[1].collector==1)
advance(6)
assert(receipts[1].seat==1 and receipts[1].gained==4)

-- At this radius the shard occupies a bucket more than one cell from its owner.
for i=1,5 do assert(Build.apply(p1.build,'UG_011',4)) end
shard=drop()
p1.unit.p=point(shard.x-530,shard.y)
p2.unit.p=point(1700,1700)
advance(8)
assert(not growth.orbs()[1] and receipts[2].seat==1)
assert(Build.apply(p1.build,'UG_012',1))
local before=growth.state().total
for i=1,25 do
    shard=drop()
    p1.unit.p=point(shard.x,shard.y)
    advance(2)
    local row=receipts[#receipts]
    assert(row.seat==1 and row.base==4 and (row.gained==4 or row.gained==5))
    assert(growth.state().xp_remainder==(i*28)%100)
    assert(growth.state().total-before==(i*428)//100)
end
assert(growth.state().total-before==107)
shard=drop()
p1.unit.p=point(1700,1700)
p2.unit.p=point(shard.x,shard.y)
advance(2)
assert(receipts[#receipts].seat==2 and receipts[#receipts].gained==4 and growth.state().xp_remainder==0)
shard=drop()
p1.unit.p=point(shard.x,shard.y)
p2.unit.p=point(1700,1700)
advance(2)
assert(growth.state().xp_remainder==28)
growth.reset()
assert(growth.state().total==0 and growth.state().xp_remainder==0)
print('PASS owner radius 259.200/259.201 cm, wide bucket scan, teammate arbitration, 25 x 4 base = 107 XP, native popup amount, round reset.')
