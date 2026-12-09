local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Potions=require 'mifa_potions'
local f=fixture(false)
local p1,p2=f:hero(1),f:hero(2)
local seed=0
y3.math={get_random_seed=function() return seed end}
local g=require('mifa_progression').new(f.world,f.c,{choices=false,potions=true})
local function kill(id,killer,low,high)
    local a={id=id,life=1,round=f.r,team='enemy',kind='EN_001',death_recorded=true,last_source=killer}
    for s=0,100000 do
        local r=Potions.roll(s,f.r,id,1)
        if r>=low and r<=high then seed=s;break end
    end
    local count=#f:records('POTION_ROLL')
    assert(g.on_enemy_death(a,0,0))
    assert(not g.on_enemy_death(a,0,0) and #f:records('POTION_ROLL')==count+1)
    return f:records('POTION_ROLL')[count+1],g.potions()[#g.potions()]
end
local function advance()
    f.t=f.t+1
    g.step(true)
end
local r,p=kill(50,1,55,55)
assert(p and r.chance=='55')
p1.unit:set_hp(93)
p2.unit:set_hp(30)
p1.unit.p=point(p.x+96.001,p.y)
p2.unit.p=point(p.x+150,p.y)
assert(not g.try_pickup_potion(p.id,1))
advance()
assert(#g.potions()==1)
p1.unit.p=point(p.x-96,p.y)
p2.unit.p=point(p.x+96,p.y)
assert(not g.try_pickup_potion(p.id,2))
advance()
local picked=f:records('POTION_PICKUP')[1]
assert(picked.count=='2' and picked.player=='1' and tonumber(picked.restored)==7)
assert(p1.unit:get_hp()==100 and p2.unit:get_hp()==30 and not g.try_pickup_potion(p.id,1))
p2.role_id='CH_012'
assert(kill(51,2,55,55).hit=='0')
r,p=kill(52,2,50,50)
assert(p and r.chance=='50')
p1.unit.p=point(p.x,p.y)
p2.unit.p=point(p.x+2,p.y)
local before=g.state().total
f.t=f.t+1
assert(g.try_pickup_potion(p.id,2))
assert(p2.unit:get_hp()==54 and p1.unit:get_hp()==100 and before==g.state().total,
    ('p2=%.9f p1=%.9f xp=%s/%s'):format(p2.unit:get_hp(),p1.unit:get_hp(),before,g.state().total))
local previous=assert(select(2,kill(53,1,1,55)))
g.clear_drops('boss')
assert(#g.potions()==0 and not g.try_pickup_potion(previous.id,2))
print('PASS natural death roll 50/1000, WenZhu 55/1000, one drop per life, radius 96.000/96.001 cm, two-seat tie, full-health exclusion, 7 actual heal, CH_012 +24 and no pickup XP, boss clear.')

local p3=f:hero(3)
p1.build.relics={RL_007=true,RL_008=true}
p2.build.relics={RL_007=true,RL_008=true}
p1.unit:set_hp(90)
p2.unit:set_hp(82)
p3.unit:set_hp(98)
local function together(id)
    local _,bottle=kill(id,1,1,50)
    for _,h in ipairs({p1,p2,p3}) do h.unit.p=point(bottle.x,bottle.y) end
    return bottle
end
local function qty(rec,key) return assert(tonumber(rec[key])) end
p=together(54)
local again
f.world.on_potion_share=function()
    local ok,why=g.try_pickup_potion(p.id,1)
    assert(not ok and why=='gone')
    again=true
end
advance()
assert(again and p1.unit:get_hp()==100 and p1.unit:get_attr('最大生命')==140)
assert(p2.unit:get_hp()==87 and p2.unit:get_attr('最大生命')==100 and p3.unit:get_hp()==100)
local timeline={}
for _,e in ipairs(f.events) do
    if e.id==p.id and (e.event=='POTION_PICKUP' or e.event=='POTION_SHARE' or e.event=='POTION_MAX') then
        timeline[#timeline+1]=e.event
    end
end
assert(table.concat(timeline,',')=='POTION_PICKUP,POTION_SHARE,POTION_SHARE,POTION_MAX')
local shares=f:records('POTION_SHARE')
assert(qty(shares[1],'requested')==5 and qty(shares[1],'restored')==5 and qty(shares[2],'restored')==2)
-- Full-health RL_008 may drink. All shares use the original zero, then max rises by another 40.
p1.unit:set_hp(140)
p=together(55)
advance()
assert(p1.unit:get_attr('最大生命')==180 and p1.unit:get_hp()==140 and p2.unit:get_hp()==87)
assert(qty(f:records('POTION_SHARE')[3],'requested')==0)
-- A closer seat wins even when it has a larger seat ID, and a departed teammate cannot share.
p=together(56)
p1.unit.p=point(p.x+10,p.y)
p2.unit.p=point(p.x+2,p.y)
p3.departed=true
advance()
assert(p2.unit:get_attr('最大生命')==140 and p1.unit:get_attr('最大生命')==180)
assert(p2.unit:get_hp()==100 and p1.unit:get_hp()==146.5 and p3.unit:get_hp()==100)
assert(#f:records('POTION_SHARE')==5 and #f:records('POTION_MAX')==3)
f.c.select_role(2,'CH_002')
assert(p2.unit:get_attr('最大生命')==100 and not p2.build.potion_max_bonus)
g.reset()
assert(p1.unit:get_attr('最大生命')==100 and p1.unit:get_hp()==100 and not p1.build.potion_max_bonus)
assert(not g.try_pickup_potion(p.id,1))
print('PASS trio contested real pickup: actual 10, ally heal 5/2, owner max +40 last; no cascading with another dual holder, reentrant retries gone. Full health +0/+40, two bottles +80, nearest-seat win, departed exclusion, role and run reset.')

-- Normal spell damage owns the kill before the death callback, including the killer's drop bonus.
local enemy=f:enemy(80,0,30)
f.world.on_enemy_death=g.on_enemy_death
for s=0,100000 do
    if Potions.roll(s,f.r,enemy.id,enemy.life)==55 then seed=s;break end
end
assert(f.c.resolve('potion_kill.1','spell',p1,enemy,40))
local rolls=f:records('POTION_ROLL')
assert(enemy.death_recorded and enemy.last_source==1 and rolls[#rolls].killer=='1' and rolls[#rolls].hit=='1')
assert(not f.c.resolve('potion_kill.1','spell',p1,enemy,40) and #f:records('POTION_ROLL')==#rolls)
p=assert(g.potions()[1])
local removed=0
f.world.on_potion_remove=function(d,why)
    assert(why=='round_ended' and d.id==p.id)
    removed=removed+1
end
g.finish_round();g.finish_round()
assert(removed==1 and #g.potions()==0 and not g.try_pickup_potion(p.id,1))
print('PASS production combat.resolve spell kill credited to P1, roll 55 eligible; duplicate hit cannot drop twice; round settlement removes ground item once and disables old claims.')
