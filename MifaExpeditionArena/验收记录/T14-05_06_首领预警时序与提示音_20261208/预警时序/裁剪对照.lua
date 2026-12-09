-- The edges are projected from the same world-space capsule used by collision.
local View={}
local function diagnostic(ok,v)
    if ok then return v==nil and 'nil' or tostring(v):gsub('%s+','_') end
    return 'error_'..tostring(v):gsub('%s+','_'):sub(1,160)
end
-- Keep the native SoundEntity. The bundled Lua adapter omits the volume
-- argument of the installed game API; positional playback also requests ensure_play.
local function play(owner,key,point,volume)
    return require('mifa_feedback').play_native(owner,key,point,volume,false)
end
function View.probe(world,point)
    y3.player.with_local(function(owner)
        local enabled=diagnostic(pcall(GameAPI.get_battle_bgm_state))
        local volume=diagnostic(pcall(GameAPI.get_battle_volume))
        world.record('BOSS_AUDIO_DEVICE',('viewer=%d battle_on=%s volume=%s'):format(owner:get_id(),enabled,volume))
        for _,key in ipairs({134299890,134299891,134217954}) do
            local sound,route,r3,r2=play(owner,key,point,65)
            local name=diagnostic(pcall(GameAPI.audio_key_to_str,key))
            world.record('BOSS_AUDIO_PROBE',('viewer=%d sound=%d path=%s native=%d key_text=%s r3=%s r2=%s')
                :format(owner:get_id(),key,route,sound and 1 or 0,name,r3,r2))
            if sound then pcall(require('mifa_feedback').stop_native,owner,sound) end
        end
    end)
