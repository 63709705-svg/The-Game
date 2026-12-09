-- Fixed level-by-level route fixtures take the frequency upgrade when they learn a spell.
-- This preserves the hit damage and geometry checked by those routes.
return function(growth,seat,state,id)
    local ok,reason=growth.submit(seat,state.round,state.batch_id,state.reward_id,id,'ui')
    if not ok or reason~='applied' then return ok,reason end
    for _,offered in ipairs(state.choices) do
        if offered.id==id and offered.category=='new_spell' then
            local next_offer=growth.choice_state(seat)
            assert(next_offer.kind=='spell_upgrade' and next_offer.spell_id==id and next_offer.reward_id~=state.reward_id)
            for _,card in ipairs(next_offer.choices) do
                if card.stat=='frequency' then
                    assert(growth.submit(seat,next_offer.round,next_offer.batch_id,next_offer.reward_id,card.id,'ui'))
                    return true,reason
                end
            end
            error('missing frequency upgrade for '..id)
        end
    end
    return true,reason
end
