local room=assert(loadfile('playtest_assets/test_companion_armor_offline.lua'))('fixtures_only')
local Relics=require 'mifa_relics'
local share,max_hp,dodge,shock,aid,scroll='RL_007','RL_008','RL_009','RL_010','RL_011','RL_016'

local function contains(pool,id)
    return (','..pool..','):find(','..id..',',1,true)~=nil
end

-- Read the entire source pool, including cards that were not among the three shown.
local f,_,heroes,g,natural,extra,pick=room(1,true)
natural('single',{scroll})
assert(not Relics.preview(heroes[1].build,share,1))
local state=g.choice_state(1)
local ok,why=g.submit(1,state.round,state.batch_id,state.reward_id,share,'ui',state.revision)
assert(not ok and why=='invalid_option')
f:choose_bonus(1,max_hp)
pick(1,scroll)
extra('single',1,dodge)
pick(1,dodge)
local pools=f:records('RELIC_POOL')
local bonus=f:records('RELIC_SCROLL_BONUS')
assert(#pools==2 and #bonus==1)
for _,pool in ipairs({pools[1].pool,bonus[1].pool,pools[2].pool}) do
    assert(not contains(pool,share) and not contains(pool,aid) and contains(pool,shock) and contains(pool,'RL_015'))
end
assert(contains(pools[1].pool,max_hp) and contains(pools[1].pool,dodge))
assert(contains(bonus[1].pool,max_hp) and not contains(pools[2].pool,max_hp))
assert(g.has_relic(1,max_hp) and g.has_relic(1,dodge) and not g.has_relic(1,share))
print('PASS solo natural, renewal and extra pools exclude RL_007. RL_008 and RL_009 both obtainable, held item removed from extra.')

for _,item in ipairs({share,max_hp,dodge,shock,aid,'RL_012','RL_013','RL_015'}) do
    for _,source in ipairs({'natural','scroll_bonus','extra'}) do
        local fixture,_,_,growth,open,open_extra,choose=room(2,true)
        local reward=source=='natural' and item or scroll
        open('parent',{[2]=reward})
        choose(1,nil,item)
        if source=='scroll_bonus' then fixture:choose_bonus(2,item) else fixture.roll='low' end
        local choice=choose(2,reward)
        if source=='extra' then
            assert(not growth.has_relic(2,item))
            open_extra('parent',2,item)
            choose(1,nil,item)
            choice=choose(2,item)
        end
        local replayed=source=='extra' and item or reward
        local ok,reason,granted=growth.submit(2,choice.round,choice.batch_id,choice.reward_id,replayed,'ui',choice.revision)
        assert(ok and reason=='already_submitted' and granted==replayed)
        assert(growth.has_relic(2,item) and not growth.has_relic(1,item))
        local grants=0
        for _,row in ipairs(fixture:records('RELIC_ACQUIRED')) do
            if row.option==item then
                grants=grants+1
                assert(row.player=='2' and row.origin==(source=='scroll_bonus' and source or 'choice'))
            end
        end
        assert(grants==1,source..' '..item)
    end
end
print('PASS two seats: all eight relics individually acquired from natural, scroll and extra pools. Replayed selections award no extra relic.')