end
function View.new(world)
    local api,playing={},{}
    local idle={barrage={},tracking={}}
    local limits={barrage=5,tracking=2}
    local allocated={barrage=0,tracking=0}
    local partial
    local fan_layer,fan_visible,fan_members=nil,false,0
    local omit=arg.lua_mifa_overlap=='yes' and arg.lua_mifa_hide_boss_warning_hud=='yes'
    local lazy=arg.lua_mifa_overlap=='yes' and arg.lua_mifa_lazy_boss_warning_hud=='yes'
    local skip_arrow=arg.lua_mifa_overlap=='yes' and arg.lua_mifa_skip_boss_warning_arrow=='yes'
    local function project(x,y)
        local point=world.point(x,y)
        local screen=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(point.handle))
        return screen:get_x(),screen:get_y()
    end
    local function widget(parent,glyph,r,g,b,size)
        local w=parent:create_child('TextLabel')
        w:set_anchor(.5,.5);w:set_ui_size(72,72);w:set_font_size(size)
        w:set_text_alignment('中','中');w:set_text_color(r,g,b);w:set_text(glyph)
        w:set_intercepts_operations(false)
        return w
    end
    -- This registered, uniformly white texture has no transparent font bearings.
    -- Its rectangular footprint can end at the same pixel as the projected cap.
    local function strip(parent,r,g,b)
        local w=parent:create_child('Image')
        w:set_anchor(.5,.5)
        w:set_image(106329)
        w:set_image_color(r,g,b,255)
        w:set_intercepts_operations(false)
        return w
    end
    local function new_group(kind)
        allocated[kind]=allocated[kind]+1
        return {kind=kind,edges={},edge_backs={}}
    end
    local function complete(group)
        return #group.edges==11 and (group.kind~='tracking' or group.lock_label~=nil)
    end
    local function add_control(group,player)
        local w
        if not group.root then
            local parent=y3.ui.get_ui(player,'GameHUD')
            if group.kind=='barrage' then
                if not fan_layer then
                    fan_layer=parent:create_child('Layout')
                    fan_layer:set_anchor(.5,.5)
                    fan_layer:set_intercepts_operations(false)
                    fan_layer:set_z_order(10) -- Local marker 13–15, seat plate 16, name 17.
                    -- Keep the subtree laid out. Its closed clip is entirely outside the window.
                    fan_layer:set_ui_size(1,1)
                    fan_layer:set_absolute_pos(-4,-4)
                    GameAPI.set_layout_clipping_enable(player.handle,fan_layer.handle,true)
                    return
                end
                parent=fan_layer
            end
            group.root=parent:create_child('Layout')
            group.root:set_anchor(.5,.5)
            group.root:set_intercepts_operations(false)
            group.root:set_visible(false)
            return
        end
        if #group.edges<11 then
            if group.kind=='barrage' then
                local index=#group.edges+1
                if (index==2 or index==3) and not group.edge_backs[index] then
                    group.edge_backs[index]=strip(group.root,30,22,32)
                    return
                end
                w=strip(group.root,255,158,44)
            else w=widget(group.root,'■',237,117,240,24) end
            group.edges[#group.edges+1]=w
        elseif not group.reticle then
            w=widget(group.root,'◎',255,179,251,45)
            group.reticle=w
        else
            w=widget(group.root,'追踪锁定',255,184,251,21)
            w:set_ui_size(155,36)
            group.lock_label=w
        end
    end
    function api.prepare(first_volley_only)
        if omit or lazy or (not partial and allocated.barrage>=limits.barrage and allocated.tracking>=limits.tracking) then return end
        if first_volley_only and not partial and allocated.barrage>=3 then return end
        y3.player.with_local(function(player)
            for _=1,first_volley_only and 1 or 3 do
                if not partial then
                    if allocated.barrage<limits.barrage then partial=new_group('barrage')
                    elseif allocated.tracking<limits.tracking then partial=new_group('tracking')
                    else return end
                end
                add_control(partial,player)
                if complete(partial) then
                    local pool=idle[partial.kind]
                    -- The next volley claims the tail in preview order. Newly finished
                    -- controls must not displace an already projected lane.
                    table.insert(pool,1,partial)
                    partial=nil
                end
            end
        end)
    end
    local function line(s,index,a,b,c,d,scale,thickness)
        local previous=s.last_lines[index]
        if previous and previous[1]==a and previous[2]==b and previous[3]==c
            and previous[4]==d and previous[5]==scale then return end
        if not previous then previous={};s.last_lines[index]=previous end
        previous[1],previous[2],previous[3],previous[4],previous[5]=a,b,c,d,scale
        local w=s.edges[index]
        local dx,dy=c-a,d-b
        local x,y=(a+c)/2,(b+d)/2
        local length=math.sqrt(dx*dx+dy*dy)/scale
        local angle=-math.deg(math.atan(dy,dx))
        local back=s.group_ui.edge_backs[index]
        if back then
            back:set_absolute_pos(x,y)
            back:set_ui_size(length,thickness+4)
            back:set_widget_relative_rotation(angle)
        end
        w:set_absolute_pos(x,y)
        if s.kind=='barrage' then w:set_ui_size(length,thickness)
        else w:set_widget_relative_scale(length/11.7,thickness/11.7) end
        w:set_widget_relative_rotation(angle)
    end
    local function show_warning(s)
        y3.player.with_local(function(p)
            local group=table.remove(idle[s.kind])
            if not group and partial and partial.kind==s.kind then
                group,partial=partial,nil
            end
            group=group or new_group(s.kind)
            s.hud_created=0
            while not complete(group) do
                add_control(group,p)
                s.hud_created=s.hud_created+1
            end
            s.edges,s.reticle,s.lock_label=group.edges,group.reticle,group.lock_label
            s.group_ui=group
            s.hud_prepared=group.preview_lines and 1 or 0
            s.last_lines=group.preview_lines or {}
            if s.kind=='barrage' and not group.preview_lines then group.root:set_visible(true) end
            group.preview_lines=nil
            if s.kind=='barrage' then fan_members=fan_members+1 end
        end)
        api.draw(s)
        if s.kind=='tracking' then y3.player.with_local(function() s.group_ui.root:set_visible(true) end) end
    end
    function api.can_preview_fan(stage,count,tick)
        return not fan_visible and not omit and not lazy and #idle.barrage>=count
            and (not tick or not idle.barrage[#idle.barrage].preview_lines or tick%3==0)
            and not (arg.lua_mifa_overlap=='yes' and stage==2 and arg.lua_mifa_delay_fan_hud=='yes')
    end
    function api.preview_fan(lanes)
        -- The common layer remains hidden. The same pool order is consumed at the actual lock tick.
        y3.player.with_local(function()
            local newly_staged=0
            for i,s in ipairs(lanes) do
                local g=idle.barrage[#idle.barrage-i+1]
                s.group_ui,s.edges,s.last_lines=g,g.edges,g.preview_lines or {}
                api.draw(s)
                if not g.preview_lines then g.root:set_visible(true);newly_staged=newly_staged+1 end
                g.preview_lines=s.last_lines
            end
            if newly_staged>0 and arg.lua_mifa_capture=='yes' then
                world.record('BOSS_FAN_PREVIEW',('lanes=%d newly_staged=%d'):format(#lanes,newly_staged))
            end
        end)
    end
    function api.reveal_fan()
        if fan_members==0 or fan_visible then return end
        y3.player.with_local(function()
            -- A phase change can leave unused prepositioned lanes from a wider fan.
            for _,g in ipairs(idle.barrage) do
                if g.preview_lines then g.root:set_visible(false);g.preview_lines=nil end
            end
            GameAPI.set_layout_clipping_enable(fan_layer.player.handle,fan_layer.handle,false)
            fan_visible=true
        end)
    end
    function api.warning(s)
        if not skip_arrow then
            s.arrow=y3.particle.create{type=101743,target=world.point(s.x+s.dx*math.min(75,s.span),s.y+s.dy*math.min(75,s.span)),
                height=8,angle=math.deg(math.atan(s.dy,s.dx)),scale=.55,time=-1,immediate=true}
        end
        if omit then return end
        if arg.lua_mifa_overlap=='yes' and arg.lua_mifa_delay_fan_hud=='yes' and s.stage==2 and s.kind=='barrage' then
            s.hud_due=world.tick()+12
        else
            show_warning(s)
        end
    end
    function api.show_deferred(s)
        s.hud_due=nil
        show_warning(s)
        if s.kind=='barrage' then api.reveal_fan() end
        world.record('OVERLAP_FAN_HUD',('group=%d id=%d warned=%d hud_created=%d hud_edges=%d counter_ns=%s')
            :format(s.group,s.id,s.warned,s.hud_created or 0,s.edges and #s.edges or 0,tostring(python.debug_ns_timestamp())))
    end
    function api.capture_fan(warnings)
        y3.player.with_local(function(viewer)
            local seat=viewer:get_id()
            local file=('t1506_fan_%s_p%d'):format(arg.lua_mifa_run,seat)
            local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
            for _,s in ipairs(warnings) do
                local points={}
                for _,line in ipairs(s.last_lines or {}) do
                    points[#points+1]=('%.2f,%.2f,%.2f,%.2f'):format(line[1],line[2],line[3],line[4])
                end
                world.record('OVERLAP_FAN_PIXELS',('seat=%d group=%d lane=%d hud_visible=%d width=%d height=%d points=%s file=%s.png')
                    :format(seat,s.group,s.id,s.group_ui and s.group_ui.root:is_visible() and 1 or 0,width,height,
                            table.concat(points,'|'),file))
            end
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',file,1280,720)
        end)
    end
    function api.draw(s)
        y3.player.with_local(function()
            local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
            local scale=height/GameAPI.get_ui_resolution_y()
            if scale<=0 or not s.edges then return end
            local group=s.group_ui
            if group.width~=width or group.height~=height or group.scale~=scale then
                group.root:set_ui_size(width/scale,height/scale)
                group.root:set_absolute_pos(width/2,height/2)
                group.width,group.height,group.scale=width,height,scale
                s.last_lines={}
            end
            local nx,ny=-s.dy*s.radius,s.dx*s.radius
            local x,y=s.x,s.y
            local tx,ty=x+s.dx*s.span,y+s.dy*s.span
            local x1,y1=project(x,y)
            local x2,y2=project(tx,ty)
            local sx1,sy1=project(x+nx,y+ny)
            local ex1,ey1=project(tx+nx,ty+ny)
            if s.kind=='barrage' then
                local axis,edge=s.last_lines[1],s.last_lines[2]
                -- Four noncollinear anchors identify the projection of this ground-plane
                -- capsule. A new aim, clipped span, camera or viewport must still redraw.
                if axis and edge and group.source_x==x and group.source_y==y and group.dir_x==s.dx
                    and group.dir_y==s.dy and group.span==s.span and group.radius==s.radius
                    and axis[1]==x1 and axis[2]==y1 and axis[3]==x2 and axis[4]==y2 and axis[5]==scale
                    and edge[1]==sx1 and edge[2]==sy1 and edge[3]==ex1 and edge[4]==ey1 then return end
                group.source_x,group.source_y,group.dir_x,group.dir_y=x,y,s.dx,s.dy
                group.span,group.radius=s.span,s.radius
            end
            local sx2,sy2=project(x-nx,y-ny)
            local ex2,ey2=project(tx-nx,ty-ny)
            line(s,1,x1,y1,x2,y2,scale,s.kind=='barrage' and 4 or 2)
            line(s,2,sx1,sy1,ex1,ey1,scale,4)
            line(s,3,sx2,sy2,ex2,ey2,scale,4)
            local angle=math.atan(s.dy,s.dx)
            local index=4
            for half=1,2 do
                local cx,cy=x,y
                local start=angle+math.pi/2
                if half==2 then cx,cy=tx,ty;start=angle-math.pi/2 end
                local px,py=sx1,sy1
                if half==2 then px,py=ex2,ey2 end
                for j=1,4 do
                    local a=start+j*math.pi/4
                    local qx,qy
                    if j<4 then qx,qy=project(cx+math.cos(a)*s.radius,cy+math.sin(a)*s.radius)
                    elseif half==1 then qx,qy=sx2,sy2
                    else qx,qy=ex1,ey1 end
                    line(s,index,px,py,qx,qy,scale,3)
                    index=index+1;px,py=qx,qy
                end
            end
            if s.reticle then
                local p=s.target.unit:get_point()
                local px,py=project(p:get_x(),p:get_y())
                s.reticle:set_absolute_pos(px,py)
                s.lock_label:set_absolute_pos(px,py+127*scale)
            end
        end)
    end
    local function remove_controls(group)
        for _,back in pairs(group.edge_backs) do back:remove() end
        for i,w in ipairs(group.edges) do
            w:remove()
        end
        if group.reticle then group.reticle:remove() end
        if group.lock_label then group.lock_label:remove() end
        if group.root then group.root:remove() end
    end
    function api.release_warning(s)
        if s.arrow then s.arrow:remove();s.arrow=nil end
        y3.player.with_local(function()
            if not s.edges then return end
            if s.kind=='barrage' then
                fan_members=fan_members-1
                if fan_members==0 then
                    GameAPI.set_layout_clipping_enable(fan_layer.player.handle,fan_layer.handle,true)
                    fan_visible=false
                end
            end
            if #idle[s.kind]<limits[s.kind] then
                s.group_ui.root:set_visible(false)
                idle[s.kind][#idle[s.kind]+1]=s.group_ui
            else
                remove_controls(s.group_ui)
                allocated[s.kind]=allocated[s.kind]-1
            end
            s.edges,s.reticle,s.lock_label,s.last_lines,s.group_ui=nil,nil,nil,nil,nil
        end)
    end
    function api.clear_warning_pool()
        y3.player.with_local(function()
            for _,pool in pairs(idle) do
                for _,group in ipairs(pool) do remove_controls(group) end
            end
            if partial then remove_controls(partial);partial=nil end
            if fan_layer then fan_layer:remove() end
            fan_layer,fan_visible,fan_members=nil,false,0
            allocated={barrage=0,tracking=0}
            idle={barrage={},tracking={}}
        end)
    end
    function api.fire(s)
        api.release_warning(s)
        local socket=s.kind=='tracking' and 'attack2' or 'attack1'
        s.fx=y3.particle.create{type=s.kind=='tracking' and 100412 or 100500,target=s.source.unit,socket=socket,detach=true,
            height=42,angle=math.deg(math.atan(s.dy,s.dx)),scale=s.kind=='tracking' and .7 or .55,time=-1,immediate=true}
        world.record('BOSS_RELEASE_SOCKET',('key=%s kind=%s source=%d socket=%s native=%d')
            :format(s.key,s.kind,s.source.id,socket,s.fx and 1 or 0))
    end
    function api.move(s)
        s.fx:set_point(world.point(s.x,s.y))
        if not s.visual_in_flight then s.fx:set_height(42);s.visual_in_flight=true end
        if s.kind=='tracking' then s.fx:set_facing(math.deg(math.atan(s.dy,s.dx))) end
    end
    function api.finish(s)
        if s.fx then s.fx:remove();s.fx=nil end
    end
    function api.cue(kind,group,point)
        y3.player.with_local(function(owner)
            local key=kind=='tracking' and 134299891 or 134299890
            if playing[kind] then pcall(require('mifa_feedback').stop_native,owner,playing[kind]) end
            local sound,route,r3,r2
            if world.feedback then
                sound,route,r3,r2=world.feedback.cue(kind,point,0,'r'..world.round()..'.boss.'..group)
            else
                sound,route,r3,r2=play(owner,key,point,65);playing[kind]=sound
            end
            world.record('BOSS_ATTACK_CUE',('viewer=%d group=%d kind=%s sound=%d native=%d path=%s r3=%s r2=%s')
                :format(owner:get_id(),group,kind,key,sound and 1 or 0,route,r3,r2))
        end)
    end
    function api.stop_audio()
        y3.player.with_local(function(owner)
            for _,sound in pairs(playing) do pcall(require('mifa_feedback').stop_native,owner,sound) end
            playing={}
        end)
    end
    return api
end
return View
