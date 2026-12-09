-- Single client, real Y3 movement and projection. The local key handler is driven by the test.
local Check = {}
local keys = {'W','A','S','D'}

local function project(p)
    return y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
end

function Check.start(ctx)
    local hero, player = ctx.hero(1), y3.player.get_by_id(1)
    local cases, failures = 0, 0
    local function wait(ticks)
        for i=1,ticks do coroutine.yield() end
    end
    local function edge(chord, down)
        for _, key in ipairs(keys) do
            if chord:find(key,1,true) then ctx.set_local_key(key,down,'injected') end
        end
    end
    local function sample(view, chord, held)
        if not held then edge(chord,true) end
        wait(5)
        local start = hero:get_point()
        wait(14)
        local finish = hero:get_point()
        -- Project BOTH actual positions in the very same frame: the following camera may have moved.
        local a, b = project(start), project(finish)
        local sx, sy = b:get_x()-a:get_x(), b:get_y()-a:get_y()
        local right = (chord:find('D',1,true) and 1 or 0)-(chord:find('A',1,true) and 1 or 0)
        local up = (chord:find('W',1,true) and 1 or 0)-(chord:find('S',1,true) and 1 or 0)
        local wx, wy = finish:get_x()-start:get_x(), finish:get_y()-start:get_y()
        local score = (sx*right+sy*up)/math.max(0.001,math.sqrt((sx*sx+sy*sy)*(right*right+up*up)))
        local pass = score>=0.90 and sx*sx+sy*sy>=25 and wx*wx+wy*wy>=55^2
        if not pass then failures=failures+1 end
        cases=cases+1
        ctx.record('DIRECTION_SAMPLE',('view=%s chord=%s pass=%d world_x=%.2f world_y=%.2f screen_right=%.2f screen_up=%.2f score=%.3f yaw=%.3f held=%d')
            :format(view,chord,pass and 1 or 0,wx,wy,sx,sy,score,math.deg(y3.camera.get_attr_real('yaw')),held and 1 or 0))
        if not held then edge(chord,false);wait(4) end
    end
    local function rotate()
        for i=1,6 do
            ctx.camera.command(player,hero,'E')
            wait(3)
        end
        wait(7)
    end
    local function bearings(view)
        for _,chord in ipairs({'W','S','A','D','WD','SA','WA','SD'}) do sample(view,chord,false) end
        if arg.lua_mifa_capture == 'yes' then
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures','direction_'..ctx.run..'_'..view,1600,900)
        end
    end
    local function measure()
        wait(12)
        local mode = ctx.camera.developer and 'developer' or 'game'
        ctx.record('DIRECTION_BEGIN','camera='..mode..' driver=local_handler_injection roster='..table.concat(ctx.roster(),','))
        bearings('default')
        if ctx.camera.developer then
            rotate()
            bearings('rotated')
            edge('W',true)
            sample('held_before','W',true)
            rotate()
            sample('held_after','W',true)
            edge('W',false)
            wait(4)
            ctx.camera.command(player,hero,'HOME')
            wait(12)
            sample('home','W',false)
        end
    end
    local suite = coroutine.create(measure)
    local timer
    timer = y3.timer.loop(0.05,function()
        local ok, err = coroutine.resume(suite)
        if not ok then
            failures=failures+1
            ctx.record('DIRECTION_ERROR','detail='..tostring(err):gsub('%s','_'))
        end
        if not ok or coroutine.status(suite)=='dead' then
            timer:remove()
            ctx.record('DIRECTION_END',('cases=%d failures=%d'):format(cases,failures))
            y3.timer.wait(1.0,function() GameAPI.lobby_exit_game(player.handle) end)
        end
    end)
end
return Check
