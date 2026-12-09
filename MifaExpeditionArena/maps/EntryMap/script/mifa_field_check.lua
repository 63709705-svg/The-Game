-- Single-client renderer and navigation checks. Only -CheckField runs this module.
local Check = {}

local function screen(point)
    return y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(point.handle))
end

local function snapshot(ctx, hero, player, label, log_only)
    local pos = hero:get_point()
    local p = screen(pos)
    local w = screen(y3.point.create(pos:get_x()+350,pos:get_y()))
    local d = screen(y3.point.create(pos:get_x(),pos:get_y()+350))
    local attr, angle = y3.camera.get_attr_integer, y3.camera.get_attr_real
    local focus = y3.point.get_by_handle(GameAPI.get_local_player_camera_focus())
    ctx.record('FIELD_CAMERA', ('view=%s x=%.2f y=%.2f screen_x=%.1f screen_y=%.1f ' ..
        'wx=%.1f wy=%.1f dx=%.1f dy=%.1f focus_x=%.1f focus_y=%.1f distance=%d far=%d ' ..
        'yaw=%.4f pitch=%.4f fov=%.4f effective_cm=%.1f following=%d exists=%d alive=%d vision=%d unit=%d')
        :format(label,pos:get_x(),pos:get_y(),p:get_x(),p:get_y(),
            w:get_x()-p:get_x(),w:get_y()-p:get_y(),d:get_x()-p:get_x(),d:get_y()-p:get_y(),
            focus:get_x(),focus:get_y(),attr('focus_distance'),attr('far'),angle('yaw'),angle('pitch'),
            angle('fov'),ctx.camera.effective_distance(),GameAPI.camera_is_following_target() and 1 or 0,
            hero:is_exist() and 1 or 0,hero:is_alive() and 1 or 0,player:is_visible(pos) and 1 or 0,hero:get_id()))
    if label == 'full' or label == 'after_end' then
        local b = ctx.bounds
        for _, x in ipairs({b.min_x,b.max_x}) do
            for _, y in ipairs({b.min_y,b.max_y}) do
                local at=screen(y3.point.create(x,y))
                ctx.record('FIELD_CORNER',('x=%d y=%d u=%.4f v=%.4f')
                    :format(x,y,at:get_x()/y3.ui.get_window_width(),at:get_y()/y3.ui.get_window_height()))
            end
        end
    end
    if arg.lua_mifa_capture == 'yes' and not log_only then
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures','field_'..ctx.run..'_'..label,1920,1080)
    end
end

-- Observe the real client input callbacks. Camera changes are made exclusively
-- by the normal engine and mifa_camera bindings throughout this scenario.
local function window_check(ctx, player)
    local actions = {'I','E','F','WHEEL_UP','WHEEL_DOWN','END','HOME'}
    local mode = ctx.camera.developer and 'developer' or 'play'
    local budget = (tonumber(arg.lua_mifa_input_window) or 120) * 20
    local frame, index, due = 0, 1, nil
    local ready, done = false, false
    local clock

    local function sample(hero, origin)
        local pos = hero:get_point()
        local focus = y3.point.get_by_handle(GameAPI.get_local_player_camera_focus())
        local attr, angle = y3.camera.get_attr_integer, y3.camera.get_attr_real
        ctx.record('FIELD_WINDOW_SAMPLE',
            ('action=%s frame=%d origin=%s x=%.2f y=%.2f focus_x=%.2f focus_y=%.2f distance=%d yaw=%.4f pitch=%.4f fov=%.4f effective_cm=%.1f following=%d')
            :format(actions[index],frame,origin,pos:get_x(),pos:get_y(),focus:get_x(),focus:get_y(),
                attr('focus_distance'),angle('yaw'),angle('pitch'),angle('fov'),ctx.camera.effective_distance(),
                GameAPI.camera_is_following_target() and 1 or 0))
    end

    local function received(event, key)
        if not ready or done then return end
        ctx.record(event, ('key=%s action=%s frame=%d'):format(key,actions[index],frame))
        local hero = ctx.hero(1)
        if hero then sample(hero,'event') end
        if key == actions[index] and not due then
            -- Leave time for the native wheel zoom and the free camera's lens
            -- adjustment to settle before the next window input is requested.
            due = frame + (event == 'FIELD_WINDOW_MOUSE' and 30 or 13)
        end
    end
    for _, key in ipairs(actions) do
        if key == 'WHEEL_UP' or key == 'WHEEL_DOWN' then
            y3.game:event('本地-鼠标-滚轮',key,function() received('FIELD_WINDOW_MOUSE',key) end)
        else
            y3.game:event('本地-键盘-按下',key,function() received('FIELD_WINDOW_KEY',key) end)
        end
    end
    local function finish(reason)
        done = true
        clock:remove()
        ctx.record('FIELD_WINDOW_END',('camera=%s actions=%d failures=%d reason=%s')
            :format(mode,index-1,reason == 'complete' and 0 or 1,reason))
        y3.ctimer.wait(1,function() GameAPI.lobby_exit_game(player.handle) end)
    end
    clock = y3.timer.loop(0.05,function()
        frame = frame + 1
        if frame > budget + 20 then finish('timeout_'..actions[index]); return end
        local hero = ctx.hero(1)
        if not hero or frame < 20 then return end
        if not ready then
            ready = true
            snapshot(ctx,hero,player,'before_input')
            ctx.record('FIELD_INPUT_WINDOW',('camera=%s protocol=T02-C3 actions=%s hz=20'):format(mode,table.concat(actions,',')))
        end
        sample(hero,'timer')
        if due and frame >= due then
            snapshot(ctx,hero,player,'after_'..actions[index]:lower())
            index, due = index+1, nil
            if index > #actions then finish('complete') end
        end
    end)
