-- Run from the project directory. All eligibility, cards, collision, HP and cleanup are production Lua.
package.path='maps/EntryMap/script/?.lua;'..package.path
arg=arg or {}
local Build=require 'mifa_spell_build'
local Combat=require 'mifa_combat'
local Progression=require 'mifa_progression'
local function noop() end
local function yes() return true end
local function no() return false end
local function point(x,y)
    local p={get_x=function() return x end,get_y=function() return y end};p.handle=p
    function p:get_point_offset_vector(degrees,length)
        local a=math.rad(degrees);return point(x+length*math.cos(a),y+length*math.sin(a))
    end
    return p
end
local function unit(x,y)
    local u={p=point(x,y),hp=100,exists=true,flags={}}
    u.event=function()return {remove=noop} end
    u.is_moving,u.can_walk_to,u.stop=no,yes,noop
    u.get_facing=function()return 0 end
    local base,bonus={},{}
    function u:get_attr(name,layer)
        if layer=='基础' then return base[name] or 100 end
        if layer=='增益' then return bonus[name] or 0 end
        return (base[name] or 100)+(bonus[name] or 0)
    end
    function u:set_attr(name,v,layer)
        local attributes=layer=='增益' and bonus or base
        attributes[name]=v
    end
    function u:add_attr(name,v,layer)
        self:set_attr(name,self:get_attr(name,layer)+v,layer)
    end
    function u:is_exist()return self.exists end
    function u:is_alive()return self.hp>0 end
    function u:kill_by()self.hp=0 end
    function u:remove()self.exists=false end
    function u:has_state(k)return self.flags[k]==true end
    function u:get_point()return self.p end
    function u:get_hp()return self.hp end
    function u:set_hp(v)self.hp=v end
    return u
