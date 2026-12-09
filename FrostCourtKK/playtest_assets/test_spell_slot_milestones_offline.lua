-- Real XP pickup, queued reward levels, owned spells, attributes and peer submissions.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Progression=require 'mifa_progression'

local function find(choices,category)
    for _,c in ipairs(choices) do if c.category==category then return c end end
end

local function submit(g,seat,s,id)
    return g.submit(seat,s.round,s.batch_id,s.reward_id,id,'ui')
end

local function exercise(expanded,pace,defer_third)
    local f=fixture(expanded)
    local heroes={f:hero(1,0,0),f:hero(2,-1600,0)}
    f.c.select_role(1,'CH_002')
    local g=Progression.new(f.world,f.c,{pace=pace,card_roll=function()return 0 end})
    local serial=0
    local function earn(target)
        local s=g.state()
        local cost=s.threshold-s.xp
        -- In the training curve each level costs five more XP. Batch across
        -- two gates to catch eligibility that accidentally reads the latest team level.
        for i=1,target-s.level-1 do
            assert(not pace)
            cost=cost+s.threshold+5*i
        end
        for _=1,(cost+5)//6 do
            serial=serial+1
            assert(g.on_enemy_death({id=serial+100,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},0,0))
        end
        for _=1,12 do f.t=f.t+1;g.step(true) end
        assert(g.state().level==target)
        if target==20 then assert(g.on_event_success({event='EV_002',round=f.r,tick=f.t})~=false) end
        g.activate_pending()
    end
    local old={}
    local child_count=0
    local function complete(seat,parent,c)
        local h=heroes[seat]
        local count=#h.build.slots
        local ok,why=submit(g,seat,parent,c.id)
        assert(ok and why=='applied')
        if c.category~='new_spell' then return end
        assert(c.before==0 and c.slot==count+1 and c.after==(c.slot==2 and 1 or c.slot))
        assert(#h.build.slots==c.slot and h.build.slots[c.slot]==c.id and Build.spell_level(h.build,c.id)==c.after)
        local child=g.choice_state(seat)
        assert(child.reward_id==parent.reward_id..'.special' and child.spell_id==c.id and child.level==parent.level)
        for _,card in ipairs(child.choices) do assert(card.spell_id==c.id) end
        local rate
        for _,card in ipairs(child.choices) do if card.stat=='frequency' then rate=card end end
        local prior=f.c.spell_stats(h,c.id)
        assert(rate and prior.spell_level==c.after and prior.frequency==rate.before)
        local repeated,reason=submit(g,seat,parent,c.id)
        assert(repeated and reason=='already_submitted' and not submit(g,3-seat,child,rate.id))
        assert(submit(g,seat,child,rate.id))
        local actual=f.c.spell_stats(h,c.id)
        assert(actual.frequency==rate.after and actual.spell_level==prior.spell_level and #h.build.slots==c.slot)
        repeated,reason=submit(g,seat,child,rate.id)
        assert(repeated and reason=='already_submitted' and f.c.spell_stats(h,c.id).frequency==rate.after)
        child_count=child_count+1
    end
    for level=2,21 do
        if expanded and defer_third and level==17 then
            -- At maximum rank even the owner's starter cannot fill the alternate
            -- card position. The normal common-card pool must remain available.
            local b=heroes[2].build
            assert(#b.slots==2)
            for _,id in ipairs(b.slots) do
                while Build.spell_level(b,id)<Build.max_spell_level do assert(Build.apply(b,id)) end
            end
        end
        if not g.paused() then
            local target=level
            if not pace and (level==12 or level==19) then target=level+1 end
            earn(target)
        end
        for seat=1,2 do
            local s=g.choice_state(seat)
            local b=heroes[seat].build
            assert(s.level==level and s.kind=='level')
            local new=find(s.choices,'new_spell')
            if expanded and new and new.slot>=3 then
                assert(find(s.choices,'spell_level') or find(s.choices,'generic'),'forced slot acquisition at '..level)
                if seat==2 and defer_third and level==17 then
                    local common=assert(find(s.choices,'generic'))
                    assert(common.roll~=nil and not find(s.choices,'spell_level') and #s.choices==3)
                end
            end
            for _,c in ipairs(s.choices) do
                if c.category=='new_spell' then
                    assert(c.slot==#b.slots+1 and (c.slot<3 or level>=13) and (c.slot<4 or level>=20))
                end
            end
            local chosen=find(s.choices,'generic') or find(s.choices,'spell_level') or new
            if level==3 then
                chosen=assert(new)
                if expanded and seat==2 then
                    for _,c in ipairs(s.choices) do if c.id=='SP_013' then chosen=c end end
                end
            elseif level==13 and (seat==1 or not defer_third) then
                chosen=assert(new)
            elseif level==20 and (seat==1 or expanded or defer_third) then
                chosen=assert(new)
                assert(chosen.slot==(defer_third and seat==2 and 3 or 4))
            end
            if level==12 or level==19 and #b.slots==3 then
                assert(not new)
                local forbidden
                for _,id in ipairs(expanded and Build.spells or {'SP_003','SP_007','SP_013'}) do
                    if Build.spell_level(b,id)==0 then forbidden=id;break end
                end
                if forbidden then assert(not submit(g,seat,s,forbidden)) end
            end
            if level==20 and seat==2 and not expanded and not defer_third then assert(not new and chosen.category=='generic') end
            if level==13 or level==20 then old[seat]=s end
            complete(seat,s,assert(chosen,'no legal pick at '..level..' seat '..seat))
        end
        if level==20 then
            for seat=1,2 do
                local event=g.choice_state(seat)
                assert(event.kind=='event' and event.batch_id~=old[seat].batch_id)
                assert(submit(g,seat,event,event.choices[1].id))
            end
        end
        while g.choice_state(1).kind=='attune' do
            for seat=1,2 do
                local s=g.choice_state(seat)
                if s.kind=='attune' and s.reward_id and not s.submitted then
                    assert(submit(g,seat,s,s.choices[1].id))
                end
            end
        end
    end
    assert(not g.paused() and #f:records('SPELL_UPGRADE_QUEUED')==child_count)
    assert(#heroes[1].build.slots==4 and #heroes[2].build.slots==(expanded and not defer_third and 4 or 3))
    print(('PASS %s/%s: independent slots 2/3/4, rewards 12/13 and 19/20, live stats, duplicates, level-20 event, delayed third=%s, %d follow-ups')
        :format(expanded and 'expanded' or 'ordinary',pace or 'batched',tostring(defer_third==true),child_count))
end

exercise(false,nil)
exercise(false,nil,true)
exercise(true,'tuned')
exercise(true,'tuned',true)

local direct=Build.new(nil,true)
for _,spell in ipairs({'SP_006','SP_011','SP_018'}) do
    local ok,c=Build.apply(direct,spell)
    assert(ok and c.after==1)
end
assert(Build.preview(direct,'SP_011',nil,12).after==2 and not Build.preview(direct,'SP_007',nil,20))
print('PASS direct spell grants remain rank one; owned spells remain upgradable at capacity and below the new gates')

-- If another source changes the build while a card is visible, an acquisition
-- click must never silently turn into a different spell level or slot.
local f=fixture(false)
local h=f:hero(1,0,0)
local g=Progression.new(f.world,f.c,{card_roll=function() return 0 end})
for i=1,5 do
    assert(g.on_enemy_death({id=90+i,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},0,0))
end
for _=1,12 do f.t=f.t+1;g.step(true) end
g.activate_pending()
local first=g.choice_state(1)
assert(first.level==2 and submit(g,1,first,first.choices[1].id))
local parent=g.choice_state(1)
local shown=assert(find(parent.choices,'new_spell'))
assert(f.c.apply_upgrade(h,shown.id))
local ok,reason=submit(g,1,parent,shown.id)
local refreshed=g.choice_state(1)
assert(not ok and reason=='offer_changed' and refreshed.reward_id==parent.reward_id and refreshed.revision>parent.revision)
assert(#h.build.slots==2 and Build.spell_level(h.build,shown.id)==1 and not find(refreshed.choices,'new_spell'))
assert(#f:records('SPELL_UPGRADE_QUEUED')==0)
print('PASS stale acquisition refreshes its visible offer, preserving slot, spell level and reward')
