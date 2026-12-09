-- Rescue geometry is projected per viewer. The ledger remains the only owner of time and charges.
local View = {}
local FlowText=require 'mifa_flow_text'
local HZ, SEGMENTS = require('mifa_spell_build').hz, 20
-- The upgrade award occupies the line centered 157 design units below the top edge.
local PANEL = {left=25, top=188, width=344, header=40, row=48, inset=22}
local INK, PANEL_COLOR, TRACK = {233,250,247}, {18,34,41}, {72,97,105}
local SEAT_COLOR = {{126,235,221}, {241,198,129}, {171,194,248}, {237,174,196}}
local INACTIVE = {162,171,174}
local SQUARE = 11.7  -- Ink width of the size-24 square in the project's HUD font.
local boundary = {}
for i=1,SEGMENTS do
    local a=2*math.pi*(i-1)/SEGMENTS
    boundary[i]={math.cos(a),math.sin(a)}
end

local function label(parent,str,size,width,color)
    local w=parent:create_child('TextLabel')
    w:set_anchor(.5,.5)
    w:set_ui_size(width,math.max(40,size*2))
    w:set_font_size(size)
    w:set_text_alignment('中','中')
    w:set_text_color(color[1],color[2],color[3])
    w:set_text(str)
    w:set_intercepts_operations(false)
    return w
end

local function square(parent,color)
    return label(parent,'■',24,40,color)
end

local function box(w,x,y,width,height,scale)
    w:set_widget_relative_scale(width/SQUARE,height/SQUARE)
    w:set_absolute_pos(x,y+.30*height*scale)
end

local function projected(p)
    local pixel=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
    return pixel:get_x(),pixel:get_y()
end

