-- Optional single-client smoke test. Each wall is approached through the real movement handler.
local Check = {}

function Check.start(ctx)
    local b = assert(ctx.bounds)
    local cx, cy = (b.min_x + b.max_x) / 2, (b.min_y + b.max_y) / 2
    local sides = {}
    for _,probe in ipairs(ctx.layout.wall_probes()) do
        sides[#sides+1]={name=probe[1],key=probe[2],x=probe[3],y=probe[4],lateral=probe[5],edge=probe[6]}
    end
    local player = y3.player.get_by_id(1)
    local t, start, wall, samples = 0, nil, nil, nil
    local play_yaw, play_pitch
    local total, passed = 0, 0
    local capture = arg.lua_mifa_capture == 'yes'
    local function picture(label)
        if capture then
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures', 'arena_' .. ctx.run .. '_' .. label, 1600, 900)
            ctx.record('CAPTURE', ('view=%s focus_x=%s focus_y=%s distance=%s yaw=%.2f pitch=%.2f')
                :format(label, y3.camera.get_attr_integer('focus_x'), y3.camera.get_attr_integer('focus_y'),
                    y3.camera.get_attr_integer('focus_distance'), y3.camera.get_attr_real('yaw'), y3.camera.get_attr_real('pitch')))
        end
    end
    local function distance_to_wall(pos)
        return wall.edge - (pos:get_x()*wall.x + pos:get_y()*wall.y)
    end
    local function record_screen_axes()
        local function screen(x, y)
            local point = y3.point.create(x, y)
            local result = GameAPI.api_world_pos_to_camera_pos_2d(point.handle)
            return y3.point.get_by_handle(result)
        end
        local center, north, east = screen(cx, cy), screen(cx + 350, cy), screen(cx, cy + 350)
        ctx.record('SCREEN_AXES', ('center_x=%.4f center_y=%.4f w_x=%.4f w_y=%.4f d_x=%.4f d_y=%.4f')
            :format(center:get_x(), center:get_y(), north:get_x(), north:get_y(), east:get_x(), east:get_y()))
    end
    local clock
    clock = y3.timer.loop(0.05, function()
        if ctx.mode() ~= 'manual' or not ctx.hero(1) then return end
        local hero = ctx.hero(1)
        t = t + 1
        if t == 1 then
            start = hero:get_point()
            play_yaw, play_pitch = y3.camera.get_attr_real('yaw'), y3.camera.get_attr_real('pitch')
            ctx.record('WALL_TEST_START', ('min_x=%g max_x=%g min_y=%g max_y=%g')
                :format(b.min_x, b.max_x, b.min_y, b.max_y))
            ctx.set_local_key('W', true, 'injected')
        elseif t == 6 then
            record_screen_axes()
        elseif t == 40 then
            picture('combat')
        elseif t == 70 then
            ctx.set_local_key('W', false, 'injected')
        end
        if t < 80 then return end

        local index = (t-80)//120 + 1
        local phase = (t-80)%120
        if index <= #sides then
            if phase == 0 then
                wall = sides[index]
                local along = wall.edge - 300
                local x = wall.x == 0 and wall.lateral or along * wall.x
                local y = wall.y == 0 and wall.lateral or along * wall.y
                hero:stop()
                hero:set_point(y3.point.create(x, y), false)
                samples = {closest=math.huge, late_min=math.huge, late_max=-math.huge, point_min=math.huge}
            elseif phase >= 4 then
                local gap = distance_to_wall(hero:get_point())
                if capture and index == 1 and phase == 48 then
                    y3.camera.look_at_point(player, hero:get_point(), 0)
                    y3.camera.set_distance(player, 1650, 0)
                elseif capture and index == 1 and phase == 66 then
                    picture('wall_height')
                end
                if phase == 4 then
                    samples.start = gap
                    ctx.set_local_key(wall.key, true, 'injected')
                end
                samples.closest = math.min(samples.closest, gap)
                if phase >= 56 and phase <= 72 then
                    samples.late_min = math.min(samples.late_min, gap)
                    samples.late_max = math.max(samples.late_max, gap)
                end
                if phase == 72 then
                    ctx.set_local_key(wall.key, false, 'injected')
                elseif phase == 78 then
                    -- Also try the same native destination order used by a ground click.
                    local pos = hero:get_point()
                    hero:move_to_pos(y3.point.create(pos:get_x()+wall.x*650, pos:get_y()+wall.y*650))
                elseif phase > 78 then
                    samples.point_min = math.min(samples.point_min, gap)
                end
                if phase == 119 then
                    local travel = samples.start - samples.late_min
                    local drift = samples.late_max - samples.late_min
                    local ok = travel >= 100 and samples.late_min <= 160 and drift <= 5
                        and samples.closest >= -20 and samples.point_min >= -20
                    total = total + 1
                    if ok then passed = passed + 1 end
                    ctx.record('WALL_CHECK', ('side=%s key=%s travel=%.2f min_gap=%.2f stop_gap=%.2f drift=%.2f native_gap=%.2f pass=%d')
                        :format(wall.name, wall.key, travel, samples.closest, samples.late_min,
                            drift, samples.point_min, ok and 1 or 0))
                end
            end
            return
        end
        if phase == 0 then
            hero:stop()
            hero:set_point(start, false)
            ctx.record('WALL_TEST_END', ('sides=%d passed=%d'):format(total, passed))
            if capture then
                y3.camera.look_at_point(player, y3.point.create(cx, cy), 0)
                -- Y3 reads camera attributes in radians but accepts rotation commands in degrees.
                GameAPI.camera_set_param_yaw(player.handle, Fix32(math.deg(play_yaw)), Fix32(0))
                GameAPI.camera_set_param_pitch(player.handle, Fix32(math.deg(play_pitch)), Fix32(0))
                y3.camera.set_max_distance(player, 7000)
                y3.camera.set_distance(player, 4000, 0)
            end
        elseif phase == 36 then
            picture('overview')
        elseif phase == 80 then
            clock:remove()
            GameAPI.lobby_exit_game(player.handle)
        end
    end)
end

return Check
