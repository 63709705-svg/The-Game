local room,point=assert(loadfile('playtest_assets/test_companion_armor_offline.lua'))('fixtures_only')
local Relics=require 'mifa_relics'
local ITEM,EDGE,SCROLL='RL_023','RL_019','RL_016'
local function near(actual,expected,label)
    assert(type(actual)=='number' and math.abs(actual-expected)<.00001,
        ('%s: got %s, expected %.8f'):format(label,tostring(actual),expected))
end
local function speed(hero)return hero.unit:get_attr('移动速度') end

for _,maximum in ipairs({100,125,203.25}) do
    for _,v in ipairs({{60,30,0},{40,60,30},{20,90,60}}) do
        local threshold=maximum*v[1]/100
        near(Relics.backwater_points(threshold-.001,maximum),v[2],'below')
        near(Relics.backwater_points(threshold,maximum),v[2],('exact threshold %.9f / %.4f'):format(threshold,maximum))
        near(Relics.backwater_points(threshold+.001,maximum),v[3],'above')
    end
end
assert(Relics.backwater_points(0,100)==0 and Relics.backwater_points(4,0)==0 and Relics.backwater_points(130,100)==0)
print('PASS three maximum health values: exact 60/40/20 percent and 0.001 HP on each side; zero HP, zero maximum and overheal')

