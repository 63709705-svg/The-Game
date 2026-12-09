local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Relics=require 'mifa_relics'
local Progression=require 'mifa_progression'
local Seed=require 'mifa_relic_offer_seed'
local ITEM,EDGE,SCROLL='RL_021','RL_019','RL_016'
local whole='RL_004,RL_005,RL_014,RL_016,RL_017,RL_018,RL_019,RL_020,RL_021,RL_022,RL_023,RL_024,RL_001,RL_002,RL_003,RL_006,RL_009,RL_007,RL_008,RL_010,RL_011,RL_012,RL_013,RL_015'
local solo='RL_004,RL_005,RL_014,RL_016,RL_018,RL_019,RL_020,RL_022,RL_023,RL_024,RL_001,RL_002,RL_003,RL_006,RL_009,RL_008,RL_010,RL_012,RL_013,RL_015'
assert(table.concat(Relics.order,',')==whole)
local seed=81
y3.math={get_random_seed=function()return seed end}
y3.game.set_random_seed=function(v)seed=v end
GameAPI={get_random_int=function(low,high)
    seed=(1103515245*seed+12345)&0x7fffffff
    return low+seed%(high-low+1)
end}
local function room(n,expanded)
    local f=fixture(expanded==true)
    local c=f.c
    c.set_autocast(false)
    local h={}
    for seat=1,n do
        h[seat]=f:hero(seat,seat*600-600,0)
        h[seat].unit:set_attr('移动速度',200,'基础')
    end
    local g=Progression.new(f.world,c,{relic_roll=function(low,high)
        if f.roll=='low' then return low end
        if f.roll=='high' then return high end
        if type(f.roll)=='number' then assert(low<=f.roll and f.roll<=high);return f.roll end
        return GameAPI.get_random_int(low,high)
    end})
    f.world.request_extra_chest=function()return true,'reserved' end
    local ctx={expected_players=n,growth=g,combat=c}
    function f:choose_bonus(seat,wanted)
        local index=0
        for _,id in ipairs(Relics.order) do
            if id~=SCROLL and Relics.preview(h[seat].build,id,n) and not g.is_banished(seat,'relic',id) then
                index=index+1
                if id==wanted then self.roll=index;return end
            end
        end
        error('Ineligible scroll bonus '..wanted)
    end
    local function natural(id,wants)
        f.roll=nil
        for i=1,4096 do
            local trial=20261206+i*7919
            y3.game.set_random_seed(trial)
            local success=true
            for seat,target in pairs(wants or {}) do
                if Seed.for_owner(ctx,seat,target)~=trial then success=false;break end
            end
            if success then break end
            assert(i<4096,'no natural sample with requested cards')
        end
        assert(g.on_chest_open{round=f.r,tick=f.t,id=id,source='natural'})
        g.activate_pending()
        for seat,target in pairs(wants or {}) do
            local present=false
            for _,card in ipairs(g.choice_state(seat).choices) do if card.id==target then present=true end end
            assert(present)
        end
    end
    local function extra(parent,seat,wanted)
        f.roll='low'
        if wanted then
            f.roll=nil
            y3.game.set_random_seed(Seed.for_owner(ctx,seat,wanted,true))
        end
        assert(g.on_chest_open{round=f.r,tick=f.t,id=parent..'_extra',parent_id=parent,source='extra'})
        g.activate_pending()
    end
    local function pick(seat,id,avoid)
        local s=g.choice_state(seat)
        if not id then
            for _,card in ipairs(s.choices) do
                if card.id~=ITEM and card.id~=SCROLL and card.id~='RL_005' and card.id~=avoid then id=card.id;break end
            end
        end
        assert(g.submit(seat,s.round,s.batch_id,s.reward_id,id,'ui',s.revision))
        return s
    end
    return f,c,h,g,natural,extra,pick
end
if ...=='fixtures_only' then return room,point end
local function near(value,want,label)
    assert(type(value)=='number' and math.abs(value-want)<1e-5,('%s: %s vs %g'):format(label,tostring(value),want))
end
local function offered(g,seat,id)
    for _,card in ipairs(g.choice_state(seat).choices)do if card.id==id then return true end end
end
local function pool(f,chest,seat)
    local found
    for _,row in ipairs(f:records('RELIC_POOL')) do if row.chest==chest and row.player==tostring(seat) then found=row.pool end end
    return assert(found)
end
local function part(value,id) return (','..value..','):find(','..id..',',1,true)~=nil end

local f,c,h,g,natural,extra,pick=room(1)
natural('solo',{SCROLL})
assert(pool(f,'solo',1)==solo and not offered(g,1,ITEM) and not Relics.preview(h[1].build,ITEM,1))
local s=g.choice_state(1)
local ok,why=g.submit(1,s.round,s.batch_id,s.reward_id,ITEM,'ui',s.revision)
assert(not ok and why=='invalid_option')
f.roll='high';pick(1,SCROLL)
local bonus=f:records('RELIC_SCROLL_BONUS')[1]
assert(not part(bonus.pool,ITEM) and not part(bonus.pool,'RL_017'))
extra('solo');local solo_extra=pool(f,'solo_extra',1)
assert(not part(solo_extra,ITEM) and not part(solo_extra,'RL_017') and not offered(g,1,ITEM))
pick(1);assert(not g.has_relic(1,ITEM) and not g.paused())
print('PASS solo: ordinary, bonus and physical-extra pools exclude party-only relics; forged selection denied')

