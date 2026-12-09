-- One local Y3 client. Use the real card generator, visible panel and per-round edit allowances.
local Check={}

local function hand(state)
    local result={}
    for i,card in ipairs(state.choices) do result[i]=card.id..'/'..(card.tier or 0) end
    return table.concat(result,',')
end

function Check.start(ctx,seed)
    local growth,combat,view=ctx.growth,ctx.combat,ctx.choice_view
    local draws=0
    local function wait() coroutine.yield() end
    local function state() return growth.choice_state(1) end
    local function visible(s)
        local panel=view.inspect()
        assert(panel.visible and panel.revision==s.revision and panel.reward_id==s.reward_id)
        assert(panel.visible_button_count==#s.choices)
        for i,card in ipairs(s.choices) do assert(panel.buttons[i].visible and panel.buttons[i].id==card.id) end
        return panel.token
    end
    local function sample(stage)
        local s=state()
        view.step()
        visible(s)
        ctx.record('SYNC06_NATIVE',('stage=%s seat=1 level=%d revision=%d batch=%s reward=%s rng_seq=%d seed_state=%s rerolls=%d banishes=%d candidates=%s')
            :format(stage,growth.state().level,s.revision,s.batch_id,s.reward_id,draws,tostring(y3.math.get_random_seed()),
                s.rerolls or 0,s.banishes or 0,hand(s)))
        return s
    end
    local function picture(name)
        if arg.lua_mifa_capture=='yes' then
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures','choice_'..ctx.run..'_sync06_'..name,1600,900)
        end
    end
    local function reopen(stage,take_picture)
        local before=sample(stage..'_before')
        local token,count,prior=visible(before),draws,y3.math.get_random_seed()
        if take_picture then picture('open') end
        view.reset()
        assert(not view.inspect().visible)
        local after=sample(stage..'_after')
        assert(token==visible(after) and hand(before)==hand(after) and draws==count)
        assert(before.rerolls==after.rerolls and before.banishes==after.banishes and y3.math.get_random_seed()==prior)
        if take_picture then picture('reopen') end
        return after
    end
    local function submit_or_drop()
        local s=state()
        if s.reward_id then
            assert(growth.submit(1,s.round,s.batch_id,s.reward_id,s.choices[1].id,'ui',s.revision))
            wait()
            return
        end
        local hero=combat.hero(1)
        local mob
        for _,p in ipairs({{720,0},{0,-320},{0,320}}) do
            mob=ctx.enemies.spawn(p[1],p[2],{kind='EN_005',fixture=true,stationary=true,hp=10})
            if mob then break end
        end
        assert(mob,'could not spawn XP source')
        local total=growth.state().total
        mob.unit:set_point(hero.unit:get_point(),false)
        mob.unit:kill_by(hero.unit)
        for _=1,32 do
            wait()
            if growth.state().total>total then return end
        end
        error('no XP from native drop')
    end
    local function level(n)
        for _=1,100 do
            local s=state()
            if growth.state().level==n and s.kind=='level' and s.reward_id then return end
            submit_or_drop()
        end
        error('level hand did not open: '..n)
    end
    local previous_seed=y3.math.get_random_seed()
    local routine=coroutine.create(function()
        local hero=assert(combat.hero(1))
        ctx.enemies.set_spawning(false)
        ctx.enemies.set_ai(false)
        combat.set_autocast(false)
        hero.unit:set_point(ctx.point(0,0),false)
        hero.build.reroll_allowance,hero.build.banish_allowance=1,1
        y3.game.set_random_seed(seed)
        ctx.record('SYNC06_NATIVE_INPUT',('seed=%d seat=1 rerolls=1 banishes=1'):format(seed))
        level(2)
        sample('tutorial')
        assert(draws==0)
        level(4)
        local s=reopen('ordinary',true)
        local count=draws
        assert(count>0 and growth.reroll(1,s.round,s.batch_id,s.reward_id,s.revision))
        assert(draws>count)
        s=reopen('rerolled')
        local excluded=s.choices[1].id
        count=draws
        assert(growth.banish(1,s.round,s.batch_id,s.reward_id,s.revision,excluded) and draws==count)
        s=reopen('banished')
        assert(#s.choices==2 and growth.is_banished(1,'level',excluded))
        level(8)
        s=reopen('next_ordinary')
        for _,card in ipairs(s.choices) do assert(card.id~=excluded) end
        assert(s.rerolls==0 and s.banishes==0 and draws>count)
    end)
    local timer
    timer=y3.timer.loop(.05,function()
        local ok,err=coroutine.resume(routine)
        if not ok or coroutine.status(routine)=='dead' then
            timer:remove()
            y3.game.set_random_seed(previous_seed)
            if not ok then ctx.record('CARD_REPLAY_ERROR','detail='..tostring(err):gsub('%s','_')) end
            ctx.record('CARD_REPLAY_END',('failures=%d seed=%d draws=%d'):format(ok and 0 or 1,seed,draws))
            y3.timer.wait(1,function() y3.player.get_by_id(1):exit_game() end)
        end
    end)
    return function(event)
        if event=='CHOICE_RNG' then draws=draws+1 end
    end
end
return Check
