local fixture,unit=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Account=require 'mifa_account'
local Session=require 'mifa_account_session'
local Build=require 'mifa_spell_build'
local Progression=require 'mifa_progression'
local ids={'SP_023','SP_024','SP_025'}
local player={get_id=function()return 1 end,is_alive=function()return true end}
local ns='T'..('d'):rep(32)..'QA'
local function run(expanded,progressed,wanted,role)
    local disk={}
    local backend={read=function(_,k)return disk[k] end,write=function(_,k,v)disk[k]=v end,upload=function()end}
    if progressed then assert(Account.seed_legacy(player,ns,{balance=320,rank=1,hunt_unlocked=true,paid={['old.r5']=true}},backend)) end
    local f=fixture(expanded)
    local h=f.c.register_hero{id=1,role_id=role,unit=unit(0,0),player=player}
    local session=Session.new{backend=backend,profile_key=ns,phase=function()return 'prepare' end,
        roster=function()return {1} end,online=function()return true end,player=function()return player end,
        hero=function()return h end,stats=function(a)return Build.stats(a.build) end,record=f.world.record}
    session.prepare();session.step();session.step();assert(session.ready());session.depart()
    local account=session.snapshot(1).profile
    assert(account.balance==(progressed and 320 or 0) and account.rank==(progressed and 1 or 0))
    assert(h.build.permanent_rank==account.rank and #h.build.slots==1)
    local starter=role=='CH_002' and 'SP_018' or 'SP_003'
    assert(h.build.slots[1]==starter and h.build[starter]==1)
    local pool={}
    for i=1,25 do
        local id=('SP_%03d'):format(i)
        if Build.preview(h.build,id,nil,25) then pool[#pool+1]=id end
    end
    assert(#pool==(expanded and 25 or role=='CH_002' and 4 or 3))
    for _,id in ipairs(ids) do
        assert(Build.spell_level(h.build,id)==0)
        assert((Build.preview(h.build,id,nil,25)~=nil)==expanded)
    end
    print(('POOL expanded=%s progressed=%s role=%s rank=%d balance=%d starter=%s ids=%s'):format(
        tostring(expanded),tostring(progressed),role,account.rank,account.balance,starter,table.concat(pool,',')))
    if role~='CH_001' then return end
    local g=Progression.new(f.world,f.c,{pace='tuned',card_roll=function()return 0 end,
                                            unlocked_imprint=function(seat,id)return session.imprint(seat,id)end})
    local n=0
    local seen={}
    for level=2,(expanded and 24 or 32) do
        while g.state().level<level do
            n=n+1
            local orb=assert(g.on_enemy_death({id=n+110,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},0,0))
            f.t=f.t+1;assert(g.try_pickup(orb.id,1))
            while #g.orbs()>0 do f.t=f.t+1;g.step(true) end
        end
        g.activate_pending()
        while g.paused() do
            local state=g.choice_state(1)
            local target=({'SP_006','SP_007',wanted})[#h.build.slots]
            local chosen,other
            for _,card in ipairs(state.choices) do
                if card.category=='new_spell' then
                    seen[card.id]=seen[card.id] or level
                    if not expanded then assert(card.id=='SP_007' or card.id=='SP_013') end
                    if card.id==target and expanded then chosen=card end
                elseif not other then other=card end
            end
            chosen=chosen or other or state.choices[1];assert(chosen)
            assert(g.submit(1,state.round,state.batch_id,state.reward_id,chosen.id,'ui',state.revision))
            if expanded and chosen.id==wanted then
                assert(#h.build.slots==4 and chosen.slot==4 and h.build[wanted]==4 and state.kind=='level')
                local child=g.choice_state(1);assert(child.kind=='spell_upgrade' and child.spell_id==wanted)
                assert(g.submit(1,child.round,child.batch_id,child.reward_id,child.choices[1].id,'ui',child.revision))
                for i=1,25 do
                    local another=('SP_%03d'):format(i)
                    if Build.spell_level(h.build,another)==0 then assert(not Build.preview(h.build,another,nil,level)) end
                end
                print(('LEARN progressed=%s spell=%s first_offer=%d team_level=%d slot=4 rank=4 xp=%d other_new_when_full=0'):format(
                    tostring(progressed),wanted,seen[wanted],level,g.state().total))
                return
            end
        end
    end
    assert(not expanded)
    for _,id in ipairs(ids) do assert(not seen[id] and not Build.preview(h.build,id,nil,32)) end
    print(('NORMAL progressed=%s through_level=32 late_spells_offered=0'):format(tostring(progressed)))
end
for _,progress in ipairs({false,true}) do
    run(false,progress,nil,'CH_001');run(false,progress,nil,'CH_002');run(true,progress,nil,'CH_002')
    for _,id in ipairs(ids) do run(true,progress,id,'CH_001') end
end
