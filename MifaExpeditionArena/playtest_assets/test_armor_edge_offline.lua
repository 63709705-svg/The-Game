local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Relics=require 'mifa_relics'
local Progression=require 'mifa_progression'
local Road=require 'mifa_road'
local Stride=require 'mifa_duo_stride'
local ITEM='RL_019'
local reference_pool={'RL_004','RL_005','RL_014','RL_016','RL_017','RL_018','RL_019'}
local whole=table.concat(reference_pool,',')
for _,id in ipairs(reference_pool) do assert(Relics.cards[id]) end
GameAPI={get_random_int=function(low,high)return high end}
local function near(actual,expected,label)
    assert(type(actual)=='number' and math.abs(actual-expected)<.0001,
        ('%s: got %s, expected %.6f'):format(label,tostring(actual),expected))
end
local function arena(count)
    local f=fixture(true,5000)
    local heroes={}
    for i=1,count do
        local h=f:hero(i,i==1 and 0 or -1000,0)
        heroes[i]=h
        h.unit:set_attr('移动速度',200,'基础')
        h.unit.get_id=function()return i end
    end
    local g=Progression.new(f.world,f.c,{relic_pool=reference_pool,card_roll=function()return 0 end,
        relic_roll=function(low,high)return f.remove_last and high or low end})
    f.world.request_extra_chest=function()return true,'reserved' end
    f.c.set_autocast(false)
    local function chest(name,parent)
        assert(g.on_chest_open({round=f.r,tick=f.t,id=name,opener=1,source=parent and 'extra' or 'natural',parent_id=parent}))
        g.activate_pending()
    end
    local function pick(seat,id)
        local s=g.choice_state(seat)
        assert(g.submit(seat,s.round,s.batch_id,s.reward_id,id,'ui',s.revision))
        return s
    end
    return f,f.c,heroes,g,chest,pick
end

local f,c,h,g,chest,pick=arena(1)
-- The first solo offer is 016/018/019. Select 016 and let the bonus choose the last entry.
chest('solo')
assert(f:records('RELIC_POOL')[1].pool=='RL_004,RL_005,RL_014,RL_016,RL_018,RL_019')
f.remove_last=true;pick(1,'RL_016')
assert(g.has_relic(1,ITEM) and f:records('RELIC_SCROLL_BONUS')[1].option==ITEM)
chest('solo_extra','solo')
assert(f:records('RELIC_POOL')[2].pool=='RL_004,RL_005,RL_014,RL_018')
print('PASS seven-entry reference catalog: solo legal six, scroll awards RL_019 once and removes scroll/owned armor edge from extra pool')

