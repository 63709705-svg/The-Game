local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local SPELL='SP_020'
local function scene()
    local f=fixture(true);local c=f.c
    c.set_autocast(false);local h=f:hero(1)
    assert(c.apply_upgrade(h,SPELL))
    return f,c,h
end
local function near(x,y)return math.abs(x-y)<.001 end
local function polar(r,angle)return r*math.cos(angle),r*math.sin(angle) end
local f,c,h=scene()
local east=f:enemy(295,0);local inner=f:enemy(205,0)
local grazing=f:enemy(polar(294.995,math.pi/20))
local beyond=f:enemy(295.1,0);local hollow=f:enemy(204.9,0)
local objective=c.register_objective(unit(-250,0),'EV_002',1500)
local ally=f:hero(2,0,250);local immune=f:enemy(0,-250);immune.unit.flags['无敌']=true
local g=assert(c.cast_spell(h,SPELL))
assert(g.age==0 and east.hits==1 and inner.hits==1 and grazing.hits==0,
    ('age=%d pos=%.2f/%.2f width=%.12f last=%s reason=%s boundary hits=%d/%d graze=%d'):format(g.age,g.x,g.y,g.width,
        tostring(g.targets[east.id] and g.targets[east.id].last),tostring(f.events[#f.events].reason),east.hits,inner.hits,grazing.hits))
f:step(1);assert(grazing.hits==1)
c.step();assert(g.age==1 and grazing.hits==1)
f:step(59)
assert(g.ended=='expired' and g.age==60 and near(g.angle,6*math.pi))
assert(east.hits==4 and inner.hits==4 and grazing.hits==3 and beyond.hits==0 and hollow.hits==0)
assert(ally.hits==3 and near(ally.unit.hp,58) and objective.hits==3 and near(objective.unit.hp,1080) and immune.hits==0)
print('PASS 250-cm orbit, 45-cm contact disk, both radial boundaries, grazing between ticks, ally, objective, immunity and three complete turns in 60 ticks.')

f,c,h=scene();local rider=f:enemy(250,0);g=assert(c.cast_spell(h,SPELL))
for age=1,60 do
    local x,y=polar(250,age*math.pi/10)
    h.unit.p=point(age*4,-age*2);rider.unit.p=point(age*4+x,-age*2+y)
    f:step(1)
    assert(near(g.cx,age*4) and near(g.cy,-age*2) and near(g.x-g.cx,x) and near(g.y-g.cy,y))
end
local history=f:records('DAMAGE_APPLIED',SPELL);assert(#history==7)
for i,r in ipairs(history) do
    local age=(i-1)*10
    assert(r.key==g.key..'.a'..age..'.t'..rider.id and tonumber(r.age)==age)
end
assert(rider.unit.hp==9020 and not c.resolve(history[1].key,'spell',h,rider,140))
print('PASS continuous movement and contact, one hit every ten effective ticks against the same target; closed receipts cannot be replayed.')

for _,kind in ipairs({'target','holder','paused'}) do
    f,c,h=scene()
    local passer=f:enemy(247,-100);g=c.cast_spell(h,SPELL);assert(passer.hits==0)
    if kind=='paused' then c.set_paused(true) end
    if kind=='holder' then h.unit.p=point(0,-260) else passer.unit.p=point(247,160) end
    if kind=='paused' then
        f:step(9);assert(g.age==0 and not c.cast_spell(h,SPELL))
        c.set_paused(false)
    end
    f:step(1);assert(passer.hits==(kind=='paused' and 0 or 1))
end
print('PASS target and holder can cross the swept arc between sampled positions; displacement during pause never creates a phantom hit.')

f,c,h=scene()
while Build.spell_level(h.build,SPELL)<7 do assert(c.apply_upgrade(h,SPELL)) end
assert(Build.attune(h.build,SPELL,7,'EL_1'))
g=assert(c.cast_spell(h,SPELL));local old=g.damage
assert(c.apply_upgrade(h,SPELL) and c.apply_upgrade(h,'UG_007') and c.apply_upgrade(h,'UG_006'))
local fresh=assert(c.cast_spell(h,SPELL));local peer=f:hero(2,500,0)
assert(c.apply_upgrade(peer,SPELL));local other=assert(c.cast_spell(peer,SPELL))
assert(g.id~=fresh.id and fresh.id~=other.id and g.radius==250 and near(fresh.radius,280) and g.damage==old and fresh.damage>old)
assert(g.snapshot.element1=='EL_1' and other.snapshot.element1==nil)
c.leave_seat(1,'leave');assert(g.ended and fresh.ended and not other.ended and #c.scythe.instances()==1)
c.set_paused(true);c.clear('restart');assert(other.ended=='restart' and #c.scythe.instances()==0)
print('PASS overlapping casts retain independent rank/size/element snapshots, owner cleanup and paused restart.')

for _,reason in ipairs({'left','ghost','dead','boss_entry','round_ended','restart'}) do
    f,c,h=scene();local lethal=f:enemy(0,250,10);local spared=f:enemy(0,250)
    f.world.on_enemy_death=function(a)
        assert(a==lethal)
        if reason=='left' then c.leave_seat(1,'native')
        elseif reason=='ghost' then c.set_ghost(h,true)
        elseif reason=='dead' then h.unit:kill_by()
        elseif reason=='boss_entry' then c.begin_boss()
        elseif reason=='round_ended' then c.finish_round() else c.clear('restart') end
    end
    g=c.cast_spell(h,SPELL);f:step(18)
    assert(lethal.hits==1 and spared.hits==0 and g.ended and not g.fx and #c.scythe.instances()==0)
end
print('PASS synchronous death, ghost, seat departure, boss, settlement and restart stop the current sweep and release the blade.')
f,c,h=scene();c.set_autocast(true);f:step(240)
local starts=f:records('SCYTHE_START',SPELL)
assert(#starts==2 and starts[1].tick==100 and starts[2].tick==200)
local demo=fixture(false);local player=demo:hero(1)
assert(not demo.c.apply_upgrade(player,SPELL) and not demo.c.cast_spell(player,SPELL))
print('PASS natural 0.2/s scheduling on an empty field, correct lifetime and unchanged demo spell pool.')