end

function Check.start(ctx)
    local player = y3.player.get_by_id(1)
    if arg.lua_mifa_local_settings=='yes' then return require('mifa_local_settings_check').start(ctx,player) end
    if arg.lua_mifa_camera_window == 'yes' then
        window_check(ctx,player)
        return
    end
    local wait_steps = math.floor((tonumber(arg.lua_mifa_input_window) or 0)*20)
    for _, key in ipairs({'I','J','K','L','E','F','Q','R','RIGHT','PAGEDOWN','PAGEUP','HOME','END'}) do
        y3.game:event('本地-键盘-按下',key,function() ctx.record('FIELD_WINDOW_KEY','key='..key) end)
    end
    y3.game:event('本地-键盘-按下','F10',function() wait_steps=0 end)
    for _, key in ipairs({'WHEEL_UP','WHEEL_DOWN'}) do
        y3.game:event('本地-鼠标-滚轮',key,function() ctx.record('FIELD_WINDOW_MOUSE','key='..key) end)
    end
    y3.game:event('本地-鼠标-按下','MIDDLE',function() ctx.record('FIELD_WINDOW_MOUSE','key=MIDDLE_DOWN') end)
    y3.game:event('本地-鼠标-抬起','MIDDLE',function() ctx.record('FIELD_WINDOW_MOUSE','key=MIDDLE_UP') end)
    local camera, rock = ctx.camera, ctx.layout.obstacles[1]
    local edges = ctx.layout.wall_probes()
    local small = {}
    for _,item in ipairs(ctx.layout.obstacles) do
        if item.kind and not small[item.kind] then small[item.kind]=item end
    end
    local t, approach, closest, away, frame = 0, nil, math.huge, 0, nil
    local start, stop_x, outer_start, goal
    local total,failures=0,0
    local function test(name, ok, details)
        total=total+1
        if not ok then failures=failures+1 end
        ctx.record('FIELD_TEST', ('name=%s pass=%d %s'):format(name,ok and 1 or 0,details))
    end
    local function stop(clock)
        ctx.record('FIELD_END', ('camera=%s cases=%d failures=%d'):format(camera.developer and 'developer' or 'play',total,failures))
        clock:remove()
        GameAPI.lobby_exit_game(player.handle)
    end
    local function squared(point,x,y)
        return (point:get_x()-x)^2+(point:get_y()-y)^2
    end
    local clock
    clock = y3.timer.loop(0.05,function()
        local hero = ctx.hero(1)
        if not hero then return end
        if t==6 and wait_steps>0 then
            if wait_steps % 20 == 0 then snapshot(ctx,hero,player,'window',true) end
            wait_steps=wait_steps-1
            return
        end
        t = t + 1
        local pos = hero:get_point()
        if t == 6 then
            start = pos
            snapshot(ctx,hero,player,'spawn')
            ctx.record('FIELD_INPUT_WINDOW', 'camera='..(camera.developer and 'developer' or 'play'))
            if not camera.developer and arg.lua_mifa_field_short=='props' then
                t=1019
                ctx.record('FIELD_SUBSET','name=small_props')
            end
        end
        if camera.developer then
            if t==70 then snapshot(ctx,hero,player,'input')
            elseif t==85 then camera.command(player,hero,'HOME')
            elseif t==100 then snapshot(ctx,hero,player,'dev_home')
            elseif t==105 then camera.command(player,hero,'END')
            elseif t==145 then snapshot(ctx,hero,player,'full')
            elseif t==150 then camera.command(player,hero,'I')
            elseif t==164 then camera.command(player,hero,'E')
            elseif t==178 then camera.command(player,hero,'F')
            elseif t==192 then camera.command(player,hero,'PAGEUP')
            elseif t==208 then snapshot(ctx,hero,player,'dev_adjust')
            elseif t==230 then camera.command(player,hero,'HOME')
            elseif t==265 then snapshot(ctx,hero,player,'located')
            elseif t==280 and arg.lua_mifa_profile == 'yes' then
                camera.raw_sampling = true
            elseif t>=285 and arg.lua_mifa_profile == 'yes' then
                local distances = {3100,4500,6000,9000,13000,21900}
                local stage = (t-285)//28 + 1
                local elapsed = (t-285)%28
                if stage > #distances then stop(clock)
                elseif elapsed==0 then
                    local preset = y3.camera.create_camera(hero:get_point(),distances[stage],0,270,56,35)
                    preset:apply(player,0)
                elseif elapsed==22 then
                    snapshot(ctx,hero,player,'native_'..tostring(distances[stage]//100)..'m')
                end
            elseif t==295 then stop(clock) end
            return
        end
        if t==70 then
            frame= camera.recoveries
            y3.camera.cancel_camera_follow_unit(player)
            local changed=y3.camera.create_camera(y3.point.create(700,400),1500,0,100,40,45)
            changed:apply(player,0)
            ctx.record('FIELD_CAMERA_CHALLENGE','source=engine wanted_x=700 wanted_y=400 wanted_distance=1500 wanted_yaw=100 wanted_fov=45')
        elseif t == 80 then
            snapshot(ctx,hero,player,'locked')
            test('camera_recovers',camera.recoveries>frame,('repairs=%d'):format(camera.recoveries-frame))
        elseif t == 85 then
            hero:set_point(y3.point.create(935,0),false)
            outer_start = hero:get_point()
        elseif t == 90 then ctx.set_local_key('W',true,'injected')
        elseif t == 157 then
            ctx.set_local_key('W',false,'injected')
            test('old_boundary',pos:get_x()>1420 and pos:get_x()-outer_start:get_x()>480,
                ('from_x=%.1f to_x=%.1f y=%.1f'):format(outer_start:get_x(),pos:get_x(),pos:get_y()))
            snapshot(ctx,hero,player,'walk')
        elseif t == 168 then
            hero:stop()
            hero:set_point(y3.point.create(rock.x-rock.radius-300,rock.y),false)
        elseif t == 175 then
            approach = pos:get_x()
            ctx.set_local_key('W',true,'injected')
        elseif t>=176 and t<=251 then
            closest=math.min(closest,math.sqrt(squared(pos,rock.x,rock.y)))
            if t==225 then
                stop_x=pos:get_x()
                snapshot(ctx,hero,player,'rock')
            elseif t==251 then
                ctx.set_local_key('W',false,'injected')
                test('rock_stops',pos:get_x()-approach>110 and closest>=rock.radius-35 and
                    math.abs(pos:get_x()-stop_x)<30 and closest<=rock.radius+100,
                    ('id=%s radius=%d min_distance=%.1f advance=%.1f late_drift=%.1f stop_x=%.2f stop_y=%.2f')
                    :format(rock.id,rock.radius,closest,pos:get_x()-approach,math.abs(pos:get_x()-stop_x),pos:get_x(),pos:get_y()))
            end
        elseif t==260 then
            goal=y3.point.create(rock.x+rock.radius+220,rock.y)
            hero:move_to_pos(goal)
        elseif t>260 and t<=505 then
            local radius=math.sqrt(squared(pos,rock.x,rock.y))
            closest=math.min(closest,radius)
            away=math.max(away,math.abs(pos:get_y()-rock.y))
            if t==505 then
                local remaining=math.sqrt(squared(pos,goal:get_x(),goal:get_y()))
                test('route_around_rock',remaining<=90 and away>=rock.radius*0.8 and closest>=rock.radius-35,
                    ('id=%s remaining=%.1f lateral=%.1f min_distance=%.1f'):format(rock.id,remaining,away,closest))
                snapshot(ctx,hero,player,'bypass')
            end
        elseif t>=520 and t<880 then
            local edge=edges[(t-520)//90+1]
            local phase=(t-520)%90
            if phase==0 then
                hero:stop()
                local along=edge[6]-260
                hero:set_point(y3.point.create(edge[3]==0 and edge[5] or edge[3]*along,
                    edge[4]==0 and edge[5] or edge[4]*along),false)
                frame={min_gap=math.huge}
            elseif phase==4 then ctx.set_local_key(edge[2],true,'injected')
            elseif phase>=5 then
                local gap=edge[6]-pos:get_x()*edge[3]-pos:get_y()*edge[4]
                frame.min_gap=math.min(frame.min_gap,gap)
                if phase==60 then frame.stop_gap=gap
                elseif phase==79 then ctx.set_local_key(edge[2],false,'injected')
                elseif phase==89 then
                    test('wall_'..edge[1],frame.min_gap>=-20 and gap<=155 and math.abs(gap-frame.stop_gap)<12,
                        ('inner=%d lateral=%d min_gap=%.1f stop_gap=%.1f drift=%.1f'):format(edge[6],edge[5],frame.min_gap,gap,math.abs(gap-frame.stop_gap)))
                    snapshot(ctx,hero,player,edge[1])
                end
            end
        elseif t==887 then
            hero:stop()
            hero:set_point(y3.point.create(-590,-670),false)
        elseif t==915 then
            snapshot(ctx,hero,player,'props')
        elseif t==920 then
            hero:set_point(start,false)
        elseif t==930 then
            snapshot(ctx,hero,player,'return')
            ctx.set_local_key('W',true,'injected')
        elseif t==994 then
            snapshot(ctx,hero,player,'moving_cast')
            ctx.set_local_key('W',false,'injected')
        elseif t>=1020 and t<1380 then
            local item=t<1200 and small.stump or small.pillar
            local phase=(t-1020)%180
            if phase==0 then
                hero:stop()
                hero:set_point(y3.point.create(item.x-item.radius-240,item.y),false)
                frame={min_distance=math.huge,lateral=0}
            elseif phase==4 then
                frame.from=pos:get_x()
                ctx.set_local_key('W',true,'injected')
            elseif phase>=5 then
                local distance=math.sqrt(squared(pos,item.x,item.y))
                frame.min_distance=math.min(frame.min_distance,distance)
                if phase==48 then frame.rest=pos:get_x()
                elseif phase==62 then
                    ctx.set_local_key('W',false,'injected')
                    local advance,drift=pos:get_x()-frame.from,math.abs(pos:get_x()-frame.rest)
                    test(item.kind..'_stops',advance>=75 and drift<30 and frame.min_distance>=item.radius-35
                        and frame.min_distance<=item.radius+100,('id=%s advance=%.1f drift=%.1f min_distance=%.1f stop_x=%.2f stop_y=%.2f')
                        :format(item.id,advance,drift,frame.min_distance,pos:get_x(),pos:get_y()))
                elseif phase==68 then
                    goal=y3.point.create(item.x+item.radius+160,item.y)
                    hero:move_to_pos(goal)
                elseif phase>68 then
                    frame.lateral=math.max(frame.lateral,math.abs(pos:get_y()-item.y))
                    if phase==179 then
                        local remaining=math.sqrt(squared(pos,goal:get_x(),goal:get_y()))
                        test(item.kind..'_bypass',remaining<=90 and frame.lateral>=item.radius*.8
                            and frame.min_distance>=item.radius-35,('id=%s remaining=%.1f lateral=%.1f min_distance=%.1f')
                            :format(item.id,remaining,frame.lateral,frame.min_distance))
                    end
                end
            end
        elseif t==1380 then stop(clock) end
    end)
end

return Check
