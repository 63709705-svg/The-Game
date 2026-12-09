-- Exercise the regular build, collision, native HP adapter and lifecycle used by SP_014.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local SPELL,IMPRINT='SP_014','AU_067'
local function scene()
    local f=fixture(true,10000)
    local h=f:hero(1)
    f.c.set_autocast(false)
    assert(not f.c.apply_upgrade(h,IMPRINT) and not f.c.cast_spell(h,SPELL))
    assert(f.c.apply_upgrade(h,SPELL))
    return f,f.c,h
end
for stacks=0,6 do
    local f,c,h=scene()
    for _=1,stacks do assert(c.apply_upgrade(h,IMPRINT)) end
    if stacks==6 then assert(not c.apply_upgrade(h,IMPRINT)) end
    local rows,aim={},nil
    for lane,angle in ipairs({-24,0,24}) do
        rows[lane]={}
        for depth=1,8 do
            local d=110+depth*67
            local a=f:enemy(d*math.cos(math.rad(angle)),d*math.sin(math.rad(angle)))
            rows[lane][depth]=a
            if lane==2 and depth==1 then aim=a end
        end
    end
    local gap=f:enemy(560*math.cos(math.rad(12)),560*math.sin(math.rad(12)))
    local g=assert(c.cast_spell(h,SPELL,aim))
    assert(#g.blades==3 and c.phantom.current(h)==g)
    f:step(13)
    for i,line in ipairs(rows) do
        assert(g.blades[i].hits==1+stacks and g.blades[i].ended=='target_cap')
        for depth,a in ipairs(line) do assert(a.unit.hp==10000-(depth<=1+stacks and 42 or 0)) end
    end
    assert(gap.unit.hp==10000 and #c.phantom.instances()==0)
    assert(#f:records('DAMAGE_APPLIED',SPELL)==3*(1+stacks))
end
print('PASS all seven penetration budgets, 3 distinct rays, independent ledgers, 24 ordered field targets, gap immunity and sixth-stack cap.')

local f,c,h=scene()
local g=assert(c.cast_spell(h,SPELL))
f:step(3)
c.set_paused(true);f:step(7)
assert(g.age==3 and math.abs(g.blades[2].x-180)<.001 and not c.cast_spell(h,SPELL),
    ('unexpected frozen fan age=%d x=%.4f'):format(g.age,g.blades[2].x))
c.set_paused(false);f:step(9)
assert(g.age==12 and g.ended=='range' and math.abs(g.blades[2].x-720)<.001 and not c.phantom.current(h))
for _,b in ipairs(g.blades) do assert(b.ended=='range' and b.hits==0) end
print('PASS empty-field casting, pause freezes flight, 720 cm maximum travel and empty cleanup.')

f,c,h=scene()
local behind=f:enemy(50,0)
local ahead=f:enemy(-380,0)
h.unit.get_facing=function()return 180 end
g=assert(c.cast_spell(h,SPELL,behind))
h.unit.get_facing=function()return 0 end
f:step(12)
assert(behind.hits==0 and ahead.hits==1 and g.blades[2].x < -350)
print('PASS opposite native facing, nearby rear target and explicit target do not steer the fan; turning after launch keeps all original directions.')

f,c,h=scene()
local peer=f:hero(2,100,0)
local first=f:enemy(155,0)
local twin=f:enemy(155,0)
local edge=c.register_objective(unit(210,22),'EV_002',550)
local outside_edge=f:enemy(210,22.01)
local aim=f:enemy(500,0)
local base=assert(c.cast_spell(h,SPELL,aim))
for _=1,3 do assert(c.apply_upgrade(h,IMPRINT)) end
assert(c.apply_upgrade(h,SPELL))
local boosted=assert(c.cast_spell(h,SPELL,aim))
assert(base.blades[2].cap==1 and boosted.blades[2].cap==4 and base.blades[2].damage==42 and math.abs(boosted.blades[2].damage-46.2)<.001)
f:step(12)
assert(math.abs(peer.unit.hp-(100-4.2-4.62))<.001 and first.hits==1 and twin.hits==1 and math.abs(edge.unit.hp-503.8)<.001
    and outside_edge.hits==0 and aim.hits==0)
local hits=f:records('PHANTOM_HIT',SPELL)
assert(#hits==5 and hits[3].target==tostring(first.id) and hits[4].target==tostring(twin.id))
assert(not c.resolve(boosted.blades[2].key..'.t'..edge.id,'spell',h,edge,46.2))
print('PASS launch snapshots, same-position tie ordered by actor ID, 10% allied damage, tangent objective hit, deduplication and surplus penetration rejection.')

f,c,h=scene()
peer=f:hero(2,0,350)
assert(c.apply_upgrade(peer,SPELL) and c.apply_upgrade(peer,IMPRINT))
local one=f:enemy(340,0)
local two=f:enemy(340,350)
local p1=assert(c.cast_spell(h,SPELL,one))
local p2=assert(c.cast_spell(peer,SPELL,two))
c.leave_seat(1,'native')
assert(p1.ended=='left' and not p2.ended and #c.phantom.instances()==1)
f:step(12)
assert(one.hits==0 and two.hits==1 and p2.ended and #c.phantom.instances()==0)
print('PASS two concurrent owners retain independent lifetime, penetration and hit attribution after one seat leaves.')

for _,stop in ipairs({'source_dead','ghost','boss_entry','round_ended','restart'}) do
    f,c,h=scene()
    local doomed=f:enemy(110,0,5)
    local next_target=f:enemy(116,0)
    assert(c.apply_upgrade(h,IMPRINT))
    g=assert(c.cast_spell(h,SPELL,doomed))
    f.world.on_enemy_death=function()
        if stop=='source_dead' then h.unit:kill_by()
        elseif stop=='ghost' then c.set_ghost(h,true)
        elseif stop=='boss_entry' then c.begin_boss()
        elseif stop=='round_ended' then c.finish_round()
        else c.clear('restart') end
    end
    f:step(4)
    assert(g.ended==(stop=='ghost' and 'source_dead' or stop) and next_target.hits==0
        and #c.phantom.instances()==0 and #f:records('PHANTOM_END',SPELL)==3)
end
print('PASS reentrant source death, ghost, boss entry, round settlement and restart stop remaining contacts and all sibling blades.')

f,c,h=scene()
aim=f:enemy(300,0)
c.set_autocast(true);f:step(200)
assert(#f:records('PHANTOM_START',SPELL)==math.floor(200*.75/20))
local demo=fixture(false);local starter=demo:hero(1)
assert(not demo.c.apply_upgrade(starter,SPELL) and not demo.c.apply_upgrade(starter,IMPRINT))
print('PASS 0.75/s baseline launch cadence and complete-edition spell/imprint eligibility.')
