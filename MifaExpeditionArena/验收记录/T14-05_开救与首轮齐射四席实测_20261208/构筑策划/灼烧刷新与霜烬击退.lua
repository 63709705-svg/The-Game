local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local orb='SP_003'
local function near(actual,expected)
    assert(math.abs(actual-expected)<.00001,('actual=%.9f expected=%.9f'):format(actual,expected))
end
local function attune(c,h,level,reverse)
    while Build.spell_level(h.build,orb)<7 do assert(c.apply_upgrade(h,orb)) end
    assert(Build.attune(h.build,orb,7,reverse and 'EL_4' or 'EL_1'))
    if level==14 then
        while Build.spell_level(h.build,orb)<14 do assert(c.apply_upgrade(h,orb)) end
        assert(Build.attune(h.build,orb,14,reverse and 'EL_1' or 'EL_4'))
    end
end
local function shape(actor)
    function actor.unit:get_collision_radius()return 10 end
    function actor.unit:set_point(p)self.p=p end
    return actor
end
local function fire(f,h,target)
    local p=target.unit:get_point()
    h.unit.p=point(p:get_x()-28,p:get_y())
    local before=target.unit.hp
    local shot=assert(f.c.cast_spell(h,orb,target))
    f:step(1)
    assert(shot.resolved)
    return before-target.unit.hp
end
local roll,nroll=1,0
GameAPI={get_random_int=function(lo,hi)assert(lo==1 and hi==100);nroll=nroll+1;return roll end}
do
    local f=fixture(false,2000);f.c.set_autocast(false)
    local p1,p2=f:hero(1),f:hero(2,-950,450)
    local enemy=shape(f:enemy(0,0,5000))
    attune(f.c,p1,14);attune(f.c,p2,7)
    assert(f.c.apply_upgrade(p1,'UG_009',1))
    near(fire(f,p1,enemy),34.5)
    roll=100
    near(fire(f,p1,enemy),23)
    near(fire(f,p2,enemy),16)
    local states=f.c.elements.state(enemy)
    assert(#states.burns==2 and nroll==2)
    near(states.burns[1].strength,11.5);near(states.burns[2].strength,16/3)
    assert(states.burns[1].source_id==1 and states.burns[1].expires==32 and states.burns[1].next_tick==11)
    assert(states.burns[2].source_id==2 and states.burns[2].expires==33 and states.burns[2].next_tick==13)
    local pos=enemy.unit.p:get_x()
    for tick=4,45 do
        local before=enemy.unit.hp
        f:step(1)
        local first=tick==11 or tick==21 or tick==31
        local peer=tick==13 or tick==23 or tick==33
        near(before-enemy.unit.hp,first and 11.5 or peer and 16/3 or 0)
        near(enemy.unit.p:get_x(),pos)
    end
    local ticks=f:records('ELEMENT_TICK')
    assert(#ticks==6 and nroll==2 and #f.c.elements.state(enemy).burns==0)
    for _,r in ipairs(ticks) do assert(tonumber(r.source)==(r.tick%10==1 and 1 or 2)) end
    assert(#f:records('ELEMENT_KNOCK')==2)
    print(('BURN P1 critical/ordinary 34.5/23, refreshed ticks 11,21,31 x11.5; P2 ordinary 16, ticks 13,23,33 x%.9f; independent states, %d crit rolls; HP=%.4f'):format(16/3,nroll,enemy.unit.hp))
end
for _,kind in ipairs({'open','wall','boss'}) do
    local f=fixture(false,300);f.c.set_autocast(false)
    local h=f:hero(1)
    attune(f.c,h,14,kind=='boss')
    local x=kind=='open' and 20 or 240
    local target=shape(kind=='boss' and f.c.register_boss(unit(x,0),5000) or f:enemy(x,0,5000))
    local sentinel=f:enemy(330,0,1000)
    local speed=target.unit:get_attr('移动速度')
    near(fire(f,h,target),23)
    local state=f.c.elements.state(target)
    local knock=state.last_knock
    assert(knock.reason==({open='clear',wall='wall',boss='boss_immune'})[kind])
    near(knock.distance,({open=120,wall=39.5,boss=0})[kind])
    near(target.unit.p:get_x(),x+knock.distance)
    near(state.slow_percent,kind=='boss' and 15 or 34)
    near(target.unit:get_attr('移动速度'),speed*(1-state.slow_percent/100))
    for i=1,3 do
        local before=target.unit.hp;f:step(10);near(before-target.unit.hp,23/3)
        near(target.unit.p:get_x(),x+knock.distance)
    end
    f:step(10);near(target.unit:get_attr('移动速度'),speed)
    assert(#f:records('ELEMENT_KNOCK')==1 and sentinel.unit.hp==1000 and target.unit.hp>4953.99)
    print(('FROSTASH %s direct=23 dot=%.9f x3 knock=%s %.3f cm slow=%d%% base=%.3f restored=%.3f beyond_wall_hp=1000'):format(
        kind,23/3,knock.reason,knock.distance,state.slow_percent,speed,target.unit:get_attr('移动速度')))
end
