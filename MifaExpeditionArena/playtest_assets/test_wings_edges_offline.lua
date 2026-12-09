-- Run with the real combat, casting, native damage adapter and lifecycle code.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local SPELL='SP_004'
local function scene()
    local f=fixture(true,10000)
    local hero=f:hero(1)
    f.c.set_autocast(false)
    assert(f.c.apply_upgrade(hero,SPELL))
    return f,f.c,hero
end

local f,c,h=scene()
local first=f:enemy(180,0)
local tie=f:enemy(0,180)
local second=f:enemy(420,0)
local third=f:enemy(460,0)
local ally=f:hero(2,80,0)
local objective=c.register_objective(unit(20,0),'EV_002',1000)
local protected=f:enemy(10,0)
protected.unit.flags['无敌']=true
local w=assert(c.cast_spell(h,SPELL))
assert(w.target==first and w.hits==0 and w.range==800)
f:step(1);assert(w.x==60 and w.age==1 and first.hits==0)
c.step();assert(w.x==60 and w.age==1)
f:step(2);assert(first.unit.hp==9835 and w.target==second and w.x==180)
f:step(4);assert(second.unit.hp==9835 and w.target==third)
f:step(1);assert(third.unit.hp==9835 and w.ended=='target_cap' and #c.wings.instances()==0)
assert(tie.hits==0 and ally.hits==0 and objective.hits==0 and protected.hits==0)
local hits=f:records('DAMAGE_APPLIED',SPELL)
assert(#hits==3)
for i,r in ipairs(hits) do
    assert(r.key==w.key..'.t'..r.target and tonumber(r.visit)==i)
    assert(not c.resolve(r.key,'spell',h,first,165))
end
print('PASS nearest living enemies, stable ID tie, exactly 60 cm per tick, three actual 165 HP hits in route order, allies/objectives untouched.')

for _,lost in ipairs({'killed','removed','invulnerable','out_of_range'}) do
    f,c,h=scene()
    local doomed=f:enemy(180,0)
    local replacement=f:enemy(60,320)
    w=assert(c.cast_spell(h,SPELL));f:step(1)
    if lost=='killed' then assert(c.resolve('fixture','spell',h,doomed,10000))
    elseif lost=='removed' then c.remove(doomed,'fixture')
    elseif lost=='invulnerable' then doomed.unit.flags['无敌']=true
    else doomed.unit.p=point(-900,0) end
    f:step(1)
    assert(w.target==replacement and w.x==60 and w.y==60 and w.hits==0)
    local locks=f:records('WINGS_LOCK',SPELL)
    assert(#locks==2 and locks[2].reason=='target_lost' and tonumber(locks[2].previous)==doomed.id)
    f:step(5);assert(w.hits==1 and replacement.unit.hp==9835 and w.ended=='no_target')
    assert(#f:records('WINGS_HIT',SPELL)==1 and #f:records('WINGS_END',SPELL)==1)
end
print('PASS loss during flight: death/removal/invulnerability/range exit all redirect before moving, with no phantom hit or quota spent; no eligible target ends immediately.')

f,c,h=scene()
local far=f:enemy(800.01,0)
assert(not c.cast_spell(h,SPELL) and #c.wings.instances()==0)
far.unit.p=point(800,0)
local onward=f:enemy(1600,0)
w=assert(c.cast_spell(h,SPELL))
f:step(14);assert(w.target==onward and w.x==800 and far.hits==1)
f:step(14);assert(w.ended=='no_target' and onward.hits==1 and w.age==28)
f,c,h=scene()
local last=f:enemy(850,0)
assert(not c.cast_spell(h,SPELL) and c.apply_upgrade(h,'UG_007'))
w=assert(c.cast_spell(h,SPELL))
assert(w.target==last and w.range==896)
assert(c.apply_upgrade(h,'UG_007') and w.range==896)
f:step(1);c.remove(last,'fixture');f:step(1)
assert(w.ended=='no_target' and w.hits==0 and w.age==2 and w.x==60)
print('PASS exact 800 cm boundary for each jump, 896 cm upgraded range snapshot, and last-target removal ends before any more travel or damage.')

f,c,h=scene()
local runner=f:enemy(0,300)
w=assert(c.cast_spell(h,SPELL))
f:step(2);assert(w.age==2 and w.y==120)
c.set_paused(true);f:step(12)
assert(w.y==120 and w.age==2 and not c.cast_spell(h,SPELL))
c.set_paused(false)
for i=3,40 do runner.unit.p=point(w.x+300,w.y);f:step(1) end
assert(w.age==40 and w.ended=='expired' and w.hits==0 and not c.wings.current(h))
print('PASS live steering and 40 effective ticks of flight; pause freezes age, location and damage, timeout leaves no instance.')

f,c,h=scene()
local target=f:enemy(240,0)
local peer=f:hero(2,300,100)
assert(c.apply_upgrade(peer,SPELL))
for _=2,7 do assert(c.apply_upgrade(h,SPELL)) end
assert(Build.attune(h.build,SPELL,7,'EL_1'))
local a=assert(c.cast_spell(h,SPELL))
assert(c.apply_upgrade(h,SPELL))
local b=assert(c.cast_spell(h,SPELL))
local p=assert(c.cast_spell(peer,SPELL))
assert(a.id~=b.id and a.id~=p.id and c.wings.current(h)==b and #c.wings.instances()==3)
f:step(4)
assert(a.ended=='no_target' and b.ended=='no_target' and p.ended=='no_target')
assert(target.hits==3 and math.abs(target.unit.hp-(10000-264-280.5-165))<.001)
assert(a.snapshot.element1=='EL_1' and p.snapshot.element1==nil and #c.elements.state(target).burns>0)
print('PASS concurrent casts and two holders keep private visited sets, independent elemental snapshots and level-adjusted damage.')

for _,reason in ipairs({'left','ghost','dead','boss_entry','round_ended','restart'}) do
    f,c,h=scene()
    local doomed=f:enemy(60,0,10)
    local survivor=f:enemy(100,0)
    w=assert(c.cast_spell(h,SPELL))
    f.world.on_enemy_death=function(actor)
        assert(actor==doomed)
        if reason=='left' then c.leave_seat(1,'native_leave')
        elseif reason=='ghost' then c.set_ghost(h,true)
        elseif reason=='dead' then h.unit:kill_by()
        elseif reason=='boss_entry' then c.begin_boss()
        elseif reason=='round_ended' then c.finish_round()
        else c.clear('restart') end
    end
    f:step(4)
    assert(w.ended==(({ghost='source_dead',dead='source_dead'})[reason] or reason))
    assert(w.hits==1 and survivor.hits==0 and #c.wings.instances()==0 and #f:records('WINGS_END',SPELL)==1)
end
print('PASS death-hit reentrancy: disconnect, ghost, native caster death, boss entry, settlement and restart cause no later damage.')

f,c,h=scene()
f:enemy(700,0)
c.set_autocast(true);f:step(125)
local casts=f:records('WINGS_START',SPELL)
assert(#casts==2 and casts[1].tick==50 and casts[2].tick==100)
local demo=fixture(false);local starter=demo:hero(1)
assert(not demo.c.apply_upgrade(starter,SPELL) and not demo.c.cast_spell(starter,SPELL))
print('PASS natural scheduler at 0.4 casts/second on ticks 50 and 100; no exposure in demo mode.')
