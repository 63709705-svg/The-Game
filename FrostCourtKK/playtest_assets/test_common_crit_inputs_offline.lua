-- RL_015 preparation: exercise the real choice receipts and calibrate a one-point
-- critical damage change. The gameplay relic is not required by this fixture.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression=require 'mifa_progression'
local f=fixture(false)
local hero=f:hero(1)
hero.build.reroll_allowance=1
local rarity_roll=0
local g=Progression.new(f.world,f.c,{card_roll=function(_,high)
    if high==999 then return rarity_roll end
    assert(high==5)
    return 0
end})
local serial,general=0,0
local function neutral_card(hand)
    for _,card in ipairs(hand) do
        if card.id~='UG_006' and card.id~='UG_009' and card.id~='UG_010' then return card end
    end
    error('Need a card that does not change damage, crit chance or crit damage')
end
while general<3 do
    assert(g.state().level<22,'expected three ordinary common-upgrade hands')
    while not g.paused() do
        serial=serial+1
        local orb=assert(g.on_enemy_death({id=100+serial,team='enemy',kind='EN_005',
            round=f.r,life=1,death_recorded=true},0,0))
        f.t=f.t+1
        assert(g.try_pickup(orb.id,1))
        for _=1,8 do f.t=f.t+1;g.step(true) end
        g.activate_pending()
    end
    while g.paused() do
        g.activate_pending()
        local s=g.choice_state(1)
        local card=s.choices[1]
        local is_general=s.kind=='level' and card.category=='generic' and card.roll~=nil
        local before=#f:records('CHOICE_APPLIED')
        if is_general then
            general=general+1
            card=neutral_card(s.choices)
            assert(card.tier==1 and #f:records('CHOICE_APPLIED')==before)
            if general==2 then
                rarity_roll=850 -- Refined, with this hero's luck.
                assert(g.reroll(1,s.round,s.batch_id,s.reward_id,s.revision))
                local ok,why=g.submit(1,s.round,s.batch_id,s.reward_id,card.id,'ui',s.revision)
                assert(not ok and why=='stale_offer')
                s=g.choice_state(1)
                card=neutral_card(s.choices)
                assert(card.category=='generic' and card.tier==2)
                assert(#f:records('CHOICE_APPLIED')==before)
                rarity_roll=0
            end
        end
        assert(g.submit(1,s.round,s.batch_id,s.reward_id,card.id,'ui',s.revision))
        local again,why=g.submit(1,s.round,s.batch_id,s.reward_id,card.id,'ui',s.revision)
        assert(again and why=='already_submitted')
        local applied=f:records('CHOICE_APPLIED')
        assert(#applied==before+1 and applied[#applied].reward==s.reward_id)
        if is_general then
            assert(tonumber(applied[#applied].tier)==card.tier and applied[#applied].option==card.id)
            print(('MEASURE ordinary hand %d: confirmed %s tier=%d; redisplay / duplicate add no receipt')
                :format(general,card.id,card.tier))
        end
    end
end

local arena=fixture(false)
local c=arena.c
c.set_autocast(false)
local caster=arena:hero(1)
local target=arena:enemy(90,0,500)
assert(c.apply_upgrade(caster,'UG_009',1))
local face
GameAPI={get_random_int=function(low,high) assert(low==1 and high==100);return face end}
local function damage(roll)
    face=roll
    local before=target.unit:get_hp()
    assert(c.cast_spell(caster,'SP_003',target))
    arena:step(2)
    return before-target.unit:get_hp()
end
for points=0,2 do
    -- Isolate the existing damage channel from acquisition of any relic.
    caster.build.common_bonuses.UG_010=points
    local normal,critical=damage(100),damage(1)
    assert(math.abs(normal-10)<.00001 and math.abs(critical-(15+points/10))<.00001)
    print(('MEASURE calibrated +%d critical damage points: starter normal %.2f, critical %.2f'):format(points,normal,critical))
end
