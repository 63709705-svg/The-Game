-- A real seal reward is followed by controlled empty-pool event receipts.
local Account=require 'mifa_account'
local Build=require 'mifa_spell_build'
local Check={}
local sizes={eventpinsolo=1,eventpinpair=2,eventpintrio=3}
local function definitions(version)
    local function def(id,policy)
        return {id=id,event=id,version=version,relic='RL_015',target=version==1 and 6 or 9,
            migrations=version==2 and {[1]=policy} or nil}
    end
    return {def('TEST_CARRY',{mode='inherit'}),def('TEST_SCALE',{mode='scale',numerator=3,denominator=2})}
end
function Check.prepare(backend,run,record)
    local current=definitions(2)
    for seat=1,sizes[arg.lua_mifa_chest_check] do
        local player,ns=y3.player.get_by_id(seat),'T'..run
        assert(Account.seed_legacy(player,ns,{balance=650,rank=0,hunt_unlocked=true,paid={}},backend))
        local old=Account.open(player,backend,ns,definitions(1))
        assert(old.load())
        assert(old.buy('pin',0,'prepare','RS_019'))
        assert(old.buy('ban',0,'prepare','RS_018'))
        local id=seat==2 and 'TEST_SCALE' or 'TEST_CARRY'
        local initial=({2,3,0})[seat]
        for i=1,initial do assert(old.quest_event('seed'..i,{id})) end
        local function reload() local store=Account.open(player,backend,ns,current);local ok,_,p=store.load();assert(ok);return p end
        local p=reload()
        local q=p.relic_quests and p.relic_quests[id]
        local result=q and q.progress or 0
        assert(result==({2,4,0})[seat] and (not q or q.version==2 and not q.completed))
        local repeat_load=reload()
        assert(p.revision==repeat_load.revision and (not p.relic_unlocks or not p.relic_unlocks.RL_015))
        record('EVENT_PIN_MIGRATION',('seat=%d task=%s initial=%d result=%d version=%d revision=%d reopened=%d')
            :format(seat,id,initial,result,q and q.version or 0,p.revision,repeat_load.revision))
    end
    return current
