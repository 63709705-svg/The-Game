-- Each client samples its own camera. The movement module sends only a quantized heading.
local Camera = {}
local Settings = require 'mifa_local_settings'
local PLAY_DISTANCE, PLAY_YAW, PLAY_PITCH = 3100, 270, 56
local NEAR_DISTANCE = 2500
local PLAY_FOV = 35
local WIDEST_FOV = 120
local standard_tangent = math.tan(math.rad(PLAY_FOV/2))

local function angles(player, yaw, pitch)
    GameAPI.camera_set_param_yaw(player.handle, Fix32(yaw), Fix32(0))
    GameAPI.camera_set_param_pitch(player.handle, Fix32(pitch), Fix32(0))
end

local function move_focus(player, point, after)
    -- A Y3 linear mover writes its camera snapshot at completion, even for
    -- duration zero. Apply the destination angles after that frame.
    y3.camera.linear_move_by_time(player, point, 0, 0)
    if after then y3.ctimer.wait(0.06, after) end
end

function Camera.new(layout, developer)
    local camera = {developer=developer, play_distance=PLAY_DISTANCE, recoveries=0}
    local b = layout.bounds
    local span = math.max(b.max_x-b.min_x, b.max_y-b.min_y)
    camera.overview_distance = math.ceil(span * 1.9)
    local maximum = 1000000
    local lenses, local_hero, original_bar, hidden_bar = {}, nil, nil, false
    local minimap_area,minimap_bound
    local revision, settling = 0, false

    -- The SDK only exposes whole metres for focus_distance. A 2500 cm lens
    -- can read 24 after the engine converts its floating-point eye position.
    function camera.focus_distance_bounds()
        local lower=y3.camera.get_attr_integer('focus_distance')*100
        return lower,lower+100
    end
    function camera.effective_distance()
        local distance = camera.focus_distance_bounds()
        local fov = y3.camera.get_attr_real('fov')
        return distance * math.tan(math.rad(fov/2)) / standard_tangent
    end

    -- In Y3 camera projection coordinates +Y is screen up. Invert the actual
    -- ground projection so native editor cameras and rotated lenses use the same controls.
    function camera.ground_direction(right, up)
        if right == 0 and up == 0 then return 0, 0 end
        local focus = y3.point.get_by_handle(GameAPI.get_local_player_camera_focus())
        local function project(x, y)
            local handle = GameAPI.api_world_pos_to_camera_pos_2d(y3.point.create(x,y).handle)
            if not handle then return nil end
            local p = y3.point.get_by_handle(handle)
            return p:get_x(), p:get_y()
        end
        if focus then
            local x, y = focus:get_x(), focus:get_y()
            local stride = math.max(128, math.min(1200, camera.effective_distance()*0.075))
            local cx, cy = project(x,y)
            local xx, xy = project(x+stride,y)
            local yx, yy = project(x,y+stride)
            if cx and xx and yx then
                xx, xy, yx, yy = xx-cx, xy-cy, yx-cx, yy-cy
                local det = xx*yy-yx*xy
                local rlen, ulen = math.sqrt(yy^2+xy^2), math.sqrt(yx^2+xx^2)
                if rlen>0.001 and ulen>0.001 and math.abs(det)>rlen*ulen*0.015 then
                    local sign = det>0 and 1 or -1
                    return sign*(right*yy/rlen-up*yx/ulen), sign*(-right*xy/rlen+up*xx/ulen)
                end
            end
        end
        -- A nearly horizontal lens can collapse the projected ground to one line.
        local turn = y3.camera.get_attr_real('yaw')-math.rad(PLAY_YAW)
        return up*math.cos(turn)+right*math.sin(turn), right*math.cos(turn)-up*math.sin(turn)
    end

    local function show_small_model(hide)
        if not local_hero or not local_hero:is_exist() or hidden_bar == hide then return end
        -- The stock health plate keeps its pixel width. At overview scale it
        -- covers the real mesh. These local presentation calls change no unit attributes.
        hidden_bar = hide
        local_hero:set_blood_bar_type(hide and 0 or original_bar)
        local_hero.handle:api_set_hp_bar_visible(not hide)
        local_hero.handle:api_set_bar_name_visible(not hide)
    end

    local function view(player, focus, yaw, pitch, requested)
        local physical = math.min(requested, PLAY_DISTANCE)
        local fov = math.deg(2*math.atan(requested * standard_tangent / physical))
        -- The renderer clamps a field of view above 120 degrees. Use the eye
        -- distance for the remainder so the requested map coverage stays exact.
        fov = math.min(WIDEST_FOV, math.floor(fov*2+0.5)/2)
        physical = requested * standard_tangent / math.tan(math.rad(fov/2))
        if physical >= maximum * 0.8 then
            maximum = physical * 2
            y3.camera.set_max_distance(player, maximum)
        end
        if not lenses[fov] then
            lenses[fov] = y3.camera.create_camera(y3.point.create(0,0),PLAY_DISTANCE,0,PLAY_YAW,PLAY_PITCH,fov)
        end
        revision = revision + 1
        local current = revision
        settling = true
        lenses[fov]:apply(player,0)
        move_focus(player,focus,function()
            if current ~= revision then return end
            angles(player,yaw,pitch)
            y3.camera.set_distance(player,physical,0)
            settling = false
        end)
        show_small_model(requested >= 4500)
    end

    local function lock_camera(player, hero, restore_lens)
        if restore_lens then
            if not lenses[PLAY_FOV] then
                lenses[PLAY_FOV] = y3.camera.create_camera(y3.point.create(0,0),PLAY_DISTANCE,0,PLAY_YAW,PLAY_PITCH,PLAY_FOV)
            end
            lenses[PLAY_FOV]:apply(player,0)
        end
        y3.camera.set_camera_follow_unit(player,hero,0,0,0)
        angles(player,PLAY_YAW,PLAY_PITCH)
        y3.camera.set_distance(player,camera.play_distance,0)
    end

    function camera.bind(slot)
        local player, hero = slot.player, slot.unit
        player:select_unit(hero)
        if developer then
            require('mifa_dev_locator').bind(player, hero)
            y3.camera.cancel_camera_follow_unit(player)
            y3.camera.cancel_area_limit(player)
            y3.camera.enable_camera_move(player)
            y3.camera.set_moving_with_mouse(player, false)
            y3.camera.set_mouse_move_camera_speed(player, 0)
            player:set_mouse_wheel(true)
            y3.camera.set_max_distance(player, maximum)
            y3.player.with_local(function(viewer)
                if viewer:get_id() ~= player:get_id() then return end
                Settings.restore_mix(viewer)
                local_hero, hidden_bar = hero, false
                original_bar = y3.object.unit[hero:get_key()].lua_data.blood_bar
                view(viewer,hero:get_point(),PLAY_YAW,PLAY_PITCH,PLAY_DISTANCE)
            end)
            return
        else
            if not minimap_area then
                local half=layout.minimap_half_extent
                minimap_area=y3.area.create_rectangle_area_from_two_points(y3.point.create(-half,-half),y3.point.create(half,half))
            end
            y3.camera.disable_camera_move(player)
            y3.camera.set_moving_with_mouse(player, false)
            player:set_mouse_wheel(false)
            y3.camera.set_keyboard_move_camera_speed(player, 0)
            y3.camera.set_mouse_move_camera_speed(player, 0)
            y3.camera.set_max_distance(player, PLAY_DISTANCE)
            y3.player.with_local(function(viewer)
                if viewer:get_id() ~= player:get_id() then return end
                Settings.restore_mix(viewer)
                if not minimap_bound then
                    minimap_bound=true
                    -- Apply to the mounted native minimap after the first HUD layout.
                    y3.ctimer.wait(.3,function() y3.ui.set_minimap_show_area(viewer,minimap_area) end)
                end
                local_hero=hero
                camera.play_distance=Settings.read(viewer).near and NEAR_DISTANCE or PLAY_DISTANCE
                revision=revision+1
                settling=false
                lock_camera(viewer,hero,true)
            end)
        end
    end

    function camera.reveal(point)
        y3.player.with_local(function(player)
            y3.camera.cancel_camera_follow_unit(player)
            view(player,point,PLAY_YAW,PLAY_PITCH,PLAY_DISTANCE)
        end)
    end

    function camera.command(player, hero, key)
        if not developer then return false end
        local yaw = math.deg(y3.camera.get_attr_real('yaw'))
        local pitch = math.deg(y3.camera.get_attr_real('pitch'))
        local distance = camera.effective_distance()
        if key == 'HOME' then
            view(player,hero:get_point(),PLAY_YAW,PLAY_PITCH,PLAY_DISTANCE)
        elseif key == 'END' then
            view(player,y3.point.create((b.min_x+b.max_x)/2,(b.min_y+b.max_y)/2),PLAY_YAW,88,camera.overview_distance)
        elseif key == 'Q' or key == 'E' then
            angles(player, (yaw + (key == 'E' and 15 or -15)) % 360, pitch)
        elseif key == 'R' or key == 'F' then
            angles(player, yaw, pitch + (key == 'R' and 8 or -8))
        elseif key == 'PAGEUP' or key == 'PAGEDOWN' then
            local requested = distance * (key == 'PAGEUP' and 0.8 or 1.25)
            local focus = y3.point.get_by_handle(GameAPI.get_local_player_camera_focus())
            view(player,focus,yaw,pitch,requested)
        else
            local right, up = 0, 0
            if key == 'I' then up = 1 elseif key == 'K' then up = -1
            elseif key == 'J' then right = -1 elseif key == 'L' then right = 1
            else return false end
            local dx, dy = camera.ground_direction(right,up)
            local stride = math.max(200, distance * 0.14)
            local focus = y3.point.get_by_handle(GameAPI.get_local_player_camera_focus())
            local x, y = focus:get_x(), focus:get_y()
            move_focus(player, y3.point.create(x+stride*dx,y+stride*dy))
        end
        return true
    end

    function camera.local_setting_key(player,key)
        local changed=false
        y3.player.with_local(function(viewer)
            if not player or viewer:get_id()~=player:get_id() then return end
            if key=='F6' and not developer and local_hero and local_hero:is_exist() then
                local near=Settings.toggle_near(viewer)
                camera.play_distance=near and NEAR_DISTANCE or PLAY_DISTANCE
                lock_camera(viewer,local_hero,false)
                viewer:display_info(near and '跟随镜头 · 近景' or '跟随镜头 · 标准')
            elseif key=='F7' then
                local percent=Settings.cycle_volume(viewer)
                viewer:display_info(('本地音量 · %d%%'):format(percent))
            else return end
            changed=true
        end)
        return changed
    end
    function camera.inspect_local()
        local prefs
        y3.player.with_local(function(viewer) prefs=Settings.read(viewer) end)
        return prefs
    end
    function camera.install_keys(get_hero)
        local function listen(key)
            y3.game:event('本地-键盘-按下',key,function(_,data) camera.local_setting_key(data.player,key) end)
        end
        listen('F7')
        if not developer then
            listen('F6')
            y3.ctimer.loop(0.05,function()
                if not local_hero or not local_hero:is_exist() then return end
                local bad_lens = math.abs(y3.camera.get_attr_real('fov')-PLAY_FOV)>0.1
                local lower,upper=camera.focus_distance_bounds()
                local bad_distance=upper<camera.play_distance-75 or lower>camera.play_distance+75
                local bad_pose = math.abs(math.deg(y3.camera.get_attr_real('yaw'))-PLAY_YAW)>0.5
                    or math.abs(math.deg(y3.camera.get_attr_real('pitch'))-PLAY_PITCH)>0.5
                    or bad_distance
                if bad_lens or bad_pose or not GameAPI.camera_is_following_target() then
                    camera.recoveries=camera.recoveries+1
                    lock_camera(local_hero:get_owner(),local_hero,bad_lens)
                end
            end)
            return
        end
        for _, key in ipairs({'I','J','K','L','Q','E','R','F','PAGEUP','PAGEDOWN','HOME','END'}) do
            y3.game:event('本地-键盘-按下', key, function(_, data)
                local hero = get_hero(data.player:get_id())
                if hero then camera.command(data.player, hero, key) end
            end)
        end
        local drag, owner
        y3.game:event('本地-鼠标-按下', 'MIDDLE', function(_, data)
            drag = y3.point.get_by_handle(GameAPI.get_local_player_pointing_pos())
            owner = data.player
        end)
        y3.game:event('本地-鼠标-抬起', 'MIDDLE', function() drag = nil end)
        y3.ctimer.loop(0.04,function()
            if local_hero and local_hero:is_exist() and not settling and not camera.raw_sampling then
                local fov = y3.camera.get_attr_real('fov')
                local physical = y3.camera.get_attr_integer('focus_distance')*100
                -- Native wheel zoom changes eye distance. Preserve its apparent
                -- scale with a wide lens before the renderer drops the hero mesh.
                if (physical > 3400 and fov < WIDEST_FOV-0.1) or (physical < 2850 and fov > 35.1) then
                    local focus = y3.point.get_by_handle(GameAPI.get_local_player_camera_focus())
                    local yaw = math.deg(y3.camera.get_attr_real('yaw'))
                    local pitch = math.deg(y3.camera.get_attr_real('pitch'))
                    view(local_hero:get_owner(),focus,yaw,pitch,camera.effective_distance())
                end
            end
            if not drag then return end
            if not owner:is_key_pressed('MIDDLE') then drag=nil return end
            local now = y3.point.get_by_handle(GameAPI.get_local_player_pointing_pos())
            local dx, dy = drag:get_x()-now:get_x(), drag:get_y()-now:get_y()
            if math.abs(dx)+math.abs(dy)<1 then return end
            local focus = y3.point.get_by_handle(GameAPI.get_local_player_camera_focus())
            move_focus(owner, y3.point.create(focus:get_x()+dx, focus:get_y()+dy))
        end)
    end
    return camera
end

return Camera
