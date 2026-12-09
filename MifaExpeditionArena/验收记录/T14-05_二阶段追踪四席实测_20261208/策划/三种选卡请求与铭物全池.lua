-- Inspect the ordinary reward ledger before sending a command, after losing its acknowledgement, and after replay.
local make=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression=require 'mifa_progression'
local function hand(s)
    local ids={}
    for _,c in ipairs(s.choices) do ids[#ids+1]=('%s:%s:%s'):format(c.id,c.tier or 0,c.after) end
    return table.concat(ids,',')
end
for _,kind in ipairs({'reroll','banish','pin'}) do
    local f=make(false)
    local hero=f:hero(1);f:hero(2,-1600,0)
    for _,tag in ipairs({'reroll','banish','pin'}) do hero.build[tag..'_allowance']=1 end
    local g=Progression.new(f.world,f.c,{card_roll=function()return 0 end})
    local n=0
    while g.state().level<2 do
        n=n+1
        local orb=assert(g.on_enemy_death({id=80+n,team='enemy',kind='EN_005',round=f.r,life=1,death_recorded=true},0,0))
        f.t=f.t+1;assert(g.try_pickup(orb.id,1))
        while #g.orbs()>0 do f.t=f.t+1;g.step(true) end
    end
    g.activate_pending()
    local a,b=g.choice_state(1),g.choice_state(2)
    local count=({reroll='rerolls',banish='banishes',pin='pins'})[kind]
    local event=({reroll='CHOICE_REROLLED',banish='CHOICE_BANISHED',pin='CHOICE_PINNED'})[kind]
    local target=a.choices[1].id
    local function request(seat,s)
        return g[kind](seat,s.round,s.batch_id,s.reward_id,s.revision,target)
    end
    assert(a[count]==1 and b[count]==0)
    local denied,reason=request(2,a)
    assert(not denied and reason=='wrong_reward')
    assert(#f:records(event)==0 and hand(g.choice_state(1))==hand(a) and g.choice_state(1)[count]==1)
    assert(request(1,a))
    local applied=g.choice_state(1)
    local repeat_ok,repeat_why=request(1,a)
    assert(not repeat_ok and repeat_why=='stale_offer')
    local after=g.choice_state(1)
    assert(after[count]==0 and after.revision==a.revision+1 and #f:records(event)==1)
    assert(after.reward_id==a.reward_id and hand(after)==hand(applied))
    assert(hand(g.choice_state(2))==hand(b) and g.choice_state(2).revision==b.revision)
    if kind=='pin' then assert(after.pinned==target)
    elseif kind=='banish' then assert(not hand(after):find(target,1,true))
    else assert(hand(after)~=hand(a)) end
    for seat,s in ipairs({after,b}) do
        assert(g.submit(seat,s.round,s.batch_id,s.reward_id,s.choices[1].id,'ui',s.revision))
    end
    assert(not g.paused())
    print(('PASS %s command withheld=0 writes; ack lost/replay=%s; quota 1->0, rev %d->%d; before=%s after=%s peer=%s'):format(kind,repeat_why,a.revision,after.revision,hand(a),hand(after),hand(b)))
end
local Relics=require 'mifa_relics'
local room=assert(loadfile('playtest_assets/test_companion_armor_offline.lua'))('fixtures_only')
for _,seats in ipairs({1,2}) do
    local f,c,heroes,g=room(seats,false)
    local eligible=0
    for _,id in ipairs(Relics.order) do if Relics.preview(heroes[1].build,id,seats) then eligible=eligible+1 end end
    assert(eligible==(seats==1 and 20 or 24))
    local boxes=0
    while boxes<28 do
        boxes=boxes+1;f.t=f.t+1
        local fact={round=f.r,tick=f.t,id='probe_'..boxes}
        g.on_chest_open(fact)
        g.activate_pending()
        local card=g.choice_state(1)
        if not card.reward_id then break end
        for seat=1,seats do
            local s=g.choice_state(seat)
            if s.reward_id then
                local pick=s.choices[1].id
                for _,option in ipairs(s.choices) do if option.id~='RL_016' then pick=option.id;break end end
                assert(not g.has_relic(seat,pick))
                assert(g.submit(seat,s.round,s.batch_id,s.reward_id,pick,'ui',s.revision))
                assert(g.has_relic(seat,pick) and not Relics.preview(heroes[seat].build,pick,seats))
                local ok,why=g.submit(seat,s.round,s.batch_id,s.reward_id,pick,'ui',s.revision)
                assert(ok and why=='already_submitted')
            end
        end
        local ok,why=g.on_chest_open(fact);assert(not ok and why=='duplicate_chest')
        assert(not g.paused())
    end
    local count=0
    for _,id in ipairs(Relics.order) do
        if g.has_relic(1,id) then count=count+1 end
        assert(not Relics.preview(heroes[1].build,id,seats))
    end
    assert(count==eligible and not g.paused())
    g.reset()
    for _,h in ipairs(heroes) do for _,id in ipairs(Relics.order) do assert(not g.has_relic(h.id,id)) end end
    print(('PASS chest full pool: seats=%d individual owned=%d/%d, empty pass on source #%d; reset cleared all owners'):format(seats,count,eligible,boxes))
end