end
function Check.start(ctx)
    local g,c,v=ctx.growth,ctx.combat,ctx.choice_view
    local suite,count=arg.lua_mifa_chest_check,ctx.expected_players
    local stale,empty=0,{}
    require('mifa_native_scenario').start(ctx,suite:upper(),300,function(wait,await,check,owners)
        local room=require('mifa_native_relic_expedition')(ctx,wait,await,owners,'EVENT_PIN',{})
        local function panel(stage)
            owners('panel_'..stage,function(seat)
                local s,u=g.choice_state(seat),v.inspect()
                if not (u.visible and u.reward_id==s.reward_id and u.revision==s.revision and u.visible_button_count==#s.choices)
                    or u.reroll_visible or s.rerolls~=nil then return false end
                local ids,x,y={},{},{}
                for i,card in ipairs(s.choices) do
                    local b=u.buttons[i]
                    if not b.visible or b.id~=card.id or b.pinned~=(card.pinned==true) then return false end
                    ids[i],x[i],y[i]=card.id,('%.3f'):format(b.x),('%.3f'):format(b.y)
                end
                ctx.record('EVENT_PIN_PANEL',('stage=%s seat=%d batch=%s reward=%s rev=%d offer=%s ids=%s x=%s y=%s pins=%d fixed=%s slot=%d')
                    :format(stage,seat,s.batch_id,s.reward_id,s.revision,s.offer_kind,table.concat(ids,','),table.concat(x,','),table.concat(y,','),
                            s.pins,s.pinned or 'none',s.pin_slot or 0))
                return true
            end)
        end
        local function press(action,slot)
            local before=g.choice_state(1).revision
            owners('mode_'..action,function(seat)return seat~=1 or v.test_native_click(action) end)
            owners('card_'..action,function(seat)return seat~=1 or v.inspect().action_mode==action and v.test_native_click(slot) end)
            await(function()return g.choice_state(1).revision>before end,70,action);wait(4)
        end
        local function cap(seat,id)
            local hero=c.hero(seat)
            for _=1,30 do
                if not c.preview_upgrade(hero,id) then return end
                assert(c.apply_upgrade(hero,id))
            end
            assert(not c.preview_upgrade(hero,id),'did not reach cap '..id)
        end
        local function exhaust(seat)
            for _,id in ipairs(Build.imprints) do cap(seat,id) end
            cap(seat,'UG_009')
        end
        local function earn(id)
            local fact={round=ctx.round(),tick=ctx.tick(),event=id}
            g.on_event_success(fact);g.on_event_success(fact);g.activate_pending()
            wait(5)
        end
        local function award(stage,minseat)
            for seat=minseat,count do
                local target=g.choice_state(seat).choices[1].id
                local previous=c.hero(seat).build[target] or 0
                owners('award_'..stage..'_p'..seat,function(n)return n~=seat or v.test_native_click(1) end)
                await(function()return (c.hero(seat).build[target] or 0)==previous+1 end,60,'choice award '..target)
                wait(3)
            end
            await(function()return not g.paused() end,60,'closed '..stage)
        end
        room.start(1)
        ctx.seek_echo_objective('EV_002')
        await(function()return ctx.seal.state().phase=='active' end,20,'seal open')
        local h=c.hero(1)
        for _,m in ipairs(ctx.seal.state().targets) do
            room.place(h,m.x-84,m.y)
            for _=1,10 do
                if not c.alive(m.actor) then break end
                local shot=assert(c.cast(h,m.actor))
                await(function()return shot.resolved end,20,'seal break')
            end
        end
        await(function()return ctx.seal.state().phase=='success' and g.choice_state(1).kind=='event' end,70,'event cards')
        wait(5);panel('open')
        local initial=g.choice_state(1)
        assert(#initial.choices==3 and initial.offer_kind=='imprint')
        press('pin',2)
        local previous=stale
        owners('replay_pin',function(seat)return seat~=1 or v.test_repeat() end)
        await(function()return stale>previous end,50,'old request')
        panel('fixed');room.capture('fixed')
        press('banish',1)
        panel('refreshed')
        local before=g.choice_state(1)
        for _,id in ipairs(Build.imprints) do cap(1,id) end
        -- Simulate a delayed redraw request in the synchronized handler's
        -- simulation step, before the next control tick refreshes eligibility.
        for attempt=1,2 do
            local ok,why=g.reroll(1,before.round,before.batch_id,before.reward_id,before.revision)
            local s=g.choice_state(1)
            check('denied_imprint_redraw_'..attempt,not ok and why=='wrong_kind' and s.reward_id==before.reward_id
                and s.revision==before.revision and s.pinned==before.pinned and s.pin_slot==before.pin_slot
                and #s.choices==2 and s.choices[1].id==before.choices[1].id and s.choices[2].id==before.choices[2].id
                and s.remaining_ticks==before.remaining_ticks and s.pins==before.pins and s.banishes==before.banishes,
                ('reason=%s rev=%d fixed=%s slot=%d options=%s,%s'):format(why,s.revision,
                    tostring(s.pinned),s.pin_slot or 0,s.choices[1].id,s.choices[2].id))
        end
        await(function()return g.choice_state(1).offer_kind=='generic' end,60,'fallback')
        wait(4);panel('fallback');room.capture('fallback')
        assert(g.choice_state(1).choices[1].id=='UG_009' and not g.choice_state(1).pinned and g.choice_state(1).pins==0)
        local fallback=g.choice_state(1)
        local ok,why=g.reroll(1,fallback.round,fallback.batch_id,fallback.reward_id,fallback.revision)
        check('denied_event_fallback_redraw',not ok and why=='wrong_kind' and g.choice_state(1).revision==fallback.revision
            and g.choice_state(1).choices[1].id=='UG_009',('reason=%s rev=%d option=UG_009'):format(why,fallback.revision))
        award('fallback',1)
        exhaust(1)
        earn('EV_001')
        check('empty_owner',empty['r1.EV_001.1']==1 and #g.queue(1)==0)
        if count>1 then award('partial',2) end
        for seat=2,count do exhaust(seat) end
        earn('EV_004')
        for seat=1,count do
            check('empty_p'..seat,empty['r1.EV_004.'..seat]==1 and #g.queue(seat)==0)
        end
        owners('empty_hud',function()return not g.paused() and not v.inspect().visible end)
        room.capture('empty')
    end)
    return function(kind,detail)
        if kind=='CHOICE_CARD_ACTION_SYNC' and detail:find('reason=stale_offer',1,true) then stale=stale+1 end
        if kind=='CHOICE_UNAVAILABLE' then
            local batch,seat=detail:match('batch=(%S+) player=(%d+)')
            local key=batch..'.'..seat;empty[key]=(empty[key] or 0)+1
        end
    end
end
return Check
