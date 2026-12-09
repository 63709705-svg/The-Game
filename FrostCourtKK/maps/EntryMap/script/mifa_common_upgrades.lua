-- Run upgrades from combat_catalog.json. A missing rarity is never offered.
local cfg=require 'mifa_build_config'
local Common={}
Common.names={'素品','精制','秘藏','圣遗'}
Common.rotation=cfg.upgrade_order
Common.cards=cfg.upgrades

function Common.bonus(state,id)
    local values=state and state.common_bonuses
    if values and values[id]~=nil then return values[id] end
    local card=Common.cards[id]
    -- Builds created before rarity support used the opening value for every stack.
    return state and (state[id] or 0)*card.values[card.opening or 1] or 0
end

function Common.tier(luck,roll)
    -- At 25 luck the pool stops offering UG_013. A drawn card or later RL_006
    -- stacks can still raise effective luck above that offer threshold.
    if roll<710-12*luck then return 1 end
    if roll<960-7*luck then return 2 end
    if roll<1000-3*luck then return 3 end
    return 4
end

return Common