function View.new(world)
    local api={}
    local hud,rows,rings,notices=nil,{},{},{}
    local effects={}
    local remaining

    local function remove_ring(id)
        local ring=rings[id]
        if not ring then return end
        for _,w in ipairs(ring.segments) do w:remove() end
        ring.badge:remove()
        ring.tag:remove()
        rings[id]=nil
    end

    local function remove_row(id)
        local row=rows[id]
        if not row then return end
        for _,widget in ipairs({row.caption,row.track,row.fill}) do widget:remove() end
        rows[id]=nil
    end

    local function paint_ring(parent,t,radius,available,width,height,scale)
        local id=t.id
        local color=available and SEAT_COLOR[id] or INACTIVE
        local ring=rings[id]
        if not ring then
            ring={segments={},points={},pixels={},badge=square(parent,PANEL_COLOR),tag=label(parent,'P'..id,19,54,color)}
            for i=1,SEGMENTS do ring.segments[i]=square(parent,color) end
            rings[id]=ring
        elseif ring.available~=available then
            ring.tag:set_text_color(color[1],color[2],color[3])
            for _,w in ipairs(ring.segments) do w:set_text_color(color[1],color[2],color[3]) end
        end
        ring.available=available
        if t.x~=ring.x or t.y~=ring.y or ring.radius~=radius then
            for i,v in ipairs(boundary) do
                ring.points[i]=world.point(t.x+v[1]*radius,t.y+v[2]*radius)
            end
            ring.x,ring.y,ring.radius=t.x,t.y,radius
        end
        -- Project each ground vertex through this camera, including during pause or rotation.
        -- The short gaps leave the terrain visible while making overlapping circles distinguishable.
        local ax,ay=projected(ring.points[SEGMENTS])
        for i,w in ipairs(ring.segments) do
            local bx,by=projected(ring.points[i])
            local x,y=(ax+bx)/2,(ay+by)/2
            local visible=x>=0 and x<=width and y>=0 and y<=height
            local p=ring.pixels[i]
            if not p then p={}; ring.pixels[i]=p end
            if p.visible~=visible then w:set_visible(visible) end
            if visible and (p.ax~=ax or p.ay~=ay or p.bx~=bx or p.by~=by or p.scale~=scale) then
                local dx,dy=bx-ax,by-ay
                local length=math.sqrt(dx*dx+dy*dy)
                w:set_widget_relative_scale(.82*length/(SQUARE*scale),3/SQUARE)
                w:set_widget_relative_rotation(-math.deg(math.atan(dy,dx)))
                w:set_absolute_pos(x,y)
            end
            -- Put the seat tag outside its own diagonal quadrant, clear of the units' overhead bars.
            if i==3+(id-1)*SEGMENTS/4 then
                if p.visible~=visible then ring.badge:set_visible(visible); ring.tag:set_visible(visible) end
                if visible and (p.bx~=bx or p.by~=by or p.scale~=scale) then
                    local ox,oy=projected(ring.points[(i-1+SEGMENTS/2)%SEGMENTS+1])
                    local dx,dy=bx-ox,by-oy
                    local length=math.max(1,math.sqrt(dx*dx+dy*dy))
                    local tx,ty=bx+dx/length*22*scale,by+dy/length*22*scale
                    box(ring.badge,tx,ty,36,24,scale)
                    ring.tag:set_absolute_pos(tx,ty)
                end
            end
            p.visible,p.ax,p.ay,p.bx,p.by,p.scale=visible,ax,ay,bx,by,scale
            ax,ay=bx,by
        end
    end

    local function paint_row(parent,t,id,state,notice,x,y,scale,viewer_id)
        local row=rows[id]
        local color=SEAT_COLOR[id]
        if not row then
            row={caption=label(parent,'',21,PANEL.width,color),track=square(parent,TRACK),
                fill=square(parent,color)}
            rows[id]=row
        end
        local can_rescue=t and state.remaining>0
        local ratio=can_rescue and math.min(1,t.progress/state.required) or 0
        local str
        if notice and not t then
            str=('P%d %s'):format(id,FlowText['revive.ready'])
            if type(notice.health)=='number' then str=str..(' · 恢复后生命 %g'):format(notice.health) end
        elseif not can_rescue then
            str=('P%d 待救 · 额度已用尽'):format(id)
        else
            local action=t.helpers>0 and '施救中' or (id==viewer_id and FlowText['death.soul'] or '等待队友入圈')
            str=('P%d %s   %.1f / %g 秒'):format(id,action,math.floor(t.progress/HZ*10)/10,state.required/HZ)
        end
        if row.str~=str then row.caption:set_text(str); row.str=str end
        row.caption:set_absolute_pos(x,y+(can_rescue and 5 or 0)*scale)
        row.track:set_visible(can_rescue==true)
        row.fill:set_visible(ratio>0)
        if can_rescue then
            local width=PANEL.width-2*PANEL.inset
            local line=y-13*scale
            box(row.track,x,line,width,5,scale)
            if ratio>0 then box(row.fill,x-width*(1-ratio)*scale/2,line,width*ratio,5,scale) end
        end
    end

    function api.update(state)
        for id,e in pairs(effects) do
            if e.hero.departed or world.tick()>=e.until_tick then e.fx:remove(); effects[id]=nil end
        end
        y3.player.with_local(function(viewer)
            local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
            if width<=0 or height<=0 then return end
            remaining=state.remaining
            local scale=height/GameAPI.get_ui_resolution_y()
            local parent=hud and hud.parent or y3.ui.get_ui(viewer,'GameHUD')
            if not hud then
                hud={parent=parent,panel=square(parent,PANEL_COLOR),title=label(parent,'',23,PANEL.width,INK)}
            end
            local x=(PANEL.left+PANEL.width/2)*scale
            local top=height-PANEL.top*scale
            local count=0
            for id=1,4 do
                local t=state.targets[id]
                if t and world.feedback and not rings[id] and state.remaining>0 then
                    world.feedback.cue('rescue_wait',world.point(t.x,t.y),id,('r%d.p%d.t%d'):format(world.round(),id,world.tick()))
                end
                local notice=notices[id]
                if t or (notice and (notice.hero.departed or world.tick()>=notice.until_tick)) then notices[id]=nil end
                if t then paint_ring(parent,t,state.radius,remaining>0,width,height,scale)
                else remove_ring(id) end
                if t or notices[id] then
                    local y=top-(PANEL.header+(count+.5)*PANEL.row)*scale
                    paint_row(parent,t,id,state,notices[id],x,y,scale,viewer:get_id())
                    count=count+1
                else remove_row(id) end
            end
            if hud.remaining~=remaining then
                hud.title:set_text(('队伍救援   剩余 %d 次'):format(remaining))
                hud.remaining=remaining
            end
            if hud.count~=count or hud.height~=height then
                local h=PANEL.header+count*PANEL.row
                box(hud.panel,x,top-h*scale/2,PANEL.width,h,scale)
                hud.title:set_absolute_pos(x,top-PANEL.header*scale/2)
                hud.count,hud.height=count,height
            end
        end)
    end

    function api.revived(hero)
        if not hero or not hero.unit then return end
        if world.feedback then world.feedback.cue('rescue_done',hero.unit:get_point(),hero.id,
            ('r%d.p%d.t%d'):format(world.round(),hero.id,world.tick())) end
        if effects[hero.id] then effects[hero.id].fx:remove() end
        local fx=y3.particle.create {type=world.fx,target=hero.unit:get_point(),height=54,
            scale=.46,time=1.4,immediate=true}
        effects[hero.id]={hero=hero,fx=fx,until_tick=world.tick()+HZ}
        y3.player.with_local(function()
            notices[hero.id]={hero=hero,health=hero.unit.get_hp and hero.unit:get_hp(),until_tick=world.tick()+2*HZ}
        end)
    end

    function api.reset()
        for _,e in pairs(effects) do e.fx:remove() end
        effects={}
        y3.player.with_local(function()
            for id=1,4 do remove_ring(id); remove_row(id) end
            if hud then hud.panel:remove(); hud.title:remove() end
            hud,remaining,notices=nil,nil,{}
        end)
    end

    -- Test readback distinguishes a retired entry (nil) from an expired effect (false).
    function api.inspect_effect(id)
        local effect=effects[id]
        if not effect then return nil end
        local handle=effect.fx:get_handle()
        return handle~=nil and GameAPI.sfx_is_exist(handle)
    end

    -- Native widget readback for local verification only.
    function api.inspect()
        local out={remaining=remaining,quota_visible=hud and hud.title:is_visible() or false,targets={},feedback={}}
        for id,ring in pairs(rings) do
            local n=0
            for _,w in ipairs(ring.segments) do if w:is_visible() then n=n+1 end end
            local row=rows[id]
            local ratio=0
            if row.fill:is_visible() then ratio=row.fill:get_relative_scale_x()/row.track:get_relative_scale_x() end
            out.targets[id]={visible=n>0,ring_segments=n,radius=ring.radius,ratio=ratio,progress_text=row.str}
        end
        for id in pairs(notices) do out.feedback[id]=rows[id] and rows[id].str end
        return out
    end
    return api
end
return View
