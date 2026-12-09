-- Drive the personal follow-up through the same native buttons as the original choice.
local Check={}

function Check.learners(ctx,select)
    local pending={}
    for _,seat in ipairs(ctx.roster()) do
        local state=ctx.growth.choice_state(seat)
        for _,card in ipairs(state.choices) do
            if card.category=='new_spell' and card.id==select(seat) then
                pending[seat]={spell=card.id,level=card.after,batch=state.batch_id,parent=state.reward_id}
            end
        end
    end
    return pending
end

function Check.complete(ctx,owners,wait,await,label,pending,record_panel)
    if not next(pending) then return end
    local function ready(seat)
        local expected=pending[seat]
        if not expected then return true end
        local s,ui=ctx.growth.choice_state(seat),ctx.choice_view.inspect()
        if s.kind~='spell_upgrade' or s.spell_id~=expected.spell or s.reward_id==expected.parent
            or s.batch_id~=expected.batch or ui.spell_id~=expected.spell or not ui.visible
            or ctx.combat.spell_stats(ctx.combat.hero(seat),expected.spell).spell_level~=expected.level
            or (ui.reward_id and ui.reward_id~=s.reward_id)
            or #s.choices==0 or #s.choices~=ui.visible_button_count then return false end
        for i,c in ipairs(s.choices) do
            local b=ui.buttons[i]
            if c.spell_id~=expected.spell or c.after<=c.before or not b or b.id~=c.id or not b.visible then return false end
        end
        return true
    end
    local snapshots={}
    local function selected_stat(seat,spell)
        if record_panel and seat%2==1 and spell=='SP_007' then return 'damage' end
        return 'frequency'
    end
    -- Read shared combat state on both clients, before either local UI can send its pick.
    if arg.lua_mifa_capture=='yes' then
        for _,seat in ipairs(ctx.roster()) do
            local expected=pending[seat]
            if expected then
                local hero=ctx.combat.hero(seat)
                local stat=selected_stat(seat,expected.spell)
                local by_spell={}
                for _,id in ipairs(hero.build.slots) do by_spell[id]=ctx.combat.spell_stats(hero,id)[stat] end
                local s=ctx.growth.choice_state(seat)
                for _,card in ipairs(s.choices) do
                    if card.stat==stat and card.spell_id==expected.spell then
                        assert(math.abs(by_spell[expected.spell]-card.before)<.00001,'special preview before')
                        snapshots[seat]={values=by_spell,stat=stat,card=card}
                    end
                end
                assert(snapshots[seat],'missing new spell preview')
            end
        end
    end
    local function choose(seat)
        if not pending[seat] then return true end
        local s=ctx.growth.choice_state(seat)
        -- Use different choices in the build room. Keep base hit damage in the spell range fixtures.
        local stat=selected_stat(seat,s.spell_id)
        for i,c in ipairs(s.choices) do
            if c.stat==stat then
                ctx.record('SPECIAL_NATIVE_PICK',('stage=%s seat=%d spell=%s slot=%d starting_level=%d batch=%s parent=%s reward=%s option=%s stat=%s before=%.6f after=%.6f')
                    :format(label,seat,s.spell_id,#ctx.combat.hero(seat).build.slots,pending[seat].level,s.batch_id,pending[seat].parent,
                        s.reward_id,c.id,c.stat,c.before,c.after))
                return ctx.choice_view.test_native_click(i)
            end
        end
        return false
    end
    if record_panel then
        owners('special_offer_'..label,ready)
        if arg.lua_mifa_capture=='yes' then
            y3.player.with_local(function(player)
                local id=player:get_id()
                if pending[id] then GameAPI.screenshot_func_for_lua('MifaArenaCaptures',
                    ('special_%s_p%d_%s'):format(ctx.run,id,label),1280,720) end
            end)
            wait(3)
        end
        owners('special_pick_'..label,choose)
    else
        -- Native controls become visible before their first rendered input frame.
        -- Use the same presentation interval as the parent spell-selection fixture.
        wait(5)
        if arg.lua_mifa_capture=='yes' then
            y3.player.with_local(function(p)
                local id=p:get_id()
                if pending[id] and #ctx.combat.hero(id).build.slots==4 and ready(id) then
                    GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('special_%s_p%d_%s'):format(ctx.run,id,label),1280,720)
                end
            end)
        end
        local sent=false
        await(function()
            y3.player.with_local(function(p)
                local id=p:get_id()
                if not sent and pending[id] and ready(id) then sent=choose(id) end
            end)
            for seat,expected in pairs(pending) do
                local s=ctx.growth.choice_state(seat)
                if s.batch_id==expected.batch and not s.submitted then return false end
            end
            return true
        end,100,'special upgrade not confirmed: '..label)
    end
    for _,seat in ipairs(ctx.roster()) do
        local snap=snapshots[seat]
        if snap then
            local hero=ctx.combat.hero(seat)
            local spell=pending[seat].spell
            for id,old in pairs(snap.values) do
                local current=ctx.combat.spell_stats(hero,id)
                local target=id==spell and snap.card.after or old
                assert(math.abs(current[snap.stat]-target)<.00001,'special combat stat '..id)
            end
            local stats=ctx.combat.spell_stats(hero,spell)
            assert(stats.spell_level==pending[seat].level,'special changed acquired spell level')
            ctx.record('SPECIAL_CONFIRMED',('stage=%s seat=%d spell=%s stat=%s value=%.6f level=%d slots=%d')
                :format(label,seat,spell,snap.stat,stats[snap.stat],stats.spell_level,#hero.build.slots))
        end
    end
end

return Check
