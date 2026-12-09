-- Two real seats witness the production camera while native movement separates
-- the heroes. Local camera values are used only for evidence and owner checks.
local Check={}
local function gap(edge,x,y) return edge[6]-x*edge[3]-y*edge[4] end
local function lane(edge,inset,offset)
    local along=edge[5]+offset
    return y3.point.create(edge[3]==0 and along or edge[3]*(edge[6]-inset),
        edge[4]==0 and along or edge[4]*(edge[6]-inset))
end
local function project(p)
    local h=GameAPI.api_world_pos_to_camera_pos_2d(p.handle)
    if h then
        local v=y3.point.get_by_handle(h)
        return v:get_x(),v:get_y(),true
    end
    return -999999,-999999,false
end

function Check.start(ctx)
    require('mifa_native_scenario').start(ctx,'CAMPAIR',360,function(wait,await,check,owners)
        owners('camp_ready',function()
            return #ctx.roster()==2 and ctx.round_view.inspect().visible and ctx.training.phase()=='prepare'
        end)
        local heroes={ctx.hero(1),ctx.hero(2)}
        local edges=ctx.layout.wall_probes()
        local stage,at,step,active='camp',0,0,nil
        local failures={geometry=0,follow=0,projection=0}
        local worst_focus,worst_screen=0,0
        local function next_stage(name,pair)
            stage,at,active=name,0,pair
            ctx.record('CAMPAIR_STAGE','stage='..name)
        end
        local function capture()
            y3.player.with_local(function(p)
                local name=('campair_%s_p%d_%s'):format(ctx.run,p:get_id(),stage)
                ctx.record('CAMPAIR_CAPTURE',('stage=%s seat=%d step=%d counter_ns=%s name=%s.png native=%d')
                    :format(stage,p:get_id(),step,tostring(python.debug_ns_timestamp()),name,arg.lua_mifa_capture=='yes' and 1 or 0))
                if arg.lua_mifa_capture=='yes' then
                    GameAPI.screenshot_func_for_lua('MifaArenaCaptures',name,1280,720)
                end
            end)
        end
        local function sample()
            step,at=step+1,at+1
            y3.player.with_local(function(p)
                local id=p:get_id()
                local hero,peer=heroes[id],heroes[3-id]
                local pos,other=hero:get_point(),peer:get_point()
                local h=GameAPI.get_local_player_camera_focus()
                local focus=h and y3.point.get_by_handle(h)
                local fx,fy=focus and focus:get_x() or 999999,focus and focus:get_y() or 999999
                local x,y,px,py=pos:get_x(),pos:get_y(),other:get_x(),other:get_y()
                local sx,sy,shown=project(pos)
                local psx,psy,peer_projection=project(other)
                local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
                local own_inside=ctx.layout.contains(x,y,0)
                local focus_inside=focus and ctx.layout.contains(fx,fy,0)
                local following=GameAPI.camera_is_following_target()
                local focus_error=math.sqrt((x-fx)^2+(y-fy)^2)
                local screen_error=math.max(math.abs(sx/math.max(1,width)-.5),math.abs(sy/math.max(1,height)-.5))
                local edge=active and active[id]
                if not own_inside or not focus_inside then failures.geometry=failures.geometry+1 end
                if not following then failures.follow=failures.follow+1 end
                if not shown or width<=0 or height<=0 or screen_error>.10 then failures.projection=failures.projection+1 end
                worst_focus,worst_screen=math.max(worst_focus,focus_error),math.max(worst_screen,screen_error)
                local pose=('x=%.2f y=%.2f peer_x=%.2f peer_y=%.2f fx=%.2f fy=%.2f sx=%.2f sy=%.2f peer_sx=%.2f peer_sy=%.2f')
                    :format(x,y,px,py,fx,fy,sx,sy,psx,psy)
                ctx.record('CAMPAIR_SAMPLE',('stage=%s seat=%d step=%d stage_step=%d counter_ns=%s own=%d other=%d %s width=%d height=%d following=%d own_inside=%d focus_inside=%d peer_projection=%d face=%s wall_gap=%.2f focus_gap=%.2f')
                    :format(stage,id,step,at,tostring(python.debug_ns_timestamp()),hero:get_id(),peer:get_id(),pose,width,height,
                        following and 1 or 0,own_inside and 1 or 0,focus_inside and 1 or 0,peer_projection and 1 or 0,
                        edge and edge[1] or 'none',edge and gap(edge,x,y) or -1,edge and gap(edge,fx,fy) or -1))
            end)
        end
        local function advance(n)
            for _=1,n do wait(1);sample() end
        end
        local function move_to(dest,limit)
            for id=1,2 do
                local x,y=dest[id]:get_x(),dest[id]:get_y()
                assert(ctx.layout.contains(x,y,30),'waypoint_hits_wall_'..stage)
                for _,rock in ipairs(ctx.layout.obstacles) do
                    assert((x-rock.x)^2+(y-rock.y)^2>(rock.radius+ctx.layout.obstacle_nav_padding+45)^2,
                        'waypoint_hits_'..rock.id..'_'..stage)
                end
                ctx.record('CAMPAIR_GOAL',('stage=%s seat=%d x=%.2f y=%.2f'):format(stage,id,x,y))
                heroes[id]:move_to_pos(dest[id])
            end
            for _=1,limit do
                advance(1)
                if (stage=='split_ns' and at==100) or (stage=='retreat_ew' and at==35) then capture() end
                if heroes[1]:get_point():get_distance_with(dest[1])<50 and heroes[2]:get_point():get_distance_with(dest[2])<50 then
                    for id=1,2 do heroes[id]:stop() end
                    return
                end
            end
            error(('native_walk_timeout_%s_remaining_%.1f_%.1f'):format(stage,
                heroes[1]:get_point():get_distance_with(dest[1]),heroes[2]:get_point():get_distance_with(dest[2])))
        end
        local function push(pair,on)
            y3.player.with_local(function(p) ctx.set_local_key(pair[p:get_id()][2],on,'injected') end)
        end
        local function trip(pair,name)
            next_stage('split_'..name,pair)
            move_to({lane(pair[1],270,0),lane(pair[2],270,0)},1500)
            advance(18)
            next_stage('push_'..name,pair)
            push(pair,true)
            advance(68)
            local held={}
            for id=1,2 do held[id]=heroes[id]:get_point() end
            capture()
            advance(32)
            for id=1,2 do
                local pos=heroes[id]:get_point()
                local inside=gap(pair[id],pos:get_x(),pos:get_y())
                local drift=held[id]:get_distance_with(pos)
                check('wall_'..pair[id][1],inside>=0 and inside<=160 and drift<18,
                    ('seat=%d gap=%.2f held_drift=%.2f'):format(id,inside,drift))
            end
            push(pair,false);advance(7)
            next_stage('slide_'..name,pair)
            move_to({lane(pair[1],130,-360),lane(pair[2],130,-360)},180)
            advance(20);capture();advance(20)
            next_stage('retreat_'..name,pair)
            move_to({lane(pair[1],1620,-360),lane(pair[2],1620,-360)},320)
            advance(24)
        end
        ctx.record('CAMPAIR_BEGIN','owners=2 step_ticks=1 hz=20 screen_fraction=.10 focus_cm=220 wall_stop_min=0 wall_stop_max=160 held_drift_max=18')
        for _,edge in ipairs(edges) do
            ctx.record('CAMPAIR_WALL',('face=%s outward_x=%d outward_y=%d lateral=%d wall_inner=%.2f')
                :format(edge[1],edge[3],edge[4],edge[5],edge[6]))
        end
        ctx.enemies.set_spawning(false)
        advance(20);capture();advance(20)
        owners('start',function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function() return ctx.training.phase()=='battle' end,150,'cannot_enter_battle')
        ctx.enemies.set_spawning(false)
        trip({edges[1],edges[2]},'ns')
        trip({edges[3],edges[4]},'ew')
        next_stage('return')
        move_to({ctx.point(-430,-160),ctx.point(-430,160)},1500)
        advance(30)
        capture();advance(20)
        owners('local_camera_checks',function(id)
            ctx.record('CAMPAIR_LOCAL',('seat=%d samples=%d geometry_errors=%d follow_errors=%d projection_errors=%d max_focus_error=%.2f max_screen_fraction=%.4f')
                :format(id,step,failures.geometry,failures.follow,failures.projection,worst_focus,worst_screen))
            return failures.geometry==0 and failures.follow==0 and failures.projection==0 and worst_focus<=220
        end)
        -- Additional camera compositions at the outermost terraces, after the walking test.
        if arg.lua_mifa_perimeter_views=='yes' then
            local views={
                {{'north_east',6040,4210},{'north_west',5930,-4540}},
                {{'south_east',-6050,3900},{'south_west',-6020,-4520}},
                {{'east_north',4180,5960},{'west_north',3280,-6050}},
                {{'east_south',-3800,6000},{'west_south',-4650,-5910}},
            }
            for i,pair in ipairs(views) do
                for id,v in ipairs(pair) do
                    assert(ctx.layout.contains(v[2],v[3],50),'invalid exterior view station')
                    heroes[id]:set_point(ctx.point(v[2],v[3]),false)
                end
                wait(24)
                owners('outer_views_'..i,function(id)
                    local v,hero=pair[id],heroes[id]
                    local pos=hero:get_point()
                    local focus=y3.point.get_by_handle(GameAPI.get_local_player_camera_focus())
                    if not GameAPI.camera_is_following_target() or focus:get_distance_with(pos)>40
                        or pos:get_distance_with(ctx.point(v[2],v[3]))>80 then return false end
                    local filename=('campair_%s_p%d_%s'):format(ctx.run,id,v[1])
                    ctx.record('PERIMETER_VIEW',('view=%s seat=%d x=%.2f y=%.2f fx=%.2f fy=%.2f name=%s.png')
                        :format(v[1],id,pos:get_x(),pos:get_y(),focus:get_x(),focus:get_y(),filename))
                    GameAPI.screenshot_func_for_lua('MifaArenaCaptures',filename,1280,720)
                    return true
                end)
            end
            wait(24)
        end
    end)
end
return Check
