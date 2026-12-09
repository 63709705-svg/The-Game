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
            if sound then pcall(sound.stop,sound,owner,true) end
        end
    end)
end
function View.new(world)
    local api,playing={},{}
    local idle={barrage={},tracking={}}
    local limits={barrage=5,tracking=2}
    local allocated={barrage=0,tracking=0}
    local partial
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
    local function new_group(kind)
        allocated[kind]=allocated[kind]+1
        return {kind=kind,edges={}}
    end
    local function complete(group)
        return #group.edges==11 and (group.kind~='tracking' or group.lock_label~=nil)
    end
    local function add_control(group,player)
        local w
        if not group.root then
            group.root=y3.ui.get_ui(player,'GameHUD'):create_child('Layout')
            group.root:set_anchor(.5,.5)
            group.root:set_intercepts_operations(false)
            group.root:set_visible(false)
            return
        end
        if #group.edges<11 then
            if group.kind=='tracking' then w=widget(group.root,'■',237,117,240,24)
            else w=widget(group.root,'■',255,158,44,24) end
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
    function api.prepare()
        if omit or lazy or (not partial and allocated.barrage>=limits.barrage and allocated.tracking>=limits.tracking) then return end
        y3.player.with_local(function(player)
            -- The 16-tick introduction allows the first three 11-edge warnings to
            -- finish beforehand. Later volleys reuse the same battle-owned controls.
            for _=1,3 do
                if not partial then
                    if allocated.barrage<limits.barrage then partial=new_group('barrage')
                    elseif allocated.tracking<limits.tracking then partial=new_group('tracking')
                    else return end
                end
                add_control(partial,player)
                if complete(partial) then
                    local pool=idle[partial.kind]
                    pool[#pool+1]=partial
                    partial=nil
                end
            end
        end)
    end
    local measure_writes=arg.lua_mifa_party_warm_sources=='yes' or arg.lua_mifa_overlap=='yes'
    local function line(s,index,a,b,c,d,scale,thickness)
        local previous=s.last_lines[index]
        if previous and previous[1]==a and previous[2]==b and previous[3]==c
            and previous[4]==d and previous[5]==scale then return end
        if not previous then previous={};s.last_lines[index]=previous end
        previous[1],previous[2],previous[3],previous[4],previous[5]=a,b,c,d,scale
        local w=s.edges[index]
        local dx,dy=c-a,d-b
        local x,y=(a+c)/2,(b+d)/2
        local sx,sy=math.sqrt(dx*dx+dy*dy)/(11.7*scale),thickness/11.7
        local rotation=-math.deg(math.atan(dy,dx))
        if s.kind~='barrage' then
            w:set_absolute_pos(x,y)
            w:set_widget_relative_scale(sx,sy)
            w:set_widget_relative_rotation(rotation)
            return
        end
        local cache=s.group_ui.edge_transforms
        local last=cache[index]
        if not last then last={};cache[index]=last end
        local count=s.hud_writes
        if count then count.original=count.original+1 end
        if last.x~=x or last.y~=y then
            w:set_absolute_pos(x,y)
            last.x,last.y=x,y
            if count then count.position=count.position+1 end
        end
        if last.sx~=sx or last.sy~=sy then
            w:set_widget_relative_scale(sx,sy)
            last.sx,last.sy=sx,sy
            if count then count.scale=count.scale+1 end
        end
        if last.rotation~=rotation then
            w:set_widget_relative_rotation(rotation)
            last.rotation=rotation
            if count then count.rotation=count.rotation+1 end
        end
    end
    local function show_warning(s)
        y3.player.with_local(function(p)
            s.last_lines={}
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
            if s.kind=='barrage' then
                group.edge_transforms=group.edge_transforms or {}
                if measure_writes then
                    s.hud_writes={original=0,position=0,scale=0,rotation=0}
                end
            end
        end)
        -- Commit final world-projected positions while the parent is hidden.
        api.draw(s)
        local count=s.hud_writes
        if count then
            count.open_original,count.open_position,count.open_scale,count.open_rotation=
                count.original,count.position,count.scale,count.rotation
        end
        y3.player.with_local(function() s.group_ui.root:set_visible(true) end)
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
                -- Absolute child coordinates depend on the viewport and the parent transform.
                if s.kind=='barrage' then group.edge_transforms={} end
            end
            local nx,ny=-s.dy*s.radius,s.dx*s.radius
            local x,y=s.x,s.y
            local tx,ty=x+s.dx*s.span,y+s.dy*s.span
            local x1,y1=project(x,y)
            local x2,y2=project(tx,ty)
            local sx1,sy1=project(x+nx,y+ny)
            local sx2,sy2=project(x-nx,y-ny)
            local ex1,ey1=project(tx+nx,ty+ny)
            local ex2,ey2=project(tx-nx,ty-ny)
            line(s,1,x1,y1,x2,y2,scale,2)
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
        for _,w in ipairs(group.edges) do w:remove() end
        if group.reticle then group.reticle:remove() end
        if group.lock_label then group.lock_label:remove() end
        if group.root then group.root:remove() end
    end
    function api.release_warning(s)
        if s.arrow then s.arrow:remove();s.arrow=nil end
        y3.player.with_local(function()
            if not s.edges then return end
            local count=s.hud_writes
            if count then
                world.record('BOSS_HUD_WRITES',('round=%d group=%d id=%d open_original=%d open_position=%d open_scale=%d open_rotation=%d original=%d position=%d scale=%d rotation=%d')
                    :format(world.round(),s.group,s.id,count.open_original,count.open_position,count.open_scale,count.open_rotation,
                            count.original,count.position,count.scale,count.rotation))
                s.hud_writes=nil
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
            if playing[kind] then pcall(playing[kind].stop,playing[kind],owner,true) end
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
            for _,sound in pairs(playing) do pcall(sound.stop,sound,owner,true) end
            playing={}
        end)
    end
    return api
end
return View
