-- Normal combat dispatch, per-spell upgrades, element snapshots, native HP adapter and cleanup.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local SPELL='SP_009'
local function scene(bound)
    local f=fixture(true,bound or 2000)
    local c=f.c;c.set_autocast(false)
    local h=f:hero(1)
    assert(not c.apply_upgrade(h,'AU_077') and not c.apply_upgrade(h,'AU_076') and c.apply_upgrade(h,SPELL))
    return f,c,h
end
local function near(a,b)return math.abs(a-b)<.001 end
local f,c,h=scene()
local first=f:enemy(-360,0)
local edge=f:enemy(-360,144)
local front=f:enemy(200,0)
local ally=f:hero(2,-350,-60)
local objective=c.register_objective(unit(-380,80),'EV_002',1000)
local protected=f:enemy(-330,0);protected.unit.flags['无敌']=true
local shot=assert(c.cast_spell(h,SPELL));local leg=shot.nodes[1]
f:step(4)
h.unit.get_facing=function()return 90 end
h.unit.p=point(180,-200)
assert(c.apply_upgrade(h,'AU_076') and c.apply_upgrade(h,'AU_077') and c.apply_upgrade(h,SPELL))
c.set_paused(true);f:step(8)
assert(leg.age==4 and first.hits==0 and not c.cast_spell(h,SPELL))
c.set_paused(false);f:step(8)
assert(shot.ended=='completed' and #shot.nodes==1 and near(leg.x,-360) and near(leg.y,0))
assert(first.unit.hp==9851 and edge.unit.hp==9851 and near(ally.unit.hp,85.1) and objective.unit.hp==851 and protected.hits==0 and front.hits==0)
assert(not c.resolve(leg.key..'.t'..first.id,'spell',h,first,149))
f:step(5);assert(c.hexbomb.fx_count()==0)
print('PASS stationary launch, movement/turn after release, cast-time stats/imprints, exact radius boundary, ally/objective damage, pause and spent receipt rejection.')

f,c,h=scene();assert(c.apply_upgrade(h,'AU_077') and c.apply_upgrade(h,'AU_076'))
assert(not c.apply_upgrade(h,'AU_077') and not c.apply_upgrade(h,'AU_076'))
for _=2,7 do assert(c.apply_upgrade(h,SPELL)) end
assert(Build.attune(h.build,SPELL,7,'EL_1'))
local power=c.spell_stats(h,SPELL).damage
local overlap=f:enemy(-497,0)
local bounce=f:enemy(-600,0)
local left=f:enemy(-515.56,-155.56)
local right=f:enemy(-515.56,155.56)
shot=assert(c.cast_spell(h,SPELL));f:step(12)
assert(shot.impacts==1 and #shot.nodes==4 and overlap.hits==1 and bounce.hits==0 and left.hits==0)
assert(c.apply_upgrade(h,SPELL) and c.apply_upgrade(h,'UG_007'))
assert(#c.elements.state(overlap).burns==1)
f:step(8)
assert(shot.ended=='completed' and shot.impacts==4 and shot.hits==5)
for _,n in ipairs(shot.nodes) do assert(n.snapshot==shot.snapshot and n.snapshot.element1=='EL_1' and n.ended=='landed') end
assert(#c.elements.state(left).burns==1 and #c.elements.state(right).burns==1)
assert(near(bounce.unit.hp,10000-power*.75) and near(left.unit.hp,10000-power*.5) and near(right.unit.hp,10000-power*.5))
local hits=f:records('DAMAGE_APPLIED',SPELL)
local seen={}
for _,hit in ipairs(hits) do assert(not seen[hit.key]);seen[hit.key]=true end
assert(#hits==5 and hits[1].target==hits[2].target and #f:records('HEXBOMB_ARC',SPELL)==4)
f:step(30);assert(#f:records('HEXBOMB_ARC',SPELL)==4 and c.hexbomb.fx_count()==0)
print('PASS both imprints: original + one bounce + two split children only; all inherit original elements and damage, same target once per explosion, never recursive.')

f,c,h=scene(300);h.unit.p=point(-280,0);assert(c.apply_upgrade(h,'AU_077'))
shot=assert(c.cast_spell(h,SPELL));f:step(20)
assert(shot.ended=='completed' and shot.impacts==2 and shot.hits==0)
for _,n in ipairs(shot.nodes) do assert(n.tx>=-300 and n.tx< -299.95 and near(n.ty,0)) end
print('PASS boundary clamps parent and bounce landing inside arena; empty blasts can finish without targets.')

for _,reason in ipairs({'left','ghost','dead','boss_entry','round_ended','restart'}) do
    f,c,h=scene();assert(c.apply_upgrade(h,'AU_076'))
    local victim=f:enemy(-360,0,20)
    local spared=f:enemy(-390,10)
    f.world.on_enemy_death=function(a)
        assert(a==victim)
        if reason=='left' then c.leave_seat(1,'native_leave')
        elseif reason=='ghost' then c.set_ghost(h,true)
        elseif reason=='dead' then h.unit:kill_by()
        elseif reason=='boss_entry' then c.begin_boss()
        elseif reason=='round_ended' then c.finish_round()
        else c.clear('restart') end
    end
    shot=assert(c.cast_spell(h,SPELL));f:step(18)
    assert(shot.hits==1 and #shot.nodes==1 and spared.hits==0 and c.hexbomb.fx_count()==0)
    assert(shot.ended==(({ghost='source_dead',dead='source_dead'})[reason] or reason) and #f:records('HEXBOMB_END',SPELL)==1)
end
print('PASS synchronous lethal-hit callbacks: owner disconnect, ghost, native death, boss, settlement and restart cancel descendants and release effects.')

f,c,h=scene()
assert(c.apply_upgrade(h,'AU_076'))
shot=assert(c.cast_spell(h,SPELL))
f:step(12);assert(#shot.nodes==3 and shot.impacts==1)
c.set_paused(true);f:step(10)
assert(shot.nodes[2].age==0 and shot.nodes[3].age==0)
c.clear('restart')
local next_hero=f:hero(1);c.set_autocast(false)
assert(c.apply_upgrade(next_hero,SPELL));shot=assert(c.cast_spell(next_hero,SPELL));f:step(12)
assert(shot.ended=='completed' and shot.impacts==1 and shot.id==1)
print('PASS reset while children are paused; next expedition starts unpaused and IDs restart.')

f,c,h=scene();c.set_autocast(true);f:step(300)
local casts=f:records('HEXBOMB_START',SPELL)
assert(#casts==4)
for i,event in ipairs(casts) do assert(event.tick==math.ceil(i*20/.28)) end
local demo=fixture(false);local starter=demo:hero(1)
assert(not demo.c.apply_upgrade(starter,SPELL) and not demo.c.cast_spell(starter,SPELL))
print('PASS automatic 0.28 throws per second at ticks 72,143,215,286 even with no target; unchanged demo roster.')
