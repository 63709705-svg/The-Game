-- Follow the ordinary expedition reward path, with native kills providing the XP.
local Check={}
local Build=require 'mifa_spell_build'
local Special=require 'mifa_spell_pick_check'

function Check.start(ctx)
    local growth,combat=ctx.growth,ctx.combat
    local roles={'CH_002','CH_001'}
    local function screenshot(stage)
        if arg.lua_mifa_capture=='yes' then
            y3.player.with_local(function(p)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',
                    ('slotgates_%s_p%d_%s'):format(ctx.run,p:get_id(),stage),1280,720)
            end)
        end
    end
    local event_staged=false
    require('mifa_native_scenario').start(ctx,'SLOT_GATE',300,function(wait,await,check,owners)
        assert(ctx.expected_players==2 and ctx.expedition and ctx.pace_profile=='tuned')
        owners('camp_roles',function(seat)
            local v=ctx.role_view.inspect()
            return #ctx.roster()==2 and v.visible and v.buttons[roles[seat]] and v.buttons[roles[seat]].enabled
        end)
        wait(6)
        owners('select_roles',function(seat) return ctx.role_view.test_native_click(roles[seat]) end)
        owners('ready',function(seat)
            return ctx.role_selection.get(seat)==roles[seat] and ctx.training.state(1).can_start
                and ctx.round_view.inspect().visible
        end)
        wait(6)
        owners('start',function(seat) return seat==2 or ctx.round_view.test_native_click('start') end)
        await(function() return ctx.training.phase()=='battle' end,100,'camp start')
        ctx.enemies.set_ai(false)
        ctx.enemies.set_spawning(false)
        combat.set_autocast(false)
        for _,enemy in ipairs(combat.enemies()) do combat.remove(enemy,'slot_gate_setup') end
        local h=combat.hero(1)
        h.unit:stop()
        h.unit:set_point(ctx.point(0,0),false)
        combat.hero(2).unit:set_point(ctx.point(-610,380),false)
        for seat=1,2 do
            local hero=combat.hero(seat)
            assert(hero.role_id==roles[seat] and #hero.build.slots==1)
            ctx.record('SLOT_GATE_START',('seat=%d role=%s starter=%s expanded=%d')
                :format(seat,hero.role_id,hero.build.slots[1],ctx.expanded_spells and 1 or 0))
        end
        local function earn(level)
            local s=growth.state()
            assert(s.level==level-1)
            for _=1,math.ceil((s.threshold-s.xp)/6) do
                local mob
                for _,p in ipairs({{0,0},{500,-380},{-440,190},{100,-600},{550,480},{-650,290}}) do
                    mob=ctx.enemies.spawn(p[1],p[2],{kind='EN_005',hp=10,fixture=true,stationary=true})
                    if mob then break end
                end
                assert(mob,'XP target unavailable')
                mob.unit:set_point(h.unit:get_point(),false)
                mob.unit:kill_by(h.unit)
            end
            await(function() return growth.choice_state(1).kind=='level' and growth.state().level==level end,100,'level '..level)
        end
        local function choose(level,seat,state)
            local fresh,owned,general
            for _,card in ipairs(state.choices) do
                if card.category=='new_spell' then fresh=fresh or card
                elseif card.category=='spell_level' and (not owned or card.before<owned.before) then owned=card
                elseif card.category=='generic' and card.id~='UG_012' then general=general or card end
            end
            if level==3 or level==13 or level==20 and seat==1 or level==22 and seat==2 then
                return assert(fresh,'missing legal new spell for P'..seat..' at '..level)
            end
            if ctx.expanded_spells and seat==2 and (level==20 or level==21) then
                assert(fresh,'P2 was not offered a fourth spell at '..level)
                return assert(owned or general,'P2 cannot reserve the empty fourth slot at '..level)
            end
            if level==21 and seat==1 then return assert(owned,'missing owned spell at full slots') end
            return general or owned or assert(state.choices[1])
        end
        local function click_choice(seat,card)
            local s=growth.choice_state(seat)
            local ui=ctx.choice_view.inspect()
            if not ui.visible or ui.reward_id~=s.reward_id or ui.visible_button_count~=#s.choices then return false end
            for i,c in ipairs(s.choices) do
                if c.id==card.id and ui.buttons[i].id==card.id then return ctx.choice_view.test_native_click(i) end
            end
            return false
        end
        local function drain(level)
            -- Also support a naturally reached attunement; seats outside its batch have no button to press.
            while growth.paused() do
                local current=growth.choice_state(1)
                assert(current.kind=='attune' or current.kind=='event','unexpected queued reward after '..level)
                local batch=current.batch_id
                wait(6)
                owners('queued_'..batch,function(seat)
                    local s=growth.choice_state(seat)
                    return not s.reward_id or click_choice(seat,s.choices[1])
                end)
                await(function() return growth.choice_state(1).batch_id~=batch end,100,'queued reward not resolved')
            end
        end
        local last_level=ctx.expanded_spells and 22 or 21
        ctx.record('SLOT_GATE_ROUTE',('last_level=%d'):format(last_level))
        for level=2,last_level do
            earn(level)
            wait(6)
            local cards,previous={},{}
            for seat=1,2 do
                local s=growth.choice_state(seat)
                local hero=combat.hero(seat)
                previous[seat]=#hero.build.slots
                cards[seat]=choose(level,seat,s)
                local choices={}
                local limit=level<13 and 2 or level<20 and 3 or 4
                for i,c in ipairs(s.choices) do
                    choices[i]=c.id
                    if c.category=='new_spell' then
                        assert(previous[seat]<limit,'premature new spell '..level)
                        assert(c.after==(previous[seat]==1 and 1 or previous[seat]+1))
                    end
                end
                local c=cards[seat]
                ctx.record('SLOT_GATE_PICK',('level=%d seat=%d batch=%s reward=%s slots=%d offered=%s option=%s category=%s before=%.5f after=%.5f')
                    :format(level,seat,s.batch_id,s.reward_id,previous[seat],table.concat(choices,','),c.id,c.category,c.before,c.after))
            end
            local learners=Special.learners(ctx,function(seat) return cards[seat].id end)
            local milestone=level==13 or level==20
            if milestone or level==22 then
                owners('card_preview_'..level,function(seat)
                    local s,ui=growth.choice_state(seat),ctx.choice_view.inspect()
                    if ui.reward_id~=s.reward_id then return false end
                    for i,c in ipairs(s.choices) do
                        if c.category=='new_spell' and ui.buttons[i].values~=('第 %d 槽 · 术式 %d 级'):format(c.slot,c.after) then return false end
                    end
                    return true
                end)
                screenshot('offer'..level)
                wait(6)
            end
            owners('pick_'..level,function(seat) return click_choice(seat,cards[seat]) end)
            if milestone then
                owners('duplicate_'..level,function(seat) return not learners[seat] or ctx.choice_view.test_repeat() end)
            end
            Special.complete(ctx,owners,wait,await,'slot_level'..level,learners,true)
            drain(level)
            wait(3)
            for seat=1,2 do
                local c=cards[seat]
                local hero=combat.hero(seat)
                local n=#hero.build.slots
                local old=previous[seat]
                assert(n==old+(c.category=='new_spell' and 1 or 0))
                if c.category=='new_spell' or c.category=='spell_level' then
                    assert(combat.spell_stats(hero,c.id).spell_level==c.after)
                end
                local spells={}
                for i,id in ipairs(hero.build.slots) do spells[i]=id..':'..Build.spell_level(hero.build,id) end
                ctx.record('SLOT_GATE_BUILD',('level=%d seat=%d slots=%d spells=%s'):format(level,seat,n,table.concat(spells,',')))
            end
            if milestone or level==22 then
                owners('hud_'..level,function(seat)
                    local slots=combat.hero(seat).build.slots
                    local hud=ctx.growth_view.inspect().build_text or ''
                    if not hud:find(#slots..'/4',1,true) then return false end
                    for _,id in ipairs(slots) do
                        local label=Build.name(id)..' '..combat.spell_stats(combat.hero(seat),id).spell_level..'级'
                        if not hud:find(label,1,true) then return false end
                    end
                    return true
                end)
                screenshot('hud'..level)
                wait(4)
            end
        end
        check('finished',event_staged and growth.state().level==last_level and not growth.paused() and #h.build.slots==4
            and #combat.hero(2).build.slots==(ctx.expanded_spells and 4 or 3))
    end)
    return function(event,detail,round,tick)
        if not event_staged and event=='XP_LEVEL' and detail:match(' level=20 ') then
            -- Inject only the objective's completion signal; XP, reward ordering, UI and receipt processing are real.
            event_staged=true
            growth.on_event_success{event='EV_002',round=round,tick=tick}
            ctx.record('SLOT_GATE_EVENT_SIGNAL','objective=EV_002 alongside_level=20')
        end
    end
end
return Check
