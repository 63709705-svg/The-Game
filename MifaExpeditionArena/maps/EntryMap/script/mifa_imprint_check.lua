-- Native reward buttons are pressed by their owning clients. All changes to combat
-- wait for the same set of synchronized owner acknowledgements on every client.
local Check={}
function Check.start(ctx)
    local growth,combat,view=ctx.growth,ctx.combat,ctx.choice_view
    local count=ctx.expected_players
    return require('mifa_native_scenario').start(ctx,'IMPRINT',270,function(wait,await,check,owners)
        local function place(actor,x,y)
            actor.unit:stop()
            actor.unit:set_point(ctx.point(x,y),false)
        end
        local function shoot(hero,actor)
            local shot=assert(combat.cast(hero),'no_target')
            assert(shot.target==actor,'wrong_target')
            await(function() return shot.resolved end,12,'unresolved_spell')
        end
        local function drop(kind,x,y,hero)
            for _,p in ipairs({{x,y},{500,-380},{-440,190},{100,-600}}) do
                local actor=ctx.enemies.spawn(p[1],p[2],{kind=kind,hp=10,fixture=true,stationary=true})
                if actor then place(actor,x,y);actor.unit:kill_by(hero.unit);return end
            end
            error('missing_xp_fixture')
        end
        owners('prepare_visible',function()
            return #ctx.roster()==count and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible
        end)
        wait(6)
        owners('native_roster_and_start',function(id)
            if #ctx.roster()~=count or ctx.training.phase()~='prepare' then return false end
            return id~=1 or ctx.round_view.test_native_click('start')
        end)
        await(function() return ctx.training.phase()=='battle' end,60,'battle')
        ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false);combat.set_autocast(false)
        await(function() return ctx.seal.state().phase=='active' end,420,'no_seals')
        local h=combat.hero(1)
        local targets=ctx.seal.state().targets
        for i,m in ipairs(targets) do
            local a=m.actor
            place(h,m.x-84,m.y)
            shoot(h,a);shoot(h,a)
            if i==1 and count>=2 then
                local mate=combat.hero(2)
                place(mate,m.x+84,m.y)
                local first,other=assert(combat.cast(h)),assert(combat.cast(mate))
                check('two_native_owners_same_target',h.player:get_id()==1 and mate.player:get_id()==2 and h.unit~=mate.unit
                    and first.target==a and other.target==a and a.unit:get_hp()==10)
                wait(1)
                check('one_break_for_two_casts',first.resolved and other.cancel_reason=='target_dead' and a.deaths==1 and ctx.seal.state().remaining==2)
                place(mate,-430,160)
            elseif i<3 then shoot(h,a) end
        end
        local last=targets[3]
        local x,y=last.x-84,last.y
        place(h,-430,-160)
        drop('EN_001',x,y,h);drop('EN_005',x,y,h)
        await(function() return #growth.orbs()==2 end,20,'xp_not_on_ground')
        await(function() return ctx.tick()%2==1 end,3,'pickup_frame')
        for seat=2,count do place(combat.hero(seat),x-55,y) end
        place(h,x,y)
        await(function()
            local drops=growth.orbs()
            return #drops==2 and drops[1].flight_remaining==1 and drops[2].flight_remaining==1
        end,9,'shard arrival alignment')
        local lethal=assert(combat.cast(h))
        assert(lethal.target==last.actor)
        wait(1)
        local tick=ctx.tick()
        local queue=growth.queue(1)
        check('same_tick_level_before_seal',lethal.resolved and ctx.seal.state().ended==tick and ctx.seal.state().phase=='success'
            and growth.state().level==2 and growth.state().total==10 and #queue==2 and queue[1].kind=='level'
            and queue[2].kind=='event' and not queue[2].options[2],('battle_tick=%d owners=%d'):format(tick,count))
        wait(6)
        owners('native_upgrade',function(id)
            local s=growth.choice_state(id)
            return s.kind=='level' and #s.choices==3 and view.test_native_click(1+(id-1)%3)
        end)
        await(function() return growth.choice_state(1).kind=='event' end,60,'event_not_opened')
        owners('single_centered_imprint',function(id)
            local s,ui=growth.choice_state(id),view.inspect()
            if s.kind~='event' or #s.choices~=1 or s.choices[1].id~='AU_007' or ui.kind~='event'
                or ui.visible_button_count~=1 or ui.hidden_panel_visible_buttons~=0
                or math.abs(ui.buttons[1].x-ui.width/2)>2 then return false end
            if id==1 and arg.lua_mifa_capture=='yes' then
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures','imprint_'..ctx.run..'_award',1600,900)
            end
            return true
        end)
        wait(6)
        owners('first_native_imprint',function(id) return id~=1 or view.test_native_click(1) end)
        if count>1 then
            owners('owner_waits_for_team',function(id)
                if id~=1 then return true end
                local ui=view.inspect()
                return growth.choice_state(id).submitted and ui.submitted and ui.visible_button_count==0
            end)
            owners('other_native_imprints',function(id) return id==1 or view.test_native_click(1) end)
        end
        await(function() return not growth.paused() end,90,'event_not_closed')
        owners('replay_native_claim',function() return view.test_repeat() end)
        wait(5)
        for id=1,count do
            local h2=combat.hero(id)
            check('one_rank_P'..id,#growth.queue(id)==0 and combat.spell_stats(h2).ranks.AU_007==1
                and not combat.preview_upgrade(h2,'AU_007') and not combat.apply_upgrade(h2,'AU_007'))
        end
        if count==4 then require('mifa_imprint_coop_check').run(ctx,wait,await,check) end
        require('mifa_burst_check').run(ctx,wait,await,check)
    end)
end
return Check
