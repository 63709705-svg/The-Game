-- Native scenario helper. A real chest is opened with the returned Y3 seed and the player still picks the card.
local Relics=require 'mifa_relics'
local Seed={}
function Seed.for_owner(ctx,owner,wanted,extra_chest)
    local pools={}
    for seat=1,owner do
        local eligible={}
        local build=ctx.combat.hero(seat).build
        for _,id in ipairs(Relics.order) do
            if (not extra_chest or id~='RL_016') and Relics.preview(build,id,ctx.expected_players) and not ctx.growth.is_banished(seat,'relic',id) then
                eligible[#eligible+1]=id
            end
        end
        pools[seat]=eligible
    end
    local saved=y3.math.get_random_seed()
    for i=0,1024 do
        local seed=i==0 and saved or 20261206+i*7919
        y3.game.set_random_seed(seed)
        for seat,eligible in ipairs(pools) do
            local hand={table.unpack(eligible)}
            while #hand>3 do table.remove(hand,GameAPI.get_random_int(1,#hand)) end
            if seat==owner then
                for _,id in ipairs(hand) do
                    if id==wanted then y3.game.set_random_seed(saved);return seed end
                end
            end
        end
    end
    y3.game.set_random_seed(saved)
    error('no native chest seed for '..wanted)
end
return Seed
