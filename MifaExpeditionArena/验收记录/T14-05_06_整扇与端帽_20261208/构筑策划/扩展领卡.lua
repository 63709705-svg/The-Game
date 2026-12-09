local fixture = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build = require 'mifa_spell_build'
local Progression = require 'mifa_progression'
local targets={'SP_004','SP_005','SP_006','SP_008','SP_011','SP_012','SP_016','SP_017','SP_019','SP_020','SP_021','SP_023','SP_024'}

-- Use the normal expanded expedition without the early spell-range fixture's slot override.
-- The synchronized progression performs its own XP credit, offer, slot and upgrade decisions.
for _, wanted in ipairs(targets) do
    local f=fixture(true)
    local hero=f:hero(1)
    math.randomseed(20261208)
    local growth=Progression.new(f.world,f.c,{pace='tuned',card_roll=math.random})
    local drops=0
    local learned=false
    for level=2,90 do
        while growth.state().level < level do
            drops=drops+1
            local orb=assert(growth.on_enemy_death({id=1000+drops,kind='EN_005',team='enemy',round=1,
                life=1,death_recorded=true},0,0))
            f.t=f.t+1
            assert(growth.try_pickup(orb.id,1))
            for _=1,8 do f.t=f.t+1;growth.step() end
        end
        while growth.paused() do
            local offer=assert(growth.choice_state(1))
            local pick, priority
            for _, card in ipairs(offer.choices) do
                local score=card.id==wanted and 100 or card.category=='new_spell' and 1 or
                    card.id:sub(1,3)=='SP_' and 2 or 3
                if not pick or score>priority then pick,priority=card,score end
            end
            assert(pick, wanted..' missing offer at level '..level)
            if pick.id==wanted then
                assert(offer.kind=='level' and pick.category=='new_spell' and Build.spell_level(hero.build,wanted)==0)
            end
            assert(growth.submit(1,offer.round,offer.batch_id,offer.reward_id,pick.id,'ui'))
            if pick.id==wanted then
                local upgrade=growth.choice_state(1)
                assert(Build.spell_level(hero.build,wanted)>0 and upgrade.kind=='spell_upgrade' and upgrade.spell_id==wanted)
                learned=true
                print(('ACQUIRED %s team_level=%d slot=%d spell_level=%d earned_xp=%d followup=%s'):format(
                    wanted,level,#hero.build.slots,Build.spell_level(hero.build,wanted),growth.state().total,upgrade.spell_id))
            end
        end
        if learned then break end
    end
    assert(learned, 'no earned normal expanded offer for '..wanted)
end
