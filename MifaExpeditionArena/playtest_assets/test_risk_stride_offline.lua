local room,point=assert(loadfile('playtest_assets/test_companion_armor_offline.lua'))('fixtures_only')
local Relics=require 'mifa_relics'
local Road=require 'mifa_road'
local Duo=require 'mifa_duo_stride'
local ITEM='RL_003'
local function near(actual,wanted,label)
    assert(type(actual)=='number' and math.abs(actual-wanted)<.00001,
        ('%s: got %s, expected %.6f'):format(label,tostring(actual),wanted))
end
local function speed(hero)return hero.unit:get_attr('移动速度') end

for _,maximum in ipairs({100,137.5,203.25}) do
    for i,threshold in ipairs({60,40,20}) do
        local hp=maximum*threshold/100
        near(Relics.risk_stride_percent(hp-.001,maximum),i*7,'below')
        near(Relics.risk_stride_percent(hp,maximum),i*7,'exact')
        near(Relics.risk_stride_percent(hp+.001,maximum),(i-1)*7,'above')
    end
end
near(Relics.risk_stride_percent(0,100),0,'dead')
near(Relics.risk_stride_percent(20,0),0,'missing maximum')
for _,size in ipairs({1,2}) do for _,source in ipairs({'natural','scroll_bonus','extra'}) do
    local f,c,h,g,natural,extra,pick=room(size)
    local owner=h[size]
    owner.unit:set_hp(40)
    local preview=assert(Relics.preview(owner.build,ITEM,size))
    assert(preview.display_value=='移速 +7/14/21%' and Relics.cards[ITEM].note=='生命≤60%/40%/20%')
    local wishes={[size]=source=='natural' and ITEM or 'RL_016'}
    if size==2 then wishes[1]='RL_014' end
    natural('parent',wishes)
    if source=='scroll_bonus' then f:choose_bonus(size,ITEM) else f.roll='low' end
    for seat=1,size do pick(seat,wishes[seat]) end
    if source=='extra' then
        assert(not g.has_relic(size,ITEM))
        extra('parent',size,ITEM)
        for seat=1,size do if seat==size then pick(seat,ITEM) else pick(seat,nil,ITEM) end end
    end
    local grants=0
    for _,rec in ipairs(f:records('RELIC_ACQUIRED')) do
        if rec.option==ITEM then
            grants=grants+1
            assert(rec.player==tostring(size) and rec.origin==(source=='scroll_bonus' and source or 'choice'))
        end
    end
    assert(grants==1 and g.has_relic(size,ITEM))
    near(speed(owner),228,'immediate native speed at low-health acquisition')
    near(c.spell_stats(owner).risk_stride_move_pct,14,'holder stats')
    if size==2 then near(speed(h[1]),200,'peer');near(c.spell_stats(h[1]).risk_stride_move_pct,0,'peer stats') end
end end
print('PASS fractional maximum HP thresholds including exact boundaries, card preview, one/two seats through ordinary chest, scroll bonus and physical extra chest')

local f,c,h,g,natural,extra,pick=room(2)
local owner,peer=h[1],h[2]
natural('first',{ITEM,'RL_014'});local request=pick(1,ITEM);pick(2,'RL_014')
local attacker=f:enemy(0,30,1000)
local function stage(pct)
    near(c.spell_stats(owner).risk_stride_move_pct,pct,'owner stats')
    near(speed(owner),200*(1+pct/100),'owner speed')
    near(speed(peer),200,'peer speed');near(peer.unit:get_hp(),100,'peer health')
end
stage(0)
for i,raw in ipairs({40,20,20}) do
    assert(c.melee(attacker,owner,raw,120,'hit'..i));stage(i*7)
    near(owner.unit:get_hp(),80-i*20,'HP after hit')
