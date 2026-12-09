-- Solo Y3 SDK check. Account progress and device audio switches are untouched.
local Check={}
function Check.start(ctx,player)
    local camera=ctx.camera
    local initial_music,initial_effects
    local reference_span
    local function projected_span()
        local focus=y3.point.get_by_handle(GameAPI.get_local_player_camera_focus())
        local function x_screen(dx,dy)
            local point=y3.point.create(focus:get_x()+dx,focus:get_y()+dy)
            return y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(point.handle)):get_x()
        end
        return math.max(math.abs(x_screen(350,0)-x_screen(-350,0)),math.abs(x_screen(0,350)-x_screen(0,-350)))
    end
    local function wait()
        for _=1,6 do coroutine.yield() end
    end
    local function sample(label,near,percent)
        wait()
        local prefs=camera.inspect_local()
        local distance=y3.camera.get_attr_integer('focus_distance')*100
        local following=GameAPI.camera_is_following_target()
        local span=projected_span()
        assert(span>0)
        reference_span=reference_span or span
        local estimated=3100*reference_span/span
        local prior=camera.recoveries
        wait()
        local corrections=camera.recoveries-prior
        ctx.record('LOCAL_SETTINGS_STAGE',('stage=%s viewer=%d near=%s distance_bucket_cm=%d projection_span=%.3f estimated_cm=%.1f steady_corrections=%d following=%s percent=%d music_sent=%s effects_sent=%s'):format(
            label,player:get_id(),tostring(prefs.near),distance,span,estimated,corrections,tostring(following),prefs.volume,tostring(prefs.music),tostring(prefs.effects)))
        assert(prefs.near==near and prefs.volume==percent and following,label)
        local target=near and 2500 or 3100
        assert(distance>=target-100 and distance<=target and math.abs(estimated-target)<=75,label..' focus')
        assert(corrections==0,label..' repeated camera correction')
        if label~='initial' then
            assert(prefs.music==math.floor(initial_music*percent/100+.5) and prefs.effects==math.floor(initial_effects*percent/100+.5),label..' mix')
        end
    end
    local sequence=coroutine.create(function()
        if arg.lua_mifa_text_audit=='yes' then
            require('mifa_player_text_check').read_resources(ctx.record,player)
        end
        initial_music=GameAPI.get_bgm_volume()
        initial_effects=GameAPI.get_battle_volume()
        assert(type(initial_music)=='number' and type(initial_effects)=='number')
        sample('initial',false,100)
        assert(camera.local_setting_key(player,'F6') and camera.local_setting_key(player,'F7'))
        sample('near_half',true,50)
        local before=camera.recoveries
        y3.camera.set_distance(player,1900,0)
        wait()
        local recovered=camera.recoveries-before
        ctx.record('LOCAL_SETTINGS_DRIFT',('injected_cm=1900 recoveries=%d'):format(recovered))
        assert(recovered==1,'real displacement must recover once')
        camera.bind{player=player,unit=assert(ctx.hero(1))}
        sample('rebind',true,50)
        assert(camera.local_setting_key(player,'F7'))
        sample('muted',true,0)
        assert(camera.local_setting_key(player,'F7') and camera.local_setting_key(player,'F6'))
        sample('restored',false,100)
    end)
    local clock
    clock=y3.timer.loop(.05,function()
        if not ctx.hero(1) then return end
        local ok,err=coroutine.resume(sequence)
        if ok and coroutine.status(sequence)~='dead' then return end
        clock:remove()
        if not ok then
            if initial_music then GameAPI.set_background_music_volume(player.handle,initial_music) end
            if initial_effects then GameAPI.set_battle_music_volume(player.handle,initial_effects) end
            ctx.record('LOCAL_SETTINGS_ERROR',tostring(err):gsub('%s+','_'))
        end
        ctx.record('LOCAL_SETTINGS_END',('failures=%d initial_music=%s initial_effects=%s'):format(ok and 0 or 1,tostring(initial_music),tostring(initial_effects)))
        y3.timer.wait(.5,function() GameAPI.lobby_exit_game(player.handle) end)
    end)
end
return Check
