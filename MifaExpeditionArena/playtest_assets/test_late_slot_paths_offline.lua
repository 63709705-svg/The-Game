-- A player can reserve their last slot for a late expansion spell, even after team level 20.
local fixture,unit=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression=require 'mifa_progression'
local Build=require 'mifa_spell_build'
local submit=dofile('playtest_assets/submit_level_card.lua')
local branches={
    {'SP_006','SP_018',{'SP_008','SP_012','SP_010'}},
    {'SP_007','SP_018',{'SP_009','SP_014','SP_015'}},
    {'SP_013','SP_006',{'SP_016','SP_017','SP_019'}},
    {'SP_007','SP_006',{'SP_020','SP_021','SP_022'}},
    {'SP_006','SP_007',{'SP_023','SP_024','SP_025'}},
}

local function play(path)
    local f=fixture(true)
    local hero=f.c.register_hero({id=1,role_id='CH_001',unit=unit(0,0),player={is_alive=function()return true end}})
    local g=Progression.new(f.world,f.c,{pace='tuned',card_roll=function()return 0 end})
    local serial=0
    for level=2,54 do
        while g.state().level<level do
            serial=serial+1
            local drop=assert(g.on_enemy_death({id=serial+100,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},0,0))
            f.t=f.t+1
            assert(g.try_pickup(drop.id,1))
            while #g.orbs()>0 do f.t=f.t+1;g.step(true) end
        end
        g.activate_pending()
        while g.paused() do
            local s=g.choice_state(1)
            local slot=#hero.build.slots+1
            local target=path[slot-1]
            local chosen,existing
            for _,card in ipairs(s.choices) do
                if card.category=='new_spell' and card.id==target then chosen=card;break end
                if not existing and card.category~='new_spell' then existing=card end
            end
            chosen=chosen or existing
            assert(chosen,('level %d forced acquisition before %s on %s'):format(level,target,table.concat(path,',')))
            assert(submit(g,1,s,chosen.id))
            if chosen.category=='new_spell' then
                local initial=slot==2 and 1 or slot
                assert(chosen.slot==slot and chosen.after==initial and Build.spell_level(hero.build,target)==initial)
            end
        end
        if #hero.build.slots==4 then
            assert(hero.build.slots[2]==path[1] and hero.build.slots[3]==path[2] and hero.build.slots[4]==path[3])
            assert(level>=22)
            return level
        end
    end
    error('late spell never became available: '..table.concat(path,','))
end

for _,branch in ipairs(branches) do
    for _,target in ipairs(branch[3]) do
        local level=play({branch[1],branch[2],target})
        print(('PASS live expansion %s + %s -> fourth slot %s at team level %d, spell rank 4'):format(branch[1],branch[2],target,level))
    end
end