for _,path in ipairs({'natural','scroll_bonus','extra'}) do
    f,c,h,g,natural,extra,pick=room(2)
    natural('duo',{path=='natural' and ITEM or SCROLL})
    assert(pool(f,'duo',1)==whole and pool(f,'duo',2)==whole)
    f.roll='low'
    if path=='scroll_bonus' then f:choose_bonus(1,ITEM) end
    local receipt=pick(1,path=='natural' and ITEM or SCROLL);pick(2)
    if path~='natural' then assert(part(f:records('RELIC_SCROLL_BONUS')[1].pool,ITEM)) end
    if path=='extra' then
        assert(not g.has_relic(1,ITEM));extra('duo',1,ITEM)
        assert(part(pool(f,'duo_extra',1),ITEM))
        receipt=pick(1,ITEM);pick(2)
    end
    assert(g.has_relic(1,ITEM) and not g.has_relic(2,ITEM))
    local grants=0
    for _,row in ipairs(f:records('RELIC_ACQUIRED')) do
        if row.option==ITEM then
            grants=grants+1
            assert(row.player=='1' and row.reward==receipt.reward_id and row.origin==(path=='scroll_bonus' and path or 'choice'))
        end
    end
    assert(grants==1)
    h[2].unit.p=point(100,0)
    near(c.companion_armor(h[1]),20,'new holder')
    c.leave_seat(2,'native_leave');g.leave_seat(2)
    near(c.companion_armor(h[1]),0,'remaining alone')
end
print('PASS two seats actually acquire RL_021 through three distinct paths. Each pays one owner, who gets +20 beside a living ally and 0 when left alone')

-- Select a team-only card, then deliver a stale client request after the second seat exits.
f,c,h,g,natural,extra,pick=room(2)
natural('visible',{ITEM})
s=g.choice_state(1)
c.leave_seat(2,'native_leave');g.leave_seat(2)
local redraw=g.choice_state(1)
assert(redraw.reward_id==s.reward_id and redraw.revision==s.revision+1 and pool(f,'visible',1)==solo and not offered(g,1,ITEM))
ok,why=g.submit(1,s.round,s.batch_id,s.reward_id,ITEM,'ui',s.revision)
assert(not ok and why=='stale_offer' and not g.has_relic(1,ITEM));pick(1)

f,c,h,g,natural,extra,pick=room(3)
natural('near',{ITEM,ITEM})
pick(1,ITEM);pick(2,ITEM);pick(3)
-- P2 is the independent RL_021 holder. Give that seat a healing relic so the
-- outgoing-damage and movement baselines remain defined as the catalogue grows.
natural('edge',{EDGE,'RL_014'});pick(1,EDGE);pick(2,'RL_014');pick(3)
local owner,shared,other=h[1],h[2],h[3]
local function place(who,x,y)who.unit.p=point(x,y or 0) end
local function check(armor,p2,p3,label)
    c.refresh_armor_edges()
    local total,parts=c.companion_armor(owner)
    near(total,armor,label)
    near(parts[2] or 0,p2,'source 2');near(parts[3] or 0,p3,'source 3')
    near(parts[1] or 0,0,'self');near(parts[4] or 0,0,'absent')
    local effective,lamp,companion=c.hero_armor(owner)
    near(effective,armor,'total');near(lamp,0,'guard');near(companion,armor,'companion')
    near(owner.unit:get_attr('移动速度'),200*(1-armor*.0025),'movement')
    near(c.spell_stats(owner,'SP_003').damage,10*(1+armor*.01),'outgoing')
end
place(other,1100)
for _,sample in ipairs({{0,0,20},{60,80,20},{100.0004,0,20},{100.001,0,19},{120,0,19},{120.001,0,18},{180,240,10},
    {288,384,1},{480.0004,0,1},{288.0006,384.0008,0},{500,0,0},{580,0,0}}) do
    place(shared,sample[1],sample[2]);check(sample[3],sample[3],0,'distance')
end
print('PASS center distance in cm: 0/100=20, 100.001/120=19, 120.001=18, 180:240 diagonal=10, 288:384 diagonal=1, 480.001/500/far=0')

local enemy=f:enemy(0,80,2000)
local function hit(armor)
    owner.unit:set_hp(100)
    assert(c.melee(enemy,owner,30,120))
    local taken=100-owner.unit:get_hp()
    near(taken,30*.99^armor,'real HP loss')
    local hp=enemy.unit:get_hp()
    assert(c.cast_spell(owner,'SP_003',enemy));f:step(2)
    local dealt=hp-enemy.unit:get_hp()
    near(dealt,10*(1+armor/100),'real outgoing HP')
    print(('MEASURE armor=%d incoming=%.6f outgoing=%.6f movement=%.3f'):format(armor,taken,dealt,owner.unit:get_attr('移动速度')))
