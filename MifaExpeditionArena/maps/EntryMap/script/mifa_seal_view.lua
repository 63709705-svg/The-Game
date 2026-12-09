-- Local directional HUD, using MP_001's world compass (+X north, +Y east).
local View={}
local HZ=require('mifa_spell_build').hz
local FlowText=require 'mifa_flow_text'
local DIRECTIONS={'北','东北','东','东南','南','西南','西','西北'}
local INK,GOLD,MUTED={244,245,230},{255,210,129},{171,207,202}
local function direction(dx,dy)
    return DIRECTIONS[1+(math.floor(math.atan(dy,dx)*4/math.pi+.5)%8)]
end
function View.new(ctx)
    local api,hud={},nil
    local ring=require('mifa_falling_view').new()
    local site
    local function clear_ring()
        if site then ring.remove(site);site=nil end
    end
    local function update_ring(s)
        if s.event~='EV_004' or s.phase~='active' or not s.center then clear_ring();return end
        if site and site.x==s.center.x and site.y==s.center.y and site.radius==s.radius then
            ring.refresh()
            return
        end
        clear_ring()
        site={x=s.center.x,y=s.center.y,radius=s.radius,point=ctx.point(s.center.x,s.center.y)}
        ring.track(site,'objective',4)
    end
    local function remove()
        if hud then
            for _,w in ipairs(hud.nodes) do w:remove() end
            hud=nil
        end
    end
    local function create(viewer)
        local p={nodes={},rows={},lines={}}
        local parent=y3.ui.get_ui(viewer,'GameHUD')
        local function label(str,size,width,color)
            local w=parent:create_child('TextLabel')
            w:set_anchor(.5,.5);w:set_ui_size(width,44);w:set_font_size(size)
            w:set_text_alignment('中','中');w:set_text_color(color[1],color[2],color[3])
            w:set_text(str);w:set_intercepts_operations(false)
            p.nodes[#p.nodes+1]=w
            return w
        end
        p.box=label('■',24,40,{19,34,40})
        p.title=label('',24,305,INK)
        p.clock=label('',20,305,GOLD)
        for i=1,3 do p.rows[i]=label('',21,305,MUTED) end
        return p
    end
    function api.update(s)
        update_ring(s)
        y3.player.with_local(function(viewer)
            local active=s.phase=='active'
            if not active and (not s.ended or s.tick-s.ended>3*HZ) then remove(); return end
            local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
            if width<=0 or height<=0 then return end
            hud=hud or create(viewer)
            local scale=height/GameAPI.get_ui_resolution_y()
            local top=ctx.meta_damage and 232 or 127
            local x,y=width-175*scale,height-top*scale
            local spores=s.event=='EV_001'
            local rite=s.event=='EV_004'
            local name=rite and '献火镇域' or spores and '拾集夜孢' or '破除封像'
            local title=name..'已结束'
            if active then title=FlowText['run.goal']..' · '..name
            elseif s.phase=='success' then title=FlowText['run.objective_complete']..' · '..name
            elseif s.phase=='timeout' then title=FlowText['run.objective_fail']..' · '..(rite and '献火' or spores and '夜孢' or '封像')..'超时' end
            local seconds=math.max(0,math.ceil((s.deadline-s.tick)/HZ))
            if title~=hud.heading then hud.title:set_text(title);hud.heading=title end
            if active then
                local progress=(rite or spores) and ('%d / %d'):format(s.collected,s.total) or ('余 %d / 3 座'):format(s.remaining)
                local clock=('%s  ·  剩余 %02d:%02d'):format(progress,seconds//60,seconds%60)
                if clock~=hud.clock_text then hud.clock:set_text(clock);hud.clock_text=clock end
            end
            hud.seconds=seconds
            hud.clock:set_visible(active)
            local unit=ctx.hero(viewer:get_id())
            local origin=unit and unit:get_point()
            local nearest
            if spores and active then
                local best=math.huge
                local x,y=origin and origin:get_x(),origin and origin:get_y()
                for _,m in ipairs(s.targets) do
                    local distance=x and (m.x-x)^2+(m.y-y)^2 or 0
                    if distance<best then nearest,best=m,distance end
                end
            end
            local count=0
            for i,row in ipairs(hud.rows) do
                local m=active and s.targets[i]
                if spores then m=i==1 and nearest end
                local show=m and (spores or rite or m.actor~=nil) or false
                row:set_visible(show)
                if show then
                    local line=rite and '圈内击杀 · 圈心' or spores and '最近夜孢' or ('封像 %d'):format(i)
                    if origin then
                        local dx,dy=m.x-origin:get_x(),m.y-origin:get_y()
                        local meters=math.floor(math.sqrt(dx*dx+dy*dy)/100+.5)
                        line=line..('   %s  %d 米'):format(direction(dx,dy),meters)
                    end
                    if line~=hud.lines[i] then row:set_text(line);hud.lines[i]=line end
                    row:set_absolute_pos(x,y-(75+count*29)*scale)
                    count=count+1
                end
            end
            local panel_height=active and (69+count*29+9) or 44
            hud.box:set_widget_relative_scale(307/11.7,panel_height/11.7)
            hud.box:set_absolute_pos(x,y-panel_height*.20*scale)
            hud.title:set_absolute_pos(x,y-21*scale)
            hud.clock:set_absolute_pos(x,y-49*scale)
        end)
    end
    function api.reset() clear_ring();y3.player.with_local(remove) end
    function api.inspect()
        local n=0
        for _,w in ipairs(hud and hud.rows or {}) do if w:is_visible() then n=n+1 end end
        return {visible=hud and hud.title:is_visible() or false,markers=n,title=hud and hud.heading,
            seconds=hud and hud.seconds,clock_text=hud and hud.clock:is_visible() and hud.clock_text or nil,lines=hud and hud.lines,
            ring=site and ring.inspect(site) or nil}
    end
    return api
end
return View
