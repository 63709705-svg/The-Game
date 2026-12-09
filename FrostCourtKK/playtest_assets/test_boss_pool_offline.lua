local pool=require 'mifa_boss_pool'
local cleared={[1]=true,[2]=false,[3]=true}
local account={boss_unlocked=function(id) return cleared[id] end}
local function all() return true end
assert(not pool.party_unlocked(nil,{1},all))
assert(not pool.party_unlocked(account,{},all))
assert(pool.party_unlocked(account,{1},all))
assert(not pool.party_unlocked(account,{1,2,3},all))
assert(pool.party_unlocked(account,{1,2,3},function(id) return id~=2 end))
cleared[2]=true
assert(pool.party_unlocked(account,{1,2,3},all))
for seed=1,8 do
    local first=pool.draw(true,seed,1)
    assert(first==pool.draw(true,seed,1) and first~=pool.draw(true,seed,2))
    assert(pool.draw(false,seed,1)=='BS_001' and pool.draw(false,seed,2)=='BS_001')
end
print('PASS unlocked solo and parties, mixed and departed seats, fresh accounts, reproducible session draws')