end
assert(not c.melee(attacker,owner,20,120,'hit3'))
local ok,reason=g.submit(1,request.round,request.batch_id,request.reward_id,ITEM,'ui',request.revision)
assert(ok and reason=='already_submitted')
for _=1,20 do c.refresh_armor_edges() end
stage(21)
assert(#f:records('RISK_STRIDE')==3)
assert(c.apply_upgrade(owner,'UG_002',1))
local past,healing=21,{}
for _=1,2400 do
    f:step(1)
    local pct=c.spell_stats(owner).risk_stride_move_pct
    if pct~=past then healing[#healing+1]=pct;stage(pct);past=pct end
    if owner.unit:get_hp()==100 then break end
end
assert(owner.unit:get_hp()==100 and table.concat(healing,',')=='14,7,0')
print('MEASURE melee 100/60/40/20 HP: 200/214/228/242 speed; normal regeneration clears the tiers in reverse on the same tick; peer remains 200')
owner.unit:set_hp(60);c.health_changed(owner);stage(7)
assert(c.apply_upgrade(owner,'UG_001',1));stage(0)
local maxhp=owner.unit:get_attr('最大生命')
owner.unit:set_hp(maxhp*.2);c.health_changed(owner);stage(21)
assert(c.set_ghost(owner,true));stage(0);assert(c.set_ghost(owner,false));stage(21)
assert(c.melee(attacker,owner,2000,120,'fatal'));stage(0)
function owner.unit:reborn(p)self.hp=maxhp*.5;self.p=p end
assert(c.revive(owner,point(0,0)));stage(7)
c.finish_round();g.finish_round();stage(0)
f.r=2;g.reset();c.clear('reset');local fresh=f:hero(1)
fresh.unit:set_attr('移动速度',200,'基础');fresh.unit:set_hp(10);c.health_changed(fresh)
assert(not g.has_relic(1,ITEM));near(speed(fresh),200,'fresh run')
print('PASS duplicate hit, duplicate reward, max HP, ghost, death, revival, settlement and new round')

f,c,h,g,natural,extra,pick=room(2)
owner,peer=h[1],h[2]
for seat,hero in ipairs(h) do hero.unit.get_id=function()return seat end end
local road,duo=Road.new(f.world,c),Duo.new(f.world,c)
f.world.refresh_duo_speed=duo.refresh_speed
for i,items in ipairs({{ITEM,'RL_014'},{'RL_022','RL_018'},{'RL_019','RL_020'},{'RL_023','RL_001'},{'RL_017','RL_002'}}) do
    natural('stack'..i,items);pick(1,items[1]);pick(2,items[2])
end
local function stone_lane()
    for x=-3800,3800,100 do for y=-3800,3800,100 do
        if Road.contains(x,y) and Road.contains(x+120,y) and Road.contains(x+121,y) then return x,y end
    end end
end
local x,y=stone_lane();assert(x)
owner.unit.p,peer.unit.p=point(x,y),point(x+121,y)
local function step()f.t=f.t+1;road.step();c.refresh_armor_edges();duo.step() end
for _=1,105 do step() end
near(speed(owner),250*1.3,'road and five still stacks')
peer.unit.p=point(x+120,y);step()
near(speed(owner),250*1.3*1.25,'duo entered');near(speed(peer),312.5,'partner')
for _,tier in ipairs({{60,.07,30},{40,.14,60},{20,.21,90},{100,0,0}}) do
    owner.unit:set_hp(tier[1]);c.health_changed(owner)
    local expected=250*(1+tier[2])*1.3*(1-tier[3]*.0025)*1.25
    near(speed(owner),expected,'same-tick road, risk, still, armor and duo')
    for _=1,10 do c.refresh_armor_edges();near(speed(owner),expected,'stable layers') end
    near(speed(peer),312.5,'partner isolation')
    print(('MEASURE HP=%d road=250 risk=%.2f still=1.30 armor=%d duo=1.25 actual=%.6f partner=%.3f'):format(tier[1],1+tier[2],tier[3],speed(owner),speed(peer)))
end
for _=1,7 do assert(c.apply_upgrade(owner,'UG_003',4)) end
step()
near(speed(owner),250*1.3*.125*1.25,'350 armor with active duo')
owner.unit:set_hp(20);c.health_changed(owner);near(speed(owner),0,'440 armor stops movement')
owner.unit:set_hp(100);c.health_changed(owner)
near(speed(owner),250*1.3*.125*1.25,'duo restores from zero speed on same tick')
for _=1,101 do step() end
near(speed(owner),250*1.3*.125,'duo expiry');near(speed(peer),250,'partner expiry')
print('PASS road speed, all still stacks, backwater armor, armor penalty and duo speed recalculate once per source; active duo follows same-tick health writes including recovery from zero movement at 440 armor')
