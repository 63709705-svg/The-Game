local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local SPELL='SP_023'
local draws,sequence=0,{}
GameAPI=GameAPI or {}
GameAPI.get_random_int=function(lo,hi)
    assert(lo==1 and hi==6 and sequence[draws+1],'unexpected random draw')
    draws=draws+1;return sequence[draws]
end
local function scene(faces,bound,rocks)
    draws,sequence=0,faces
    local f=fixture(true,bound or 2000,rocks);local c=f.c;c.set_autocast(false)
    local h=f:hero(1);assert(c.apply_upgrade(h,SPELL))
    return f,c,h
end
local function near(x,y)return math.abs(x-y)<.001 end
for face=1,6 do
    local f,c,h=scene({face})
    local damage,radius=140*(30+20*face)/100,140*(80+8*(face-1))/100
    local core=f:enemy(360,0);local edge=f:enemy(360+radius,0);local off=f:enemy(360+radius+.1,0)
    local pass=f:enemy(160,0);local ally=f:hero(2,380,0)
    local objective=c.register_objective(unit(375,-35),'EV_002',1000)
    local protected=f:enemy(385,0);protected.unit.flags['无敌']=true
    local g=assert(c.cast_spell(h,SPELL))
    h.unit.p=point(180,80);h.unit.get_facing=function()return 180 end
    f:step(11)
    assert(not g.face and draws==0 and pass.hits==0 and core.hits==0 and g.x>350 and g.x<360)
    c.set_paused(true);f:step(15);assert(g.age==11 and draws==0 and not c.cast_spell(h,SPELL))
    c.set_paused(false);f:step(1)
    assert(g.face==face and draws==1 and g.stage=='settled' and core.hits==0)
    c.step();assert(draws==1 and g.age==12)
    f:step(6)
    assert(g.ended=='completed' and draws==1 and near(g.damage,damage) and near(g.radius,radius) and not g.fx)
    assert(near(core.unit.hp,10000-damage) and near(edge.unit.hp,10000-damage) and off.hits==0 and protected.hits==0)
    assert(pass.hits==0 and near(ally.unit.hp,100-damage*.1) and near(objective.unit.hp,1000-damage))
    assert(not c.resolve(g.key..'.t'..core.id,'spell',h,core,damage))
end
print('PASS all six actual engine-draw return values, native ownership, strict single draw, inclusive radius, ally/objective, invulnerability and no rolling-contact damage.')

local f,c,h=scene({6,1})
local peer=f:hero(2,0,550);assert(c.apply_upgrade(peer,SPELL))
while Build.spell_level(h.build,SPELL)<7 do assert(c.apply_upgrade(h,SPELL)) end
assert(Build.attune(h.build,SPELL,7,'EL_1'))
local first=assert(c.cast_spell(h,SPELL));local second=assert(c.cast_spell(peer,SPELL))
local hit=f:enemy(360,0)
local fresh=c.spell_stats(h,SPELL);assert(c.apply_upgrade(h,'UG_006') and c.apply_upgrade(h,'UG_007') and c.apply_upgrade(h,SPELL))
f:step(12)
assert(draws==2 and first.face==6 and second.face==1 and near(first.damage,fresh.damage*1.5) and near(first.radius,168))
assert(near(second.damage,70) and second.radius==112 and first.snapshot.element1=='EL_1' and not second.snapshot.element1)
f:step(1);assert(#c.elements.state(hit).burns==1)
c.leave_seat(1,'test');assert(first.ended=='left' and not first.fx and not second.ended)
f:step(5);assert(second.ended=='completed' and draws==2 and #c.dice.instances()==0)
print('PASS concurrent owners keep independent power/size/element snapshots and consume the synchronized stream in stable cast order.')

for _,terrain in ipairs({'wall','rock'}) do
    local rocks=terrain=='rock' and {{x=140,y=0,radius=30}} or nil
    f,c,h=scene({3},300,rocks)
    local g=assert(c.cast_spell(h,SPELL));f:step(12)
    assert(g.terrain==terrain and near(g.x,terrain=='wall' and 270 or 90) and near(g.y,0))
end
print('PASS ground movement truncates at walls and rock collisions with a 20-cm body radius.')

for _,age in ipairs({0,7,12,13}) do
    f,c,h=scene({4});local g=assert(c.cast_spell(h,SPELL));f:step(age);c.set_paused(true);c.clear('restart')
    assert(g.ended=='restart' and not g.fx and draws==(age>=12 and 1 or 0))
    local new=f:hero(1);c.set_autocast(false);assert(c.apply_upgrade(new,SPELL));assert(c.cast_spell(new,SPELL).id==1)
end
print('PASS cancelling before settlement consumes zero draws; paused reset releases rolling, settled and exploding dice and restores cast numbering.')

for _,reason in ipairs({'left','ghost','dead','boss_entry','round_ended','restart'}) do
    f,c,h=scene({6});local lethal=f:enemy(360,0,10);local spared=f:enemy(360,10)
    f.world.on_enemy_death=function(a)
        assert(a==lethal)
        if reason=='left' then c.leave_seat(1,'native')
        elseif reason=='ghost' then c.set_ghost(h,true)
        elseif reason=='dead' then h.unit:kill_by()
        elseif reason=='boss_entry' then c.begin_boss()
        elseif reason=='round_ended' then c.finish_round() else c.clear('restart') end
    end
    local g=c.cast_spell(h,SPELL);f:step(20)
    assert(lethal.hits==1 and spared.hits==0 and g.ended and not g.fx and #c.dice.instances()==0)
end
print('PASS synchronous death, departure, ghost, boss, settlement and restart can interrupt an explosion without stray damage.')
f,c,h=scene({3,6});c.set_autocast(true);f:step(190)
local starts=f:records('DICE_START',SPELL);assert(#starts==2 and starts[1].tick==80 and starts[2].tick==160 and draws==2)
local demo=fixture(false);local starter=demo:hero(1)
assert(not demo.c.apply_upgrade(starter,SPELL) and not demo.c.cast_spell(starter,SPELL))
print('PASS ordinary no-target rolls every four seconds and demo candidate pool unchanged.')
