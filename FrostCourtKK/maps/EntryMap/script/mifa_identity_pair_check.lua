-- Each owner drives its own bound D/A path. Native widget reads and captures are local evidence only.
local Check={}

local function project(point)
    local screen=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(point.handle))
    return screen:get_x(),screen:get_y()
end

function Check.start(ctx)
    require('mifa_native_scenario').start(ctx,'IDPAIR',100,function(wait,await,check,owners)
        local stage,step,errors='before',0,0
        local function capture(name)
            y3.player.with_local(function(p)
                local stem=('idpair_%s_p%d_%s'):format(ctx.run,p:get_id(),name)
                ctx.record('IDPAIR_CAPTURE',('stage=%s step=%d seat=%d counter_ns=%s name=%s.png native=%d width=1920 height=1080')
                    :format(name,step,p:get_id(),tostring(python.debug_ns_timestamp()),stem,arg.lua_mifa_capture=='yes' and 1 or 0))
                if arg.lua_mifa_capture=='yes' then GameAPI.screenshot_func_for_lua('MifaArenaCaptures',stem,1920,1080) end
            end)
        end
        owners('camp',function()
            local v=ctx.round_view.inspect().meta
            return #ctx.roster()==2 and ctx.training.phase()=='prepare' and v and v.visible and v.tab=='prepare' and v.status=='ready'
        end)
        wait(10)
        y3.player.with_local(function(owner)
            local node=y3.ui.get_ui(owner,'GameHUD.mini_map.mini_map_o.mini_map_1')
            local function at(x,y)
                local values=y3.helper.tuple_to_table(GameAPI.get_minimap_node_pos_from_world_pos(owner.handle,node.handle,x,y))
                return ('%.2f,%.2f'):format(y3.helper.tonumber(values[1]),y3.helper.tonumber(values[2]))
            end
            ctx.record('IDPAIR_MINIMAP',('seat=%d width=%.2f height=%.2f center=%s north=%s south=%s east=%s west=%s')
                :format(owner:get_id(),node:get_width(),node:get_height(),at(0,0),at(6000,0),at(-6000,0),at(0,6000),at(0,-6000)))
        end)
        capture('camp');wait(10)
        ctx.enemies.set_spawning(false)
        owners('start',function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function() return ctx.training.phase()=='battle' end,140,'start_failed')
        ctx.enemies.set_spawning(false)
        local heroes={ctx.hero(1),ctx.hero(2)}
        local goals={ctx.point(-465,-365),ctx.point(-395,365)}
        check('matching_models',heroes[1]:get_model()>0 and heroes[1]:get_model()==heroes[2]:get_model()
            and heroes[1]:get_id()~=heroes[2]:get_id())
        for i=1,2 do heroes[i]:move_to_pos(goals[i]) end
        await(function()
            return heroes[1]:get_point():get_distance_with(goals[1])<19 and heroes[2]:get_point():get_distance_with(goals[2])<19
        end,180,'opening_walk_failed')
        for i=1,2 do heroes[i]:stop() end
        wait(10)
        local function sample()
            step=step+1
            y3.player.with_local(function(owner)
                local viewer=owner:get_id()
                local focus=y3.point.get_by_handle(GameAPI.get_local_player_camera_focus())
                local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
                local scale=height/GameAPI.get_ui_resolution_y()
                ctx.record('IDPAIR_VIEW',('stage=%s step=%d seat=%d counter_ns=%s width=%d height=%d scale=%.5f following=%d fx=%.2f fy=%.2f')
                    :format(stage,step,viewer,tostring(python.debug_ns_timestamp()),width,height,scale,
                        GameAPI.camera_is_following_target() and 1 or 0,focus:get_x(),focus:get_y()))
                for id,unit in ipairs(heroes) do
                    local pos=unit:get_point()
                    local facing=unit:get_facing()
                    local sx,sy=project(pos)
                    local hx,hy=project(pos:get_point_offset_vector(facing,130))
                    local b=ctx.feedback.inspect_seat(id)
                    local function visible(widget) return widget and widget.visible and 1 or 0 end
                    local function xy(widget) return widget and widget.x or -1,widget and widget.y or -1 end
                    local label_x,label_y=xy(b and b.label)
                    local ring_x,ring_y=xy(b and b.ring)
                    local arrow_x,arrow_y=xy(b and b.arrow)
                    local label,plate=visible(b and b.label),visible(b and b.plate)
                    local ring,arrow=visible(b and b.ring),visible(b and b.arrow)
                    local local_marker=viewer==id and 1 or 0
                    if label~=1 or plate~=1 or ring~=local_marker or arrow~=local_marker or not b or b.unit~=unit:get_id() then
                        errors=errors+1
                    end
                    ctx.record('IDPAIR_BADGE',('stage=%s step=%d seat=%d actor=%d unit=%d model=%d x=%.2f y=%.2f facing=%.2f sx=%.2f sy=%.2f hx=%.2f hy=%.2f '..
                        'widget_unit=%d caption=%s label=%d plate=%d lx=%.2f ly=%.2f ring=%d rx=%.2f ry=%.2f arrow=%d ax=%.2f ay=%.2f rot=%.2f')
                        :format(stage,step,viewer,id,unit:get_id(),unit:get_model(),pos:get_x(),pos:get_y(),facing,sx,sy,hx,hy,
                            b and b.unit or 0,b and b.caption or 'missing',label,plate,label_x,label_y,ring,ring_x,ring_y,arrow,arrow_x,arrow_y,b and b.rotation or 0))
                end
            end)
        end
        local function advance(n) for _=1,n do wait(1);sample() end end
        local function keys(sign,down)
            y3.player.with_local(function(p)
                local direction=p:get_id()==1 and sign or -sign
                ctx.set_local_key(direction==1 and 'D' or 'A',down,'injected')
            end)
        end
        local function trip(name,sign)
            stage='cross_'..name
            keys(sign,true)
            local crossed,arrived=false,false
            for _=1,160 do
                advance(1)
                local a,b=heroes[1]:get_point(),heroes[2]:get_point()
                if not crossed and (a:get_y()-b:get_y())*sign>=-15 then
                    check(stage,a:get_distance_with(b)<=125,('gap=%.2f'):format(a:get_distance_with(b)))
                    capture(stage);crossed=true
                end
                if a:get_y()*sign>=340 and b:get_y()*sign<=-340 then arrived=true;break end
            end
            keys(sign,false)
            check('swap_'..name,arrived and crossed)
            stage='after_'..name
            advance(18);capture(stage);advance(12)
        end
        ctx.record('IDPAIR_BEGIN','step_ticks=1 hz=20 owners=2')
        advance(10);capture('before');advance(10)
        trip('out',1)
        trip('back',-1)
        owners('native_badges',function(id)
            ctx.record('IDPAIR_LOCAL',('seat=%d samples=%d errors=%d'):format(id,step,errors))
            return errors==0
        end)
    end)
end
return Check