end
local game_fx={}
y3={game={event=noop},player={with_local=noop},ui={display_message=noop},particle={create=function(options)
    local fx={alive=true,set_point=noop,set_facing=noop,set_scale=noop,set_height=noop,set_animation_speed=noop,options=options}
    function fx:remove()assert(self.alive);self.alive=false end
    game_fx[#game_fx+1]=fx
    return fx
end}}
local function fixture(expanded,bound,rocks)
    local f={t=0,r=1,events={}}
    bound=bound or 2000
    f.world={expanded_spells=expanded,tick=function()return f.t end,round=function()return f.r end,
        point=point,fx=1,layout={wall_thickness=20,boundary={{-bound,-bound},{bound,-bound},{bound,bound},{-bound,bound}},
            contains=function(x,y,rad)return math.abs(x)<=bound-rad and math.abs(y)<=bound-rad end,obstacles=rocks or {}},
        record=function(kind,body)
            local e={event=kind,tick=f.t};for k,v in body:gmatch('([%w_]+)=([^%s]+)') do e[k]=v end
            f.events[#f.events+1]=e
        end}
    f.c=Combat.new(f.world)
    function f:hero(id,x,y)return self.c.register_hero({id=id,unit=unit(x or 0,y or 0),player={is_alive=yes}})end
    function f:enemy(x,y,hp)return self.c.register_enemy(unit(x,y),'EN_001',hp or 10000)end
    function f:step(n)
        for _=1,n do self.t=self.t+1;self.c.step() end
    end
    function f:records(kind,spell)
        local out={};for _,e in ipairs(self.events) do if e.event==kind and (not spell or e.spell==spell) then out[#out+1]=e end end
        return out
    end
    return f
end
local function same(a,b)
    assert(#a==#b,('size %d/%d'):format(#a,#b))
    for i,v in ipairs(a) do assert(v==b[i],('element %d: %s/%s'):format(i,v,b[i])) end
end

if ...=='fixtures_only' then return fixture,unit,point end

-- Historical piercing range, with shared XP pickups and owner-only native reward choices.
local function progression(expanded)
    local f=fixture(expanded)
    local p1,p2=f:hero(1),f:hero(2,-1800,1700)
    local range_combat=require('mifa_spell_range_fixture').reward_combat(f.c,f.world.record)
    local xp=Progression.new(f.world,range_combat,{pace='tuned',card_roll=function() return 0 end})
    local serial=0
    local submit_level=dofile('playtest_assets/submit_level_card.lua')
    local function submit(seat,id)
        local s=xp.choice_state(seat)
        return submit_level(xp,seat,s,id)
    end
    for level=2,8 do
        while xp.state().level<level do
            serial=serial+1
            local drop=assert(xp.on_enemy_death({id=30+serial,kind='EN_005',team='enemy',round=1,life=1,death_recorded=true},0,0))
            f.t=f.t+1;assert(xp.try_pickup(drop.id,1))
            for _=1,8 do f.t=f.t+1;xp.step() end
        end
        local choices=xp.choice_state(1).choices
        local ids={};for _,card in ipairs(choices) do ids[#ids+1]=card.id end
        if level==3 and expanded then same(ids,{'SP_006','SP_007','SP_013'}) end
        if level==5 and expanded then same(ids,{'SP_013','SP_003','SP_006'}) end
        if level<6 or not expanded then assert(not submit(1,'SP_011')) end
        if expanded and (level==6 or level==7) then
            assert(submit(1,'SP_011'))
            assert(submit(2,level==6 and 'SP_003' or 'SP_007'))
        else
            assert(submit(1,ids[1]) and submit(2,ids[1]))
        end
    end
    if expanded then
        assert(Build.spell_level(p1.build,'SP_011')==2 and Build.spell_level(p2.build,'SP_011')==0)
        assert(#p1.build.slots==4 and not f.c.preview_upgrade(p1,'SP_007'))
    else assert(not f.c.preview_upgrade(p1,'SP_011') and not f.c.cast_spell(p1,'SP_011')) end
    f.c.clear('reset')
end
progression(false);progression(true)

local f=fixture(true)
local c=f.c
local h,ally=f:hero(1),f:hero(2,39,0)
c.set_autocast(false)
assert(not c.cast_spell(h,'SP_011'))
assert(c.apply_upgrade(h,'SP_011') and c.apply_upgrade(h,'AU_007') and c.apply_upgrade(h,'AU_008'))
local st=c.spell_stats(h,'SP_011')
assert(st.damage==140 and st.frequency==.44 and st.burst_count==1 and st.split_count==0 and st.radius==24)
local later,near,twin,mid,last=f:enemy(95,0),f:enemy(42,0),f:enemy(42,0),f:enemy(75,0),f:enemy(110,0)
local off,protected,aim=f:enemy(42,25),f:enemy(40,0),f:enemy(300,0)
protected.unit.flags['无敌']=true
local arrow=assert(c.cast_spell(h,'SP_011',aim))
aim.unit.p=point(300,450)
assert(c.apply_upgrade(h,'SP_011') and c.apply_upgrade(h,'UG_006'))
c.set_paused(true);for _=1,20 do c.step() end
assert(arrow.x==0 and ally.unit.hp==100 and not c.cast_spell(h,'SP_011',near))
c.set_paused(false);f:step(2)
local hits=f:records('DAMAGE_APPLIED','SP_011')
local ids={};for _,e in ipairs(hits) do ids[#ids+1]=tonumber(e.target);assert(e.key==arrow.key..'.t'..e.target) end
same(ids,{ally.id,near.id,twin.id,mid.id,later.id,last.id})
same({hits[1].tick,hits[2].tick,hits[3].tick,hits[4].tick,hits[5].tick,hits[6].tick},{1,1,1,1,2,2})
assert(ally.unit.hp==86 and near.unit.hp==9860 and twin.unit.hp==9860 and off.unit.hp==10000 and protected.unit.hp==10000)
assert(not c.resolve(arrow.key..'.t'..near.id,'spell',h,near,140))
assert(not c.resolve(arrow.key..'.t'..off.id,'spell',h,off,140))
near.unit.p=point(400,0)
f:step(13)
assert(#f:records('DAMAGE_APPLIED','SP_011')==6 and near.unit.hp==9860 and aim.unit.hp==10000)
assert(arrow.x==900 and arrow.y==0 and arrow.cancel_reason=='range' and #c.projectiles()==0)
assert(#f:records('ORB_SPLIT')==0 and #f:records('BURST_QUEUED')==0)
c.finish_round()

-- A second shot gets a new receipt, its launcher's new rank, and an independent elemental snapshot.
f=fixture(true);c=f.c;h=f:hero(1);c.set_autocast(false)
assert(c.apply_upgrade(h,'SP_011') and not c.cast_spell(h,'SP_011'))
local target=f:enemy(100,0)
local first=assert(c.cast_spell(h,'SP_011',target))
assert(c.apply_upgrade(h,'SP_011'))
local second=assert(c.cast_spell(h,'SP_011',target))
assert(first.key~=second.key and first.damage==140 and second.damage==154)
f:step(3);assert(target.unit.hp==9706 and target.hits==2)
for _=3,7 do assert(c.apply_upgrade(h,'SP_011')) end
assert(c.apply_upgrade(h,'UG_006') and Build.attune(h.build,'SP_011',7,'EL_1'))
local third=assert(c.cast_spell(h,'SP_011',target))
assert(math.abs(third.damage-246.4)<1e-7 and third.snapshot.element1=='EL_1')
f:step(3);assert(target.hits==3 and math.abs(target.unit.hp-(9706-246.4))<1e-6)
assert(#c.elements.state(target).burns==1)
c.finish_round()

-- Native damage events may change the caster's life or close the encounter synchronously.
for _,reason in ipairs({'left','source_dead','boss_entry','round_ended'}) do
    f=fixture(true);c=f.c;h=f:hero(1);ally=f:hero(2,30,0);c.set_autocast(false)
    local next_actor=f:enemy(46,0)
    assert(c.apply_upgrade(h,'SP_011'))
    f.world.on_friendly_fire=function()
        if reason=='left' then c.leave_seat(1,'test')
        elseif reason=='source_dead' then c.set_ghost(h,true);c.set_ghost(h,false)
        elseif reason=='boss_entry' then c.begin_boss()
        else c.finish_round() end
    end
    arrow=assert(c.cast_spell(h,'SP_011',next_actor));f:step(1)
    assert(arrow.cancel_reason==reason and #c.projectiles()==0 and not arrow.effect)
    assert(next_actor.hits==0 and ally.hits==1)
    c.clear('reset')
end

-- Contacts tied with solid terrain stop at the solid boundary, including rocks and world walls.
for _,rock in ipairs({true,false}) do
    f=fixture(true,300,rock and {{x=100,y=0,radius=20}} or {})
    c=f.c;h=f:hero(1);c.set_autocast(false);assert(c.apply_upgrade(h,'SP_011'))
    local stop=rock and 56 or 266
    local first,tie,behind=f:enemy(40,0),f:enemy(stop+24,0),f:enemy(stop+28,0)
    arrow=assert(c.cast_spell(h,'SP_011',behind));f:step(10)
    assert(arrow.cancel_reason==(rock and 'rock' or 'wall') and math.abs(arrow.x-stop)<1e-7)
    assert(first.unit.hp==9860 and tie.unit.hp==10000 and behind.unit.hp==10000)
    c.finish_round()
end

-- Explicit source removal, death, ghost/rescue, round transition, and restart.
for _,reason in ipairs({'left','ghost','death','boss_entry','round_ended','reset'}) do
    f=fixture(true);c=f.c;h=f:hero(1);c.set_autocast(false)
    local target=f:enemy(200,0)
    assert(c.apply_upgrade(h,'SP_011'));arrow=assert(c.cast_spell(h,'SP_011',target))
    if reason=='left' then assert(c.leave_seat(1,'offline'))
    elseif reason=='ghost' then assert(c.set_ghost(h,true) and c.set_ghost(h,false))
    elseif reason=='death' then assert(c.resolve('r1.testDeath','melee',target,h,1000,500))
    elseif reason=='boss_entry' then c.begin_boss()
    elseif reason=='round_ended' then c.finish_round()
    else c.clear('reset') end
    f:step(8)
    local expected=(reason=='ghost' or reason=='death') and 'source_dead' or reason
    assert(arrow.cancel_reason==expected and target.unit.hp==10000 and #c.projectiles()==0,reason)
    c.clear('reset');f.r,f.t=2,0;h=f:hero(1)
    assert(Build.spell_level(h.build,'SP_011')==0 and not c.cast_spell(h,'SP_011'))
    c.clear('reset')
end
f=fixture(true);c=f.c;h=f:hero(1);assert(c.apply_upgrade(h,'SP_011'));f:enemy(320,0,100000)
f:step(200);local starts={}
for _,e in ipairs(f:records('CAST_COMMITTED','SP_011')) do starts[#starts+1]=e.tick end
same(starts,{46,91,137,182})
c.finish_round()
for _,fx in ipairs(game_fx) do assert(not fx.alive,'orphaned FX') end
print('PASS historical damage range level 6/7 ownership and four slots; original base pool and level 3/5 cardinal offers.')
print('PASS straight swept missile: 6 contacts in path-distance/actor-ID order in 2 ticks, once per actor; enemy 140 and ally 14; no homing; full range 900 cm; terrain wins ties.')
print('PASS separate shots independently applied 140 and 154 HP; level 7 with power rank 1 applied 246.4 and ignited. Four synchronous source/encounter closures stopped the remainder of the segment.')
print('PASS pause, ghost/rescue, real death, departure, boss entry, settlement, reset and full effect release. Automatic starts in 200 ticks: 46, 91, 137, 182.')
