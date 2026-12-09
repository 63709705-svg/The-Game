-- Freeze one encounter draw per departure. The party can only enter the pool its members have unlocked.
local Pool={}
function Pool.party_unlocked(account,seats,online)
    if not account then return false end
    local present=false
    for _,id in ipairs(seats) do
        if online(id) then
            present=true
            if not account.boss_unlocked(id) then return false end
        end
    end
    return present
end
function Pool.draw(unlocked,seed,round)
    if not unlocked then return 'BS_001' end
    return ((seed+round)%2==0) and 'BS_002' or 'BS_001'
end
return Pool
