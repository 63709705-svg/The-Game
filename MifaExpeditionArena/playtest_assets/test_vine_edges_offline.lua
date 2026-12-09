local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local SPELL='SP_022'
local function scene()
    local f=fixture(true,3000);f.c.set_autocast(false)
    local h=f:hero(1)
    assert(f.c.apply_upgrade(h,SPELL))
    return f,f.c,h
end
local f,c,h=scene()
local ally=f:hero(2,12,0);local prop=c.register_objective(unit(10,0),'EV_002',10000)
local guard=f:enemy(-6,0);guard.unit.flags['无敌']=true
local first=f:enemy(-100,0);local tie=f:enemy(100,0);local boundary=f:enemy(0,300);local outsider=f:enemy(0,-300.1)
local v=assert(c.cast_spell(h,SPELL))
assert(v.x==0 and v.y==0 and v.radius==300 and v.age==0)
f:step(14);assert(v.hits==0)
f:step(1);assert(first.hits==1 and tie.hits==0 and v.flash.target==first.id)
local key=f:records('VINE_HIT',SPELL)[1].hitkey
assert(not c.resolve(key,'spell',h,first,119))
c.set_paused(true);f:step(18);assert(v.age==15 and v.flash and not c.cast_spell(h,SPELL))
c.set_paused(false);f:step(3);assert(not v.flash)
first.unit.p=point(330,0);tie.unit.p=point(335,0)
h.unit.p=point(0,-170)
f:step(12);assert(boundary.hits==1 and outsider.hits==0)
boundary.unit.p=point(0,300.1);f:step(15);assert(v.hits==2 and v.x==0 and v.y==0)
tie.unit.p=point(100,0);f:step(55)
assert(v.age==100 and v.ended=='expired' and not v.flash and #c.vine.instances()==0)
assert(tie.hits==3 and ally.hits==0 and h.hits==0 and prop.hits==0 and guard.hits==0 and outsider.hits==0)
local pulses=f:records('VINE_ATTACK',SPELL)
local ages={15,30,45,60,75,89}
assert(#pulses==#ages)
for i,age in ipairs(ages) do assert(tonumber(pulses[i].age)==age) end
print('PASS independently rooted clock, six due attacks, empty slot, deterministic equal-distance tie, 300 cm inclusive edge, owner walks away, no allied/objective hits or duplicate damage.')

f,c,h=scene()
local t=f:enemy(30,20);local p=f:hero(2,100,0);assert(c.apply_upgrade(p,SPELL))
local a=assert(c.cast_spell(h,SPELL));assert(c.apply_upgrade(h,SPELL))
local b=assert(c.cast_spell(h,SPELL));local other=assert(c.cast_spell(p,SPELL))
f:step(15);assert(t.hits==3 and math.abs(t.unit.hp-(10000-119-130.9-119))<.01)
assert(a.key~=b.key and b.key~=other.key)
assert(c.leave_seat(1,'fixture') and a.ended=='left' and b.ended=='left' and #c.vine.instances()==1)
f:step(15);assert(other.hits==2 and t.hits==4)
c.finish_round();assert(other.ended=='round_ended' and not other.flash)
print('PASS multiple plants from one owner snapshot independent ranks, both seats attack; departing holder removes only their own plants.')

for _,reason in ipairs({'left','source_dead','boss_entry','round_ended','restart'}) do
    f,c,h=scene();local doomed=f:enemy(55,0,2);local survivor=f:enemy(120,10)
    v=assert(c.cast_spell(h,SPELL))
    f.world.on_enemy_death=function(target)
        assert(target==doomed)
        if reason=='left' then c.leave_seat(1,'fixture')
        elseif reason=='source_dead' then c.set_ghost(h,true)
        elseif reason=='boss_entry' then c.begin_boss()
        elseif reason=='round_ended' then c.finish_round()
        else c.clear(reason) end
    end
    f:step(35)
    local ends=f:records('VINE_END',SPELL)
    assert(v.ended==reason and #ends==1 and ends[1].hits=='1' and survivor.hits==0 and not v.flash and #c.vine.instances()==0)
end
print('PASS lethal native damage can interrupt plants synchronously on departure, ghost, boss, finish or restart; one final hit and no retained vine.')

f,c,h=scene();c.set_autocast(true);f:step(223)
local all=f:records('VINE_START',SPELL)
assert(#all==3 and all[1].tick==75 and all[2].tick==149 and all[3].tick==223)
local demo=fixture(false);assert(not demo.c.apply_upgrade(demo:hero(1),SPELL))
print('PASS natural 0.27/s planting at ticks 75, 149 and 223, including an empty arena; full-version candidate only.')
