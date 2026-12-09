-- A pin belongs to one personal reward. Its original card and rarity survive
-- redraws only while the current build still qualifies for the same offer.
local Pin={}

function Pin.apply(reward,cards,option,balance)
    if reward.pinned then return false,'already_pinned' end
    if balance<=0 then return false,'insufficient' end
    for slot,card in ipairs(cards) do
        if card.id==option then
            reward.pinned={id=card.id,slot=slot,tier=card.tier,category=card.category,columns=#cards}
            return true,'pinned'
        end
    end
    return false,'not_offered'
end

function Pin.valid(reward,preview,excluded)
    local entry=reward.pinned
    if not entry or (excluded and excluded[entry.id]) then return nil end
    local card=preview(entry.id,entry.tier)
    if card and card.id==entry.id and card.category==entry.category and card.tier==entry.tier then
        return entry,card
    end
end

function Pin.clear(reward)
    reward.pinned=nil
end

function Pin.merge(entry,card,others)
    local ids,cards,seen={},{},{}
    if entry then seen[entry.id]=true end
    local capacity=entry and 2 or 3
    for _,other in ipairs(others) do
        if #cards==capacity then break end
        if not seen[other.id] then
            seen[other.id]=true
            cards[#cards+1]=other
        end
    end
    if entry then table.insert(cards,math.min(entry.slot,#cards+1),card) end
    for i,choice in ipairs(cards) do ids[i]=choice.id end
    return ids,cards
end
return Pin