end
place(shared,650);place(other,900);check(0,0,0,'far');hit(0)
place(shared,100);check(20,20,0,'one teammate');hit(20)
place(other,-100);check(40,20,20,'two teammates');hit(40)
near(c.companion_armor(shared),35,'second holder sees owner and third seat independently')
near(c.companion_armor(other),0,'non-owner')
near(c.spell_stats(shared,'SP_003').damage,10,'021 without 019 outgoing');near(shared.unit:get_attr('移动速度'),200,'021 without 019 speed')
local event_count=#f:records('COMPANION_ARMOR')
for _=1,12 do c.refresh_armor_edges() end
assert(event_count==#f:records('COMPANION_ARMOR'))
-- Apply a real attack immediately after movement, before the next clock refresh.
place(shared,500)
owner.unit:set_hp(100);assert(c.melee(enemy,owner,30,120))
near(100-owner.unit:get_hp(),30*.99^20,'hit after move')
near(c.spell_stats(owner,'SP_003').damage,12,'cast after move')
check(20,0,20,'after source replacement')
place(shared,100);c.set_ghost(other,true);check(20,20,0,'ghost teammate')
c.set_ghost(other,false);check(40,20,20,'rescued')
other.locked=true;check(20,20,0,'locked');other.locked=false
other.unit:set_hp(0);check(20,20,0,'dead');other.unit:set_hp(100)
other.player.is_alive=function()return false end;check(20,20,0,'offline');other.player.is_alive=function()return true end
c.set_ghost(owner,true);c.refresh_armor_edges();near(c.companion_armor(owner),0,'ghost owner');near(owner.unit:get_attr('移动速度'),200,'ghost speed')
c.set_ghost(owner,false);check(40,20,20,'owner back')
assert(c.leave_seat(3,'native_leave'));g.leave_seat(3);check(20,20,0,'third left')
assert(c.leave_seat(2,'native_leave'));g.leave_seat(2);check(0,0,0,'last ally left')
g.finish_round();c.finish_round();f.r=2;g.reset();c.clear('reset')
local fresh=f:hero(1);f:hero(2,40,0)
near(c.companion_armor(fresh),0,'new round');assert(not g.has_relic(1,ITEM))
near(c.companion_armor(owner),0,'retired actor')
print('PASS 3 actual seats / 2 contributions; isolated double ownership, no stacking on repeated refresh, current-position hit, dead/locked/ghost/offline source, revival, exit, new round')

f,c,h,g,natural,extra,pick=room(4)
natural('four',{ITEM});pick(1,ITEM)
for i=2,4 do pick(i);place(h[i],i*10,0) end
near(c.companion_armor(h[1]),60,'three living nearby teammates')
place(h[3],1000);near(c.companion_armor(h[1]),40,'one of three far')
print('PASS four seats: three separate living allies grant up to 60 in total, one departure from range leaves 40')

-- Apply real movement intents and advance each native stand-in toward its current movement order.
-- On paired lanes the other units maintain fixed offsets; only the measured hero holds 019.
f,c,h,g,natural,extra,pick=room(3)
natural('walk1',{ITEM});pick(1,ITEM);pick(2);pick(3)
natural('walk2',{EDGE});pick(1,EDGE);pick(2);pick(3)
local function noop() end
y3.ctimer={loop=noop};y3.config={sync={}};y3.point={create=point};y3.sync={onSync=noop}
local mover=require('mifa_movement').new{hero=function(id)return h[id].unit end,test=true,
    mode=function()return 'manual' end,roster=function()return {1,2,3} end,round=f.world.round,tick=f.world.tick,record=f.world.record}
local u=h[1].unit
h[1].player.get_id=function()return 1 end
function u:move_to_pos(p)self.order=p end
function u:stop()self.order=nil end
for idx,armor in ipairs({0,20,40}) do
    place(h[1],0);local d2,d3=armor>=20 and 70 or 800,armor>=40 and -70 or -800
    place(h[2],d2);place(h[3],d3);c.refresh_armor_edges()
    mover.apply_intent(h[1].player,{round=f.r,seq=idx*2,mask=8,heading=0,source='injected'})
    for _=1,20 do
        f.t=f.t+1;c.refresh_armor_edges();mover.step()
        local x=math.min(assert(u.order):get_x(),u.p:get_x()+u:get_attr('移动速度')/20)
        place(h[1],x);place(h[2],x+d2);place(h[3],x+d3)
    end
    near(u.p:get_x(),200*(1-armor*.0025),'20-tick unobstructed movement')
    mover.apply_intent(h[1].player,{round=f.r,seq=idx*2+1,mask=0,heading=0,source='injected'})
    assert(not u.order)
    print(('MEASURE WASD lane 20 ticks armor=%d displacement=%.3fcm'):format(armor,u.p:get_x()))
end
