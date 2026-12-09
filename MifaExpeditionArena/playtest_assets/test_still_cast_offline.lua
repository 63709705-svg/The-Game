-- Use the reward picker, ordinary combat clocks and Y3 position adapter from the other relic suites.
local room,point=assert(loadfile('playtest_assets/test_companion_armor_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Relics=require 'mifa_relics'
local ITEM,SCROLL,ORB='RL_002','RL_016','SP_003'

local function near(actual,wanted,what)
    assert(type(actual)=='number' and math.abs(actual-wanted)<.000001,
        ('%s: got %s, expected %g'):format(what,tostring(actual),wanted))
end
local function casts(f,event,spell,owner)
    local count=0
    for _,rec in ipairs(f:records(event,spell)) do
        if rec.source==tostring(owner) then count=count+1 end
    end
    return count
end
local function move(hero,dx)
    local p=hero.unit:get_point()
    hero.unit.p=point(p:get_x()+dx,p:get_y())
end
local function pct(c,hero) return c.spell_stats(hero,ORB).stationary_cast_speed_pct end

for _,size in ipairs({1,2}) do
    for _,source in ipairs({'natural','scroll_bonus','extra'}) do
        local f,c,h,g,natural,extra,pick=room(size)
        local seat=size
        local grant=source=='natural' and ITEM or SCROLL
        local picks={[seat]=grant}
        if size==2 then picks[1]='RL_014' end
        local card=assert(Relics.preview(h[seat].build,ITEM,size))
        assert(card.display_value=='施法速度 +20%' and Relics.cards[ITEM].note=='站定时加速施法')
        natural('parent',picks)
        if source=='scroll_bonus' then f:choose_bonus(seat,ITEM) else f.roll='low' end
        for i=1,size do pick(i,picks[i]) end
        if source=='extra' then
            assert(not g.has_relic(seat,ITEM))
            extra('parent',seat,ITEM)
            for i=1,size do
                if i==seat then pick(i,ITEM) else pick(i,nil,ITEM) end
            end
        end
        local grants=0
        for _,r in ipairs(f:records('RELIC_ACQUIRED')) do
            if r.option==ITEM then
                grants=grants+1
                assert(r.player==tostring(seat) and r.origin==(source=='scroll_bonus' and 'scroll_bonus' or 'choice'))
            end
        end
        assert(grants==1 and g.has_relic(seat,ITEM))
        f:step(1)
        near(pct(c,h[seat]),20,'first stationary tick')
        if size==2 then assert(not g.has_relic(1,ITEM) and pct(c,h[1])==0) end
    end
end
print('PASS natural, scroll-bonus and physical-extra rewards each granted RL_002 once in one- and two-seat games; short preview and first stationary tick verified')

local f,c,h,g,natural,extra,pick=room(2)
local owner,peer=h[1],h[2]
f:enemy(100,0,100000)
c.set_autocast(true)
f:step(7)
assert(owner.cast_credit==700 and peer.cast_credit==700)
natural('standing',{ITEM,'RL_014'})
local req=pick(1,ITEM)
pick(2,'RL_014')
owner.unit.is_moving=function()return true end -- Movement input against a wall, native coordinates stay fixed.
f:step(4)
near(pct(c,owner),20,'no actual displacement');near(owner.cast_credit,1180,'retained credit at acquisition')
owner.unit.is_moving=function()return false end -- Actual displacement without a movement order.
for _=1,4 do move(owner,1);f:step(1);near(pct(c,owner),0,'moving tick') end
near(owner.cast_credit,1580,'retained credit while moving')
c.set_paused(true)
for _=1,31 do move(owner,1);f:step(1) end
near(owner.cast_credit,1580,'paused credit')
assert(casts(f,'CAST_COMMITTED',ORB,1)==0)
c.set_paused(false)
local accepted,reason=g.submit(1,req.round,req.batch_id,req.reward_id,ITEM,'ui',req.revision)
assert(accepted and reason=='already_submitted')
f:step(3)
near(pct(c,owner),20,'first standing frame after resume')
near(owner.cast_credit,1940,'resumed partial progress')
assert(casts(f,'CAST_COMMITTED',ORB,1)==0)
f:step(1)
near(owner.cast_credit,60,'first cast remainder')
local fired=f:records('CAST_COMMITTED',ORB)
assert(casts(f,'CAST_COMMITTED',ORB,1)==1 and fired[#fired].tick==f.t)
near(c.spell_stats(peer,ORB).frequency,1,'independent teammate')
move(owner,.00049);f:step(1);near(pct(c,owner),20,'sub-quantum movement')
move(owner,.00011);f:step(1);near(pct(c,owner),0,'quantized movement')
f:step(1);near(pct(c,owner),20,'first stopped frame')
print('MEASURE orb credit 700 before acquisition, 1180 after 4 standing ticks, 1580 after 4 moving ticks, 1580 after 31 paused ticks, 1940 after 3 resumed ticks, next tick one cast with 60 retained')
print('PASS held against a wall with movement order, displacement without order, 0.001 cm coordinate boundary, duplicate chest submission and partner isolation')

-- All available spell builds share the additive frequency rule but only the upgraded spell gets its personal rate.
for _,spell in ipairs(Build.spells) do
    local trial,combat,heroes,_,chest,_,choose=room(2,true)
    local p1,p2=heroes[1],heroes[2]
    if spell~=ORB then
        assert(combat.apply_upgrade(p1,spell) and combat.apply_upgrade(p2,spell))
    end
    local base=combat.spell_stats(p2,spell).frequency
    assert(combat.apply_upgrade(p1,'UG_008',1)) -- +6 percentage points
    assert(combat.apply_upgrade(p1,spell..'_RATE')) -- +10 for the selected spell
    near(combat.spell_stats(p1,spell).frequency,base*1.16,'personal upgrades before acquisition')
    chest('owner',{ITEM,'RL_014'});choose(1,ITEM);choose(2,'RL_014')
    trial:step(1)
    near(combat.spell_stats(p1,spell).frequency,base*1.36,'stationary combined frequency')
    near(combat.spell_stats(p2,spell).frequency,base,'unmodified peer')
    if spell~=ORB then near(combat.spell_stats(p1,ORB).frequency,1.26,'other spell has only common and relic bonus') end
    move(p1,1);trial:step(1)
    near(combat.spell_stats(p1,spell).frequency,base*1.16,'moving after personal upgrades')
end
print(('PASS all %d spell models: +6%% common, +10%% spell-specific and +20%% stationarity add to 136%%; teammate 100%% and walk restores 116%%'):format(#Build.spells))

-- Compare the three automatic scheduling paths on real outgoing cast / beam-pulse receipts.
local trial,combat,heroes,growth,chest,_,choose=room(2,true)
for _,hero in ipairs(heroes) do
    assert(combat.apply_upgrade(hero,'SP_007') and combat.apply_upgrade(hero,'SP_001'))
end
trial:enemy(100,0,1000000)
trial:enemy(700,0,1000000)
chest('clocks',{ITEM,'RL_014'});choose(1,ITEM);choose(2,'RL_014')
combat.set_autocast(true);trial:step(1000)
for _,sample in ipairs({
    {'CAST_COMMITTED',ORB,60,50},
    {'AREA_CAST','SP_007',36,30},
    {'BEAM_PULSE','SP_001',114,95},
}) do
    local event,spell,wanted_1,wanted_2=table.unpack(sample)
    local actual_1,actual_2=casts(trial,event,spell,1),casts(trial,event,spell,2)
    assert(actual_1==wanted_1 and actual_2==wanted_2,('%s counts: %d / %d'):format(event,actual_1,actual_2))
    print(('MEASURE 1000 battle ticks, %s %s: stationary holder %d, unowned peer %d'):format(spell,event,actual_1,actual_2))
end
combat.finish_round();growth.finish_round()
near(pct(combat,heroes[1]),0,'settlement')
trial.r=2;growth.reset();combat.clear('reset');trial.t=0
local fresh=trial:hero(1)
trial:step(1)
assert(not growth.has_relic(1,ITEM) and pct(combat,fresh)==0)
near(combat.spell_stats(fresh,ORB).frequency,1,'new expedition')
near(fresh.cast_credit,100,'new clock with no accrued progress')
print('PASS settlement revokes active rate; new expedition clears the holder and cast credit')
