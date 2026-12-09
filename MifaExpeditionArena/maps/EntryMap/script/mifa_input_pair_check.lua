-- Two local owners exercise the normal synchronized movement handler. Card selection
-- is left to a mouse click in each game window. Input receipts and native positions
-- are separate observations so an offline verifier can measure the outcome.
local Check = {}

function Check.start(ctx)
    local native_cards = arg.lua_mifa_native_cards == 'yes'
    local recovery = arg.lua_mifa_move_recovery == 'yes' and require('mifa_move_recovery_check').new(ctx)
    local stage, step = 'setup', 0
    local accepted, expected = {}, {}
    local read_pointer
    if not native_cards then
        -- These per-window observations are never sent to another client or read
        -- by the game simulation. Coordinates are returned in Y3's native space.
        local last_x, last_y
        local function flag(value)
            if value == true or value == 1 then return '1' end
            if value == false or value == 0 then return '0' end
            return 'unknown'
        end
        local function position(owner, kind, swallowed)
            local x = y3.helper.tonumber(owner:get_mouse_pos_x())
            local y = y3.helper.tonumber(owner:get_mouse_pos_y())
            if kind == 'sample' and last_x ~= nil and x == last_x and y == last_y then return end
            last_x, last_y = x, y
            local ok, blocked = pcall(GameAPI.get_is_cursor_blocked_by_ui, owner.handle)
            local blocked_value = ok and flag(blocked) or 'unknown'
            ctx.record('INPAIR_POINTER', ('seat=%d stage=%s step=%d kind=%s ui_x=%s ui_y=%s cursor_blocked_by_ui=%s click_swallowed_by_ui=%s')
                :format(owner:get_id(),stage,step,kind,x and ('%.2f'):format(x) or 'unknown',
                    y and ('%.2f'):format(y) or 'unknown',blocked_value,swallowed))
        end
        local reported_error = false
        local function observe(owner, kind, swallowed)
            local ok, err = pcall(position,owner,kind,swallowed)
            if not ok and not reported_error then
                reported_error = true
                ctx.record('INPAIR_POINTER_ERROR', 'stage=' .. stage .. ' detail=' .. tostring(err):gsub('%s+','_'))
            end
        end
        y3.game:event('本地-鼠标-按下','LEFT',function(_, data)
            observe(data.player,'down',flag(data.is_click_swallowed_by_ui))
        end)
        y3.game:event('本地-鼠标-抬起','LEFT',function(_, data)
            observe(data.player,'up','unavailable')
        end)
        read_pointer = function()
            y3.player.with_local(function(owner) observe(owner,'sample','unavailable') end)
        end
    end
    local function begin(name)
        stage, step = name, 0
        ctx.record('INPAIR_STAGE', 'name=' .. name)
    end
    local function capture(name)
        if arg.lua_mifa_capture ~= 'yes' then return end
        y3.player.with_local(function(owner)
            local seat = owner:get_id()
            local stem = ('inpair_%s_p%d_%s'):format(ctx.run, seat, name)
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures', stem, 1280, 720)
            ctx.record('INPAIR_CAPTURE', ('seat=%d stage=%s file=%s.png'):format(seat, name, stem))
        end)
    end
    require('mifa_native_scenario').start(ctx, 'INPAIR', 340, function(wait, await, check, owners)
        owners('prepare', function()
            local panel = ctx.round_view.inspect()
            return #ctx.roster() == 2 and ctx.training.phase() == 'prepare' and panel.visible
        end)
        wait(12)
        capture('camp')
        owners('start', function(seat)
            return seat ~= 1 or ctx.round_view.test_native_click('start')
        end)
        await(function() return ctx.training.phase() == 'battle' end, 120, 'battle_start_timeout')
        local heroes = {assert(ctx.hero(1)), assert(ctx.hero(2))}
        ctx.enemies.set_spawning(false)
        ctx.enemies.set_ai(false)
        ctx.combat.set_autocast(false)
        for _, enemy in ipairs(ctx.combat.enemies()) do ctx.combat.remove(enemy, 'input_pair_setup') end
        ctx.record('INPAIR_BEGIN', 'hz=20 owners=2 input=local_handler_injection cards=' .. (native_cards and 'native_control' or 'external_mouse'))
        for id, hero in ipairs(heroes) do
            hero:event('单位-接收命令', function(_, data)
                local p = data.point
                ctx.record('INPAIR_ORDER', ('stage=%s step=%d player=%d cmd=%s point=%d target_x=%.3f target_y=%.3f')
                    :format(stage, step, id, tostring(data.cmd_type):gsub('%s+', '_'), p and 1 or 0,
                        p and p:get_x() or 0, p and p:get_y() or 0))
            end)
        end
        local function sample()
            step = step + 1
            if read_pointer and stage == 'card_open' and (step == 1 or step % 4 == 0) then
                read_pointer()
            end
            for id, hero in ipairs(heroes) do
                local p = hero:get_point()
                local x, y = p:get_x(), p:get_y()
                ctx.record('INPAIR_SAMPLE',
                    ('stage=%s step=%d player=%d x=%.3f y=%.3f moving=%d speed=%.3f road=%d paused=%d')
                    :format(stage, step, id, x, y, hero:is_moving() and 1 or 0,
                        hero:get_attr('移动速度'), ctx.road.contains(x,y) and 1 or 0, ctx.growth.paused() and 1 or 0))
            end
        end
        local function advance(n)
            for _ = 1,n do wait(1); sample() end
        end
        local function key(chords, down)
            y3.player.with_local(function(owner)
                local id = owner:get_id()
                local chord = chords[id]
                for i = 1,#chord do
                    local k = chord:sub(i,i)
                    ctx.record('INPAIR_EDGE', ('stage=%s step=%d seat=%d key=%s down=%d source=injected')
                        :format(stage,step,id,k,down and 1 or 0))
                    ctx.set_local_key(k,down,'injected')
                end
            end)
        end
        local function place(id, x, y)
            heroes[id]:stop()
            heroes[id]:set_point(ctx.point(x,y),false)
        end
        local function lanes()
            begin('setup')
            place(1,500,800)
            place(2,500,1300)
            wait(28) -- let any pre-existing stone-road speed bonus expire
        end
        local function run_direction(name, chord)
            lanes()
            begin(name)
            key({chord,chord},true)
            advance(35)
            capture(name)
            begin('stop_' .. name)
            key({chord,chord},false)
            advance(30)
            capture('stop_' .. name)
        end
        run_direction('axis','W')
        run_direction('diagonal','WD')
        local sides = ctx.layout.wall_probes()
        local function wall(name, first, second)
            begin('setup')
            local probes = {sides[first],sides[second]}
            local chords = {}
            for id, probe in ipairs(probes) do
                local normal_x, normal_y, lateral, edge = probe[3],probe[4],probe[5],probe[6]
                place(id, normal_x == 0 and lateral or (edge-300)*normal_x,
                    normal_y == 0 and lateral or (edge-300)*normal_y)
                chords[id] = probe[2]
                ctx.record('INPAIR_WALL', ('stage=%s player=%d side=%s nx=%d ny=%d edge=%.3f')
                    :format(name,id,probe[1],normal_x,normal_y,edge))
            end
            wait(12)
            begin(name)
            key(chords,true)
            advance(90)
            capture(name)
            begin('wall_release')
            key(chords,false)
            wait(12)
        end
        wall('wall_ns',1,2)
        wall('wall_ew',3,4)
        if recovery then recovery.run(owners,begin,lanes,advance,capture,check) end
        lanes()
        begin('card_before')
        advance(15)
        local xp = ctx.growth.state()
        local hero = heroes[1]
        local p = hero:get_point()
        for _ = 1,math.ceil((xp.threshold-xp.xp)/6) do
            local mob = assert(ctx.enemies.spawn(p:get_x(),p:get_y(),{kind='EN_005',fixture=true,stationary=true}))
            mob.unit:set_point(p,false)
            mob.unit:kill_by(hero)
        end
        for _ = 1,40 do
            if ctx.growth.paused() then break end
            advance(1)
        end
        check('choice_open',ctx.growth.paused())
        begin('card_open')
        for id = 1,2 do
            local offer = ctx.growth.choice_state(id)
            expected[id] = {batch=offer.batch_id, option=assert(offer.choices[1]).id}
        end
        -- Capture both clients before notifying the mouse driver. Neither this
        -- scenario nor the normal card UI automation helper clicks a card.
        advance(5)
        owners('card_visible',function(id)
            local view = ctx.choice_view.inspect()
            local button = view.buttons[1]
            return view.visible and button and button.visible and view.visible_button_count >= 2
        end)
        capture('card_open')
        y3.player.with_local(function(owner)
            local id = owner:get_id()
            local view, offer = ctx.choice_view.inspect(), ctx.growth.choice_state(id)
            local button = assert(view.buttons[1])
            ctx.record('INPAIR_CARD_READY', ('seat=%d index=1 option=%s x=%.2f y=%.2f width=%d height=%d remaining_ticks=%d batch=%s')
                :format(id,button.id,button.screen_x,button.screen_y,view.width,view.height,offer.remaining_ticks,offer.batch_id))
        end)
        if native_cards then
            -- Dispatch the native UI control only in the explicitly requested diagnostic.
            -- The default acceptance path requires a screen click in each window.
            for seat=1,2 do
                owners('native_card_'..seat,function(local_seat)
                    return local_seat ~= seat or ctx.choice_view.test_native_click(1)
                end)
                advance(4)
            end
        end
        for _ = 1,5000 do
            if not ctx.growth.paused() then break end
            advance(1)
        end
        check('choice_closed',not ctx.growth.paused())
        begin('card_after')
        advance(45)
        capture('card_after')
        check('battle_resumed',ctx.training.phase() == 'battle' and not ctx.growth.paused())
        check('two_ui_submissions',accepted[1] == 1 and accepted[2] == 1)
    end)
    return function(event, detail)
        if recovery then recovery.observe(event,detail) end
        if event ~= 'CHOICE_INPUT_SYNC' or stage ~= 'card_open' then return end
        local seat = tonumber(detail:match('source=(%d+)'))
        local offer = expected[seat]
        if offer and detail:match('origin=(%S+)') == 'ui' and detail:match('accepted=(%d+)') == '1'
            and detail:match('batch=(%S+)') == offer.batch and detail:match('option=(%S+)') == offer.option then
            accepted[seat] = (accepted[seat] or 0) + 1
        end
    end
end
return Check
