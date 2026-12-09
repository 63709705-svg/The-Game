-- Adapt only the local presentation SDK. Each replay VM observes one seat.
local Camera=require 'mifa_camera'
local Feedback=require 'mifa_feedback'
local Layout=require 'mifa_map_layout'
local function noop() end

return function(world,viewer,swap)
    local owner,other=y3.player.get_by_id(viewer),y3.player.get_by_id(3-viewer)
    y3.player.with_local(function(p) assert(p==owner) end)
    local foreign={near=true,volume=50,music=31,effects=19,base_music=62,base_effects=38}
    local stores={[owner]={},[other]={['mifa.local.presentation']=foreign}}
    for _,p in ipairs({owner,other}) do
        p.storage_get=function(self,key) return stores[self][key] end
        p.storage_set=function(self,key,value) assert(self==owner);stores[self][key]=value end
        p.select_unit,p.set_mouse_wheel,p.display_info=noop,noop,noop
    end
    local u=assert(world.hero(viewer))
    u.get_owner=function() return owner end
    local sdk={distance=3100,fov=35,yaw=270,pitch=56,music=68,effects=52,mix_writes=0,voices={}}
    Fix32=Fix32 or function(n) return n end
    local function local_handle(handle) assert(handle==owner.handle,'presentation wrote another seat') end
    GameAPI.camera_set_param_yaw=function(handle,yaw) local_handle(handle);sdk.yaw=yaw end
    GameAPI.camera_set_param_pitch=function(handle,pitch) local_handle(handle);sdk.pitch=pitch end
    GameAPI.camera_is_following_target=function() return sdk.following==u end
    y3.camera={
        disable_camera_move=noop,set_moving_with_mouse=noop,set_keyboard_move_camera_speed=noop,
        set_mouse_move_camera_speed=noop,set_max_distance=noop,
        get_attr_integer=function(key)
            assert(key=='focus_distance')
            return math.floor((sdk.distance-(sdk.distance==2500 and .001 or 0))/100)
        end,
        get_attr_real=function(key) return key=='fov' and sdk.fov or math.rad(assert(sdk[key])) end,
        set_distance=function(p,d) local_handle(p.handle);sdk.distance=d end,
        set_camera_follow_unit=function(p,target) local_handle(p.handle);sdk.following=target end,
        create_camera=function(_,_,_,_,_,fov) return {apply=function(_,p) local_handle(p.handle);sdk.fov=fov end} end,
    }
    y3.area={create_rectangle_area_from_two_points=function() return {} end}
    y3.ctimer.wait=function(_,cb) cb() end
    y3.ui.set_minimap_show_area=noop
    GameAPI.get_bgm_volume=function() return 68 end
    GameAPI.get_battle_volume=function() return 52 end
    GameAPI.set_background_music_volume=function(handle,n) local_handle(handle);sdk.music=n;sdk.mix_writes=sdk.mix_writes+1 end
    GameAPI.set_battle_music_volume=function(handle,n) local_handle(handle);sdk.effects=n;sdk.mix_writes=sdk.mix_writes+1 end
    -- Existing native voices consult the mixer as well as any new playback calls.
    GameAPI.play_sound_for_player=function(handle,key,loop,_,_,volume)
        local_handle(handle)
        local sound={key=key,volume=volume,loop=loop,playing=true}
        sdk.voices[#sdk.voices+1]=sound
        return sound
    end
    GameAPI.play_3d_sound_for_player=function(handle,key,_,_,_,_,_,loop,volume)
        return GameAPI.play_sound_for_player(handle,key,loop,0,0,volume)
    end
    GameAPI.stop_sound=function(handle,sound) local_handle(handle);sound.playing=false end
    y3.sound={get_by_handle=function(sound) return {handle=sound} end}
    local create_effect=y3.particle.create
    y3.particle.create=function(options)
        local fx=create_effect(options)
        fx.visible=true
        function fx:set_visible(on) self.visible=on end
        return fx
    end
    IsValid=IsValid or function(fx) return fx.alive~=false end
    local keys,recover={}
    local function bind()
        local camera=Camera.new(Layout,false)
        camera.bind({player=other,unit=world.hero(3-viewer)})
        camera.bind({player=owner,unit=u})
        local event,loop=y3.game.event,y3.ctimer.loop
        y3.game.event=function(_,name,key,cb) assert(name=='本地-键盘-按下');keys[key]=cb end
        y3.ctimer.loop=function(_,cb) recover=cb end
        camera.install_keys(world.hero)
        y3.game.event,y3.ctimer.loop=event,loop
        return camera
    end
    local camera=bind()
    assert(sdk.mix_writes==0 and sdk.distance==3100 and sdk.following==u)
    local feedback=Feedback.new(world)
    local settings={feedback=feedback}
    local quiet=(viewer+swap)%2==0
    local function press(key,player) keys[key](nil,{player=player or owner}) end
    local function adjust(near,percent)
        if camera.inspect_local().near~=near then press('F6') end
        for _=1,2 do if camera.inspect_local().volume~=percent then press('F7') end end
        feedback.set_density(near and 'low' or 'full')
    end
    function settings.check(stage)
        local near=stage=='kill' and not quiet or stage~='kill' and quiet
        local percent=near and ((stage=='choice' or stage=='result') and 0 or 50) or 100
        if stage=='result' then
            -- New local input/camera controller binds the same participant after the result.
            sdk.distance,sdk.following=1111,nil
            sdk.music,sdk.effects=68,52
            local writes=sdk.mix_writes
            camera=bind()
            assert(sdk.mix_writes==writes+2,'rebinding did not restore both mixer channels')
        else
            adjust(near,percent)
        end
        local writes=sdk.mix_writes
        press('F6',other);press('F7',other)
        assert(sdk.mix_writes==writes and stores[other]['mifa.local.presentation']==foreign)
        assert(foreign.near and foreign.volume==50 and foreign.music==31 and foreign.effects==19
            and foreign.base_music==62 and foreign.base_effects==38)
        -- An unwanted wheel/native lens movement must return to this player's selected distance.
        local before=camera.recoveries
        sdk.distance=4200
        recover()
        local d=near and 2500 or 3100
        assert(camera.recoveries==before+1,'wrong lens did not recover')
        for _=1,6 do recover() end
        assert(camera.recoveries==before+1,'quantized focus caused repeated recovery')
        local expected_music,expected_effects=68*percent/100,52*percent/100
        local prefs=camera.inspect_local()
        assert(prefs.near==near and prefs.volume==percent)
        local lower,upper=camera.focus_distance_bounds()
        assert(sdk.distance==d and lower<=d and d<=upper and sdk.following==u)
        assert(sdk.music==expected_music and sdk.effects==expected_effects)
        assert(feedback.inspect().density==(near and 'low' or 'full'))
        local accent=y3.particle.create{type=1}
        local essential=y3.particle.create{type=1}
        feedback.visual(accent,'accent',3-viewer)
        feedback.visual(essential,'essential',3-viewer)
        assert(accent.visible==not near and essential.visible)
        accent:remove();essential:remove()
        local sound,path=feedback.cue('choice_confirm',nil,viewer,'settings.'..stage)
        assert(path=='2d' and sound.handle.playing and sound.handle.volume==54)
        print(('SYNC08_LOCAL stage=%s viewer=%d profile=%s follow=%d distance=%d density=%s accent_visible=%d essential_visible=1 volume_pct=%d mixer_music=%d mixer_effects=%d sound_authored=%d sound_effective=%.2f remote_writes=0 integer_lower_cm=%d recovery_drift=1 recovery_stable=0')
            :format(stage,viewer,quiet and 'B' or 'A',viewer,d,feedback.inspect().density,accent.visible and 1 or 0,
                percent,sdk.music,sdk.effects,sound.handle.volume,sound.handle.volume*sdk.effects/100,lower))
    end
    return settings
end
