local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local SPELL='SP_025'
local function scene()
    local f=fixture(true,3500);f.c.set_autocast(false);local h=f:hero(1);assert(f.c.apply_upgrade(h,SPELL))
    return f,f.c,h
end
local f,c,h=scene()
local ally=f:hero(2,8,0);local objective=c.register_objective(unit(12,0),'EV_002',10000)
local immune=f:enemy(25,0);immune.unit.flags['无敌']=true
local outer=f:enemy(800.1,0);assert(not c.cast_spell(h,SPELL))
local first=f:enemy(800,0);local tie=f:enemy(-800,0)
local saw=assert(c.cast_spell(h,SPELL));assert(saw.lock==first)
first.unit.p=point(801,0);f:step(1)
assert(saw.ended=='out_of_range' and saw.age==1 and saw.hits==0 and not next(c.buzzsaw.instances()))
assert(ally.hits==0 and objective.hits==0 and immune.hits==0 and outer.hits==0 and tie.hits==0)
print('PASS nearest eligible enemy, inclusive 800 cm / excluded 800.1 cm, equal-distance tie; leaving the acquisition radius during spin closes on the next effective step.')

f,c,h=scene();local lock=f:enemy(360,0);saw=assert(c.cast_spell(h,SPELL))
local moving=f:enemy(205,-110);local edge=f:enemy(268,48);local missed=f:enemy(270,48.1)
local beyond=f:enemy(498.3,0);local pass=f:enemy(404,0)
h.unit.p=point(0,240)
f:step(3);assert(saw.x==0 and saw.y==0 and saw.angle==180 and saw.hits==0)
c.set_paused(true);f:step(18);assert(saw.age==3 and not c.cast_spell(h,SPELL));c.set_paused(false)
f:step(3);assert(saw.age==6 and saw.angle==0 and saw.ex==450 and saw.ey==0)
f:step(2);assert(saw.x==144)
moving.unit.p=point(205,110);f:step(1)
assert(moving.hits==1)
f:step(4);assert(saw.ended=='arrived' and saw.x==450 and saw.age==13 and saw.hits==4)
assert(edge.hits==1 and pass.hits==1 and lock.hits==1 and missed.hits==0 and beyond.hits==0)
assert(not c.resolve(saw.key..'.t'..moving.id,'spell',h,moving,96))
print('PASS six fixed spin steps, paused timers, swept enemy crossing between samples, 48 cm inclusive boundary, one hit each, 90 cm pass-through and exact 450 cm endpoint.')

f,c,h=scene();lock=f:enemy(200,0);saw=assert(c.cast_spell(h,SPELL));lock.unit.p=point(0,330)
f:step(6);assert(math.abs(saw.ex)<.001 and math.abs(saw.ey-420)<.001)
lock.unit.p=point(120,330);f:step(6);assert(saw.ended=='arrived' and saw.hits==0 and saw.y==420)
f,c,h=scene();lock=f:enemy(0,0);saw=assert(c.cast_spell(h,SPELL));f:step(8)
assert(saw.ended=='arrived' and saw.hits==1 and math.abs(saw.x-90)<.01,('end=%s hits=%s x=%s y=%s dx=%s dy=%s'):format(saw.ended,saw.hits,saw.x,saw.y,saw.dx,saw.dy))
print('PASS aiming uses the locked enemy at commitment, later movement cannot bend the line; coincident target uses holder facing.')

for _,age in ipairs({2,8}) do
    f,c,h=scene();lock=f:enemy(450,0);local alternative=f:enemy(650,0);saw=assert(c.cast_spell(h,SPELL))
    f:step(age);c.remove(lock,'fixture');f:step(10)
    assert(saw.age==age+1 and saw.ended=='target_lost' and alternative.hits==0 and saw.hits==0)
end
f,c,h=scene();lock=f:enemy(230,0,10);local back=f:enemy(315,0);saw=assert(c.cast_spell(h,SPELL));f:step(20)
assert(saw.ended=='target_lost' and saw.hits==1 and back.hits==0 and math.abs(saw.x-182)<.01)
print('PASS original lock loss in either phase; a lethal strike on the lock closes at contact with no substitute or rear-target damage.')

for _,reason in ipairs({'left','source_dead','boss_entry','round_ended','restart'}) do
    f,c,h=scene();lock=f:enemy(350,0);saw=assert(c.cast_spell(h,SPELL));local weak=f:enemy(100,0,10)
    f.world.on_enemy_death=function(actor)
        assert(actor==weak)
        if reason=='left' then c.leave_seat(1,'fixture')
        elseif reason=='source_dead' then c.set_ghost(h,true)
        elseif reason=='boss_entry' then c.begin_boss()
        elseif reason=='round_ended' then c.finish_round()
        else c.clear(reason) end
    end
    f:step(15)
    local ends=f:records('BUZZ_END',SPELL)
    assert(saw.ended==reason and #ends==1 and ends[1].hits=='1' and lock.hits==0 and #c.buzzsaw.instances()==0)
end
print('PASS synchronous death callback release, ownership loss, boss, settlement and restart generate one final receipt and no later contacts.')

f,c,h=scene();lock=f:enemy(330,0,50000);c.set_autocast(true);f:step(110)
local starts=f:records('BUZZ_START',SPELL)
assert(#starts==3 and starts[1].tick==37 and starts[2].tick==73 and starts[3].tick==110)
local demo=fixture(false);assert(not demo.c.apply_upgrade(demo:hero(1),SPELL))
print('PASS natural 0.55/s casts at 37, 73, 110 ticks and full-version candidate gating.')