f,c,h,g,chest,pick=arena(2)
chest('duo')
local owner,ally=h[1],h[2]
local before=Build.stats(owner.build,'SP_003').damage
assert(f:records('RELIC_POOL')[1].pool==whole and f:records('RELIC_POOL')[2].pool==whole)
local first=pick(1,ITEM);pick(2,'RL_018')
local ok,why=g.submit(1,first.round,first.batch_id,first.reward_id,ITEM,'ui',first.revision)
assert(ok and why=='already_submitted' and #f:records('RELIC_ACQUIRED')==2)
local function speed(h)return h.unit:get_attr('移动速度') end
local function measure(armor,expected_base,spell)
    spell=spell or 'SP_003'
    c.refresh_armor_edges()
    local stats=c.spell_stats(owner,spell)
    near(stats.armor_edge_armor,armor,'published armor')
    near(stats.armor_edge_damage_pct,armor,'damage percent')
    near(stats.armor_edge_move_pct,-math.min(100,armor*.25),'movement percent')
    near(stats.damage,expected_base*(1+armor/100),'damage')
end
measure(0,before);near(speed(owner),200,'zero armor')
assert(c.apply_upgrade(ally,'UG_003',2))
near(c.spell_stats(ally,'SP_003').damage,before,'non-owner damage');near(speed(ally),200,'non-owner speed')
for _,level in ipairs({1,2,3}) do assert(c.apply_upgrade(owner,'UG_003',level)) end
measure(16+26+36,before);near(speed(owner),161,'78 armor')
owner.build.permanent_rank=2
assert(c.apply_upgrade(owner,'UG_006',2))
local researched=Build.stats(owner.build,'SP_003',0)
assert(researched.permanent_percent==12 and researched.damage>before*1.12)
measure(78,researched.damage)
-- The defensive armor layer continues to mitigate input damage. The build has two independent outgoing multipliers.
local foe=f:enemy(90,0,20000)
local hp=owner.unit:get_hp()
assert(c.melee(foe,owner,20,150));near(hp-owner.unit:get_hp(),20*.99^78,'incoming')
local function fire(spell)
    local hp0=foe.unit:get_hp()
    assert(c.cast_spell(owner,spell,foe));f:step(2)
    return hp0-foe.unit:get_hp()
end
near(fire('SP_003'),researched.damage*1.78,'outgoing direct damage')
for _=2,7 do assert(c.apply_upgrade(owner,'SP_003')) end
assert(Build.attune(owner.build,'SP_003',7,'EL_1'))
local base7=Build.stats(owner.build,'SP_003',0).damage
assert(c.cast_spell(owner,'SP_003',foe))
assert(c.apply_upgrade(owner,'UG_003',1))
local old_hp=foe.unit:get_hp()
f:step(2);near(old_hp-foe.unit:get_hp(),base7*1.78,'in-flight snapshot')
f:step(30);near(old_hp-foe.unit:get_hp(),base7*1.78*2,'original burn across three pulses')
measure(94,base7);near(speed(owner),153,'rebalanced speed')
print('PASS natural chest receipts, duplicate claims, two seats, 0/16+26+36/94 armor; incoming mitigation, permanent +12% and general damage, in-flight bolt and three burn pulses inherit exactly one multiplier')

assert(c.apply_upgrade(owner,'SP_018') and c.apply_upgrade(owner,'AU_044'))
foe.unit.p=point(2000,0)
measure(94,base7)
local radius=c.spell_stats(owner,'SP_018').radius
foe.unit.p=point(radius,0)
measure(114,base7)
near(speed(owner),143,'lamp on radius')
local foe2=f:enemy(40,0,1000)
c.remove(foe,'test_death')
measure(114,base7)
c.remove(foe2,'test_death')
measure(94,base7)
local pulse_target=f:enemy(90,0,20000)
local hp0=pulse_target.unit:get_hp()
local raw=Build.stats(owner.build,'SP_018',0).damage
local pulse=assert(c.cast_spell(owner,'SP_018'))
near(hp0-pulse_target.unit:get_hp(),raw*2.14,'area pulse +114%')
local after_pulse=pulse_target.unit:get_hp()
assert(not c.area_hit(pulse,1,pulse_target,pulse.damage))
near(pulse_target.unit:get_hp(),after_pulse,'no replayed area damage')
assert(c.apply_upgrade(owner,'UG_009',1))
GameAPI.get_random_int=function(low,high)assert(low==1 and high==100);return 1 end
assert(c.resolve('edge_raw_probe','spell',owner,pulse_target,100))
near(after_pulse-pulse_target.unit:get_hp(),100*2.14*1.5,'raw spell then crit')
assert(not c.resolve('edge_raw_probe','spell',owner,pulse_target,100))
c.remove(pulse_target,'clear_after_measuring')
print('PASS area damage and raw spell with guaranteed crit receive one armor multiplier, duplicate contacts pay nothing')
-- A finished objective and team level can be accumulated before the personal relic is obtained.
g.on_event_success{event='EV_002',round=f.r,tick=f.t}
g.on_event_success{event='EV_002',round=f.r,tick=f.t}
Relics.on_level(owner,3);Relics.on_level(owner,3)
owner.build.relics.RL_004=true;owner.build.relics.RL_005=true
measure(107,base7)
near(speed(owner),146.5,'one objective + team level three')
local previous=#f:records('ARMOR_EDGE')
for _=1,30 do c.refresh_armor_edges() end
assert(#f:records('ARMOR_EDGE')==previous)
print('PASS live armor: lamp edge +20 once for any number of enemies, last one removed restores; one completed objective +10 and team level 3 contribute +3; unchanged refresh does not accumulate')

-- Exercise the production road and stride modules in arena order, with an independently-owned slow.
local road,stride=Road.new(f.world,c),Stride.new(f.world,c)
local function site(want)
    for x=-3800,3800,100 do for y=-3800,3800,100 do
        if Road.contains(x,y)==want and Road.contains(x+120,y)==want and Road.contains(x+121,y)==want then return x,y end
    end end
    error('no road fixture')
end
local function position(x,y,distance)
    owner.unit.p,ally.unit.p=point(x,y),point(x+distance,y)
end
local function step()
    f.t=f.t+1
    road.step();c.refresh_armor_edges();stride.step()
end
local offx,offy=site(false)
local onx,ony=site(true)
ally.build.relics.RL_017=true
assert(c.apply_upgrade(owner,'UG_005',1))
position(offx,offy,121);step();near(speed(owner),216*.7325,'haste')
position(onx,ony,121);step();near(speed(owner),266*.7325,'road')
position(onx,ony,120);step();near(speed(owner),266*.7325*1.25,'stride')
owner.unit:add_attr('移动速度',-20,'增益')
for _=1,10 do step();near(speed(owner),246*.7325*1.25,'slow and stride stable') end
local actual=speed(owner)
print(('MEASURE 107 armor with haste, road, ally stride and -20 slow = %.6f (246 x .7325 x 1.25)'):format(actual))
owner.unit:add_attr('移动速度',20,'增益')
position(offx,offy,121)
for _=1,21 do step() end
near(speed(owner),216*.7325*1.25,'road linger ended')
for _=1,100 do step() end
near(speed(owner),216*.7325,'stride expired')
-- Four +50 cards and two +36 cards give 379 armor out of the lamp, 399 inside it.
for _=1,4 do assert(c.apply_upgrade(owner,'UG_003',4)) end
for _=1,2 do assert(c.apply_upgrade(owner,'UG_003',3)) end
local nearby=f:enemy(offx+40,offy,1000)
measure(399,base7);near(speed(owner),.54,'399 armor')
Relics.on_level(owner,4);measure(400,base7);near(speed(owner),0,'400 armor')
Relics.on_level(owner,5);measure(401,base7);near(speed(owner),0,'401 armor')
c.remove(nearby,'last_lamp_enemy');measure(381,base7);near(speed(owner),10.26,'lamp release')
while f.t<stride.state(2).ready_at do step() end
position(offx,offy,120);step();near(speed(owner),10.26*1.25,'return to stride')
owner.build.relics[ITEM]=nil;step();near(speed(owner),216*1.25,'release only relic speed')
near(c.spell_stats(owner,'SP_003').damage,base7,'release only relic damage')
owner.build.relics[ITEM]=true;step();near(speed(owner),10.26*1.25,'reacquired during stride')
c.set_ghost(owner,true);step();near(speed(owner),216,'ghost release')
c.set_ghost(owner,false);step();near(speed(owner),10.26,'living again')
assert(c.leave_seat(1,'native_leave'));step();near(speed(owner),216,'leave release')
g.finish_round();f.r=2;g.reset();c.clear('reset');f.t=0
local fresh=f:hero(1);fresh.unit:set_attr('移动速度',200,'基础');c.refresh_armor_edges()
assert(not g.has_relic(1,ITEM))
near(speed(fresh),200,'new round');near(c.spell_stats(fresh,'SP_003').damage,before,'new round damage')
print('PASS 399/400/401 armor with zero-armor speed 216 gives 0.54/0/0; leaving lamp removes 20 armor and restores 10.26; 401 armor still yields +401% damage. Removing relic preserves haste and active stride; ghost/rescue, leave and restart clean')

local OfferSeed=require 'mifa_relic_offer_seed'
local seed=19
y3.math={get_random_seed=function()return seed end}
y3.game.set_random_seed=function(value)seed=value end
GameAPI.get_random_int=function(low,high)
    seed=(1103515245*seed+12345)&0x7fffffff
    return low+seed%(high-low+1)
end
for count=1,2 do
    f,c,h=arena(count)
    g=Progression.new(f.world,c,{})
    local ctx={combat=c,growth=g,expected_players=count}
    for seat=1,count do
        local previous=seed
        local chosen=OfferSeed.for_owner(ctx,seat,'RL_018')
        assert(seed==previous)
        y3.game.set_random_seed(chosen)
        assert(g.on_chest_open{round=f.r,tick=f.t,id='field'..seat,source='natural'})
        g.activate_pending()
        for i=1,count do
            local s=g.choice_state(i)
            local option
            for _,card in ipairs(s.choices) do
                if i==seat and card.id=='RL_018' or i~=seat and card.id~='RL_018' and card.id~='RL_016' then option=card.id;break end
            end
            assert(option and g.submit(i,s.round,s.batch_id,s.reward_id,option,'ui',s.revision))
        end
        assert(g.has_relic(seat,'RL_018'))
    end
end
print('PASS shard-room seed finder against current live catalog: single/dual-seat and second-owner partial inventory, unchanged pre-search RNG and real award within 1/2 boxes')
