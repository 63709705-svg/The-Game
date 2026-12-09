local Common=require 'mifa_common_upgrades'
local Build=require 'mifa_spell_build'
local names={'素品','精制','秘藏','圣遗'}
for luck=0,32 do
    local counts={710-12*luck,250+5*luck,40+4*luck,3*luck}
    local min=0
    for tier,count in ipairs(counts) do
        assert(Common.names[tier]==names[tier])
        local max=min+count-1
        for roll=min,max do assert(Common.tier(luck,roll)==tier) end
        if count>0 then
            assert(min==0 or Common.tier(luck,min-1)<tier)
            assert(max==999 or Common.tier(luck,max+1)>tier)
        end
        if luck==0 or luck==2 or luck==25 or luck==32 then
            print(('luck=%d %s %d..%d count=%d'):format(luck,names[tier],min,max,count))
        end
        min=max+1
    end
    assert(min==1000)
end
local states=0
for number=1,13 do
    local id=('UG_%03d'):format(number)
    for tier=1,4 do
        local build=Build.new()
        local card=Build.preview(build,id,tier)
        if (id=='UG_005' and tier==4) or (id=='UG_007' and tier==1) then
            assert(not card and not Build.apply(build,id,tier))
        else
            assert(card and card.tier==tier);local ok,change=Build.apply(build,id,tier)
            assert(ok and change.delta==card.delta and Build.bonus(build,id)==card.delta)
            states=states+1
        end
    end
end
assert(states==50)
print('PASS 33000 roll/luck pairs; 50 legal and 2 missing catalogue tiers, each on a clean build.')