for _,n in ipairs({1,2}) do for _,path in ipairs({'natural','scroll_bonus','extra'}) do
    local f,c,h,g,natural,extra,pick=room(n)
    local holder=n
    local wants={[holder]=path=='natural' and ITEM or SCROLL}
    if n==2 then wants[1]='RL_014' end
    h[holder].unit:set_hp(25)
    natural('parent',wants)
    local parent_pool=f:records('RELIC_POOL')[holder]
    assert(parent_pool.pool:find(ITEM,1,true))
    f.roll='low'
    if path=='scroll_bonus' then f:choose_bonus(holder,ITEM) end
    for seat=1,n do pick(seat,wants[seat]) end
    if path=='extra' then
        assert(not g.has_relic(holder,ITEM))
        extra('parent',holder,ITEM)
        for seat=1,n do
            if seat==holder then pick(seat,ITEM) else pick(seat,nil,ITEM) end
        end
    end
    local awards={}
    for _,row in ipairs(f:records('RELIC_ACQUIRED')) do
        if row.option==ITEM then awards[#awards+1]=row end
    end
    assert(#awards==1 and awards[1].player==tostring(holder) and awards[1].origin==(path=='scroll_bonus' and path or 'choice'))
    near(h[holder].build.backwater_armor,60,'holder HUD state on acquisition')
    near(c.hero_armor(h[holder]),60,'immediate mitigation')
    if n==2 then assert(h[1].build.backwater_armor==nil and c.spell_stats(h[1]).backwater_armor==nil) end
end end
print('PASS solo and two seats: native reward logic grants RL_023 through ordinary, scroll bonus and extra chest. Already below 40% when acquired, one recipient immediately gets 60 armor')

local f,c,h,g,natural,extra,pick=room(2)
local owner,peer=h[1],h[2]
natural('back',{ITEM,'RL_014'});pick(1,ITEM);pick(2,'RL_014')
natural('edge',{EDGE,'RL_018'});pick(1,EDGE);pick(2,'RL_018')
local melee=f:enemy(0,30,1000)
local function stage(expect)
    near(owner.build.backwater_armor,expect,'HUD state')
    near(c.spell_stats(owner).backwater_armor,expect,'stats')
    near(c.hero_armor(owner),expect,'effective armor')
    near(speed(owner),200*(1-.0025*expect),'instant holder movement speed')
    near(c.spell_stats(owner).damage,10*(1+.01*expect),'instant spell damage')
    near(speed(peer),200,'unchanged peer speed');near(c.hero_armor(peer),0,'unchanged peer armor')
    assert(peer.build.backwater_armor==nil and c.spell_stats(peer).backwater_armor==nil)
end
local function hit(raw,before_tier,after_tier,key)
    stage(before_tier)
    local before=owner.unit:get_hp()
    assert(c.melee(melee,owner,raw,120,key))
    local actual=before-owner.unit:get_hp()
    near(actual,math.min(before,raw*.99^before_tier),'actual nonlethal damage')
    stage(after_tier)
    local r=f:records('HIT_RESOLVED');local fact=r[#r]
    near(tonumber(fact.backwater_armor) or 0,before_tier,'logged pre-hit armor')
    print(('MEASURE hit=%s before=%.6f raw=%.6f hp_lost=%.6f after=%.6f armor=%d->%d'):format(key,before,raw,actual,owner.unit:get_hp(),before_tier,after_tier))
end
hit(42,0,30,'enter60')
hit(31,30,60,'enter40')
hit(33,60,90,'enter20')
hit(3,90,90,'remain')
local hp=owner.unit:get_hp()
assert(not c.melee(melee,owner,3,120,'remain'))
near(owner.unit:get_hp(),hp,'repeated receipt')
local count=#f:records('BACKWATER_ARMOR')
for _=1,6 do c.refresh_armor_edges() end
assert(#f:records('BACKWATER_ARMOR')==count)
print('PASS four incoming hits in the same combat tick: each uses its pre-hit armor. Duplicate reject and repeated refresh leave HP, armor and speed unchanged')

-- Advance real periodic healing to the first HP above each tier, and verify
-- that the movement layer already updated when the combat tick returns.
assert(c.apply_upgrade(owner,'UG_002',1))
local transitions={}
local last=owner.build.backwater_armor
for i=1,3000 do
    f:step(1)
    local current=owner.build.backwater_armor
    if current~=last then
        transitions[#transitions+1]=current;stage(current)
        print(('MEASURE regen_tick=%d hp=%.6f tier=%d->%d speed=%.3f'):format(f.t,owner.unit:get_hp(),last,current,speed(owner)))
        last=current
    end
    if owner.unit:get_hp()==100 then break end
end
assert(table.concat(transitions,',')=='60,30,0' and owner.unit:get_hp()==100)
owner.regen=nil
hit(85,0,90,'cross_all')
local enemy=f:enemy(400,0,1000)
c.remove(melee,'clear_lane')
local shot=assert(c.cast_spell(owner,'SP_003',enemy))
owner.unit:set_hp(100);c.health_changed(owner);stage(0)
f:step(15)
near(enemy.unit:get_hp(),981,'in-flight cast retained pre-heal outgoing damage')
assert(not c.resolve(shot.key,'spell',owner,enemy,19))
local one=assert(c.cast_spell(owner,'SP_003',enemy));f:step(15)
near(enemy.unit:get_hp(),971,'next full-health cast returned to neutral')
assert(one.key~=shot.key)
print('PASS regen immediately retracts 90/60/30 armor and all movement modifiers; one hit crosses all tiers. In-flight 19 damage remains, the next actual hit deals 10')

-- Maximum-HP cards change both current and maximum. A contact in the same
-- combat tick must already use the updated ratio.
owner.unit:set_hp(60);c.health_changed(owner);stage(30)
assert(c.apply_upgrade(owner,'UG_001',1));stage(0)
local maximum=owner.unit:get_attr('最大生命')
owner.unit:set_hp(maximum*20/100);c.health_changed(owner);stage(90)
assert(c.set_ghost(owner,true) and owner.build.backwater_armor==nil);near(speed(owner),200,'ghost removes penalty')
assert(c.set_ghost(owner,false));stage(90)
local killer=f:enemy(0,30,1000)
assert(c.melee(killer,owner,2000,120));assert(owner.build.backwater_armor==nil);near(speed(owner),200,'death removes penalty')
function owner.unit:reborn(p) self.hp=maximum*.5;self.p=p end
assert(c.revive(owner,point(0,0)));stage(30)
c.finish_round();g.finish_round()
assert(owner.build.backwater_armor==nil);near(speed(owner),200,'settlement restores speed')
f.r=2;g.reset();c.clear('reset')
local fresh=f:hero(1);fresh.unit:set_hp(10)
assert(not g.has_relic(1,ITEM) and fresh.build.backwater_armor==nil);near(c.hero_armor(fresh),0,'fresh run')
print('PASS maximum-HP crossing, ghost, actual death and half-health revival, settlement and new-round cleanup')

f,c,h,g,natural,extra,pick=room(1)
owner=h[1]
for i,item in ipairs({ITEM,EDGE,'RL_018','RL_014'}) do
    natural('pickup'..i,{item});pick(1,item)
end
local function pickup(i,kind,roll)
    local orb=assert(g.on_enemy_death({id=100+i,kind=kind,team='enemy',round=1,life=1,death_recorded=true},0,0))
    local previous=GameAPI.get_random_int
    GameAPI.get_random_int=function(low,high)
        if low==1 and high==100 then return roll end
        return previous(low,high)
    end
    f.t=f.t+1;assert(g.try_pickup(orb.id,1))
    for _=1,8 do f.t=f.t+1;g.step(true) end
    GameAPI.get_random_int=previous
    assert(not g.try_pickup(orb.id,1))
end
local seen=0
f.world.on_shard_heal=function(seat,amount)
    assert(seat==1 and amount==1 and owner.build.backwater_armor==60)
    near(speed(owner),170,'immediate pickup recipient feedback')
    seen=seen+1
end
owner.unit:set_hp(20);c.health_changed(owner)
pickup(1,'EN_001',15)
assert(seen==1 and owner.unit:get_hp()==21 and g.state().level==1)
owner.unit:set_hp(35);c.health_changed(owner)
pickup(2,'EN_005',16)
assert(seen==1 and g.state().level==2 and owner.unit:get_hp()==45 and owner.build.backwater_armor==30)
near(speed(owner),185,'immediate level healing')
print('PASS shard heal 20->21 and level heal 35->45 update armor in the pickup/level tick; pickup notice observes the new speed before the next combat tick')

f,c,h,g,natural,extra,pick=room(2)
owner,peer=h[1],h[2]
for i,items in ipairs({{ITEM,'RL_014'},{EDGE,'RL_018'},{'RL_021','RL_020'}}) do
    natural('combo'..i,items);pick(1,items[1]);pick(2,items[2])
end
owner.unit:set_hp(20);c.health_changed(owner)
peer.unit.p=point(75,0);c.refresh_armor_edges()
near(c.hero_armor(owner),110,'90 backwater + 20 nearby')
near(speed(owner),145,'both armor sources')
near(c.spell_stats(owner).damage,21,'edge uses their sum once')
assert(c.leave_seat(2,'native_leave'));g.leave_seat(2)
near(c.hero_armor(owner),90,'after ally leaves');near(speed(owner),155,'remaining backwater speed')
owner.unit:set_hp(100);c.health_changed(owner)
near(c.hero_armor(owner),0,'after healing');near(speed(owner),200,'full restoration')
print('PASS stacked with companion and armor edge: 110 total armor, 21 damage and 145 cm/s. Ally leaves: 90 armor, 155 cm/s. Healing restores 0 armor and 200 cm/s')
