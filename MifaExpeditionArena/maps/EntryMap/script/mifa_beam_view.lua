-- Each viewer projects every occupied beam slot. Its owner and hits belong to mifa_beam.
local View={}
local INK={49,30,25}
local GOLD={255,180,48}
local LIGHT={255,250,205}
local GLYPH_SPAN=11.7 -- size-24 square in this project's HUD font
local AURA_COLOR={143,247,255}
local circle={}
for i=1,16 do
    local angle=2*math.pi*(i-1)/16
    circle[i]={math.cos(angle),math.sin(angle)}
end

local function glyph(root,text,color,size)
    local w=root:create_child('TextLabel')
    w:set_anchor(.5,.5)
    w:set_ui_size(72,72)
    w:set_font_size(size)
    w:set_text_alignment('中','中')
    w:set_text_color(color[1],color[2],color[3])
    w:set_text(text)
    w:set_intercepts_operations(false)
    return w
end

local function create(viewer,lock)
    local root=y3.ui.get_ui(viewer,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5)
    root:set_intercepts_operations(false)
    root:set_z_order(40+lock.source.id)
    root:set_visible(false)
    local group={root=root,lock=lock,viewer=viewer:get_id(),controls={}}
    for i,color in ipairs({INK,GOLD,LIGHT}) do group.controls[i]=glyph(root,'■',color,24) end
    group.controls[4]=glyph(root,'◎',INK,40)
    group.controls[5]=glyph(root,'◎',GOLD,32)
    return group
end

local function pixel(p)
    local screen=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
    return screen:get_x(),screen:get_y()
end
local function projected(actor)
    local p=actor.unit:get_point()
    local raised=y3.point.create(p:get_x(),p:get_y(),p:get_z()+42)
    return pixel(raised)
end

local function visible(g,value)
    if value~=g.visible then g.visible=value;g.root:set_visible(value) end
end

local function draw_aura(g,w,h,scale)
    local a=g.lock.aura
    if not a then return false end
    local ring=g.aura
    if not ring then
        ring={segments={}}
        for i=1,#circle do ring.segments[i]={control=glyph(g.root,'■',AURA_COLOR,24)} end
        g.aura=ring
    end
    local z=g.lock.target.unit:get_point():get_z()+4
    if ring.x~=a.x or ring.y~=a.y or ring.z~=z or ring.radius~=a.radius then
        ring.x,ring.y,ring.z,ring.radius=a.x,a.y,z,a.radius
        ring.center=y3.point.create(a.x,a.y,z)
        for i,v in ipairs(circle) do
            ring.segments[i].point=y3.point.create(a.x+v[1]*a.radius,a.y+v[2]*a.radius,z)
        end
    end
    local cx,cy=pixel(ring.center)
    local ax,ay=pixel(ring.segments[#circle].point)
    local left,right,bottom,top=ax,ax,ay,ay
    for _,s in ipairs(ring.segments) do
        local bx,by=pixel(s.point)
        if ax~=s.ax or ay~=s.ay or bx~=s.bx or by~=s.by or scale~=s.scale or w~=s.w or h~=s.h then
            s.ax,s.ay,s.bx,s.by,s.scale,s.w,s.h=ax,ay,bx,by,scale,w,h
            local dx,dy=bx-ax,by-ay
            local angle=math.atan(dy,dx)
            s.control:set_widget_relative_rotation(-math.deg(angle))
            s.control:set_widget_relative_scale(math.max(1,.90*math.sqrt(dx*dx+dy*dy)/scale)/GLYPH_SPAN,3.5/GLYPH_SPAN)
            s.control:set_absolute_pos((ax+bx)/2-math.sin(angle)*scale,(ay+by)/2+math.cos(angle)*scale)
        end
        left,right,bottom,top=math.min(left,bx),math.max(right,bx),math.min(bottom,by),math.max(top,by)
        ax,ay=bx,by
    end
    ring.cx,ring.cy,ring.rx,ring.ry=cx,cy,(right-left)/2,(top-bottom)/2
    ring.visible=right>=0 and left<=w and top>=0 and bottom<=h
    return ring.visible
end

local function draw(g)
    local lock=g.lock
    if not lock.source.unit:is_exist() or not lock.target.unit:is_exist() then visible(g,false);return end
    local w,h=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=h/GameAPI.get_ui_resolution_y()
    if w<=0 or h<=0 or scale<=0 then visible(g,false);return end
    local x,y=projected(lock.source)
    local tx,ty=projected(lock.target)
    if w~=g.width or h~=g.height or scale~=g.scale then
        g.root:set_ui_size(w/scale,h/scale)
        g.root:set_absolute_pos(w/2,h/2)
    end
    local aura_visible=draw_aura(g,w,h,scale)
    if x==g.x and y==g.y and tx==g.tx and ty==g.ty and w==g.width and h==g.height and scale==g.scale and g.visible
        and aura_visible==g.aura_visible then return end
    g.aura_visible=aura_visible
    g.x,g.y,g.tx,g.ty,g.width,g.height,g.scale=x,y,tx,ty,w,h,scale
    if not aura_visible and (math.max(x,tx)<0 or math.min(x,tx)>w or math.max(y,ty)<0 or math.min(y,ty)>h) then visible(g,false);return end
    local dx,dy=tx-x,ty-y
    local length=math.sqrt(dx*dx+dy*dy)
    local angle=math.atan(dy,dx)
    local nx,ny=-math.sin(angle),math.cos(angle)
    local mx,my=(x+tx)/2,(y+ty)/2
    -- As with the rescue HUD, compensate the ink baseline after rotation so the
    -- border, gold body and pale core stay centered on exactly the same chord.
    for i,thickness in ipairs({11,7,3}) do
        local control=g.controls[i]
        local offset=.30*thickness*scale
        control:set_absolute_pos(mx+nx*offset,my+ny*offset)
        control:set_widget_relative_scale(math.max(length/scale,1)/GLYPH_SPAN,thickness/GLYPH_SPAN)
        control:set_widget_relative_rotation(-math.deg(angle))
    end
    g.controls[4]:set_absolute_pos(tx,ty)
    g.controls[5]:set_absolute_pos(tx,ty)
    visible(g,true)
end

function View.new()
    local api,groups={},{}
    local function index(seat,slot) return seat+4*((slot or 1)-1) end
    function api.track(lock)
        y3.player.with_local(function(viewer)
            local key=index(lock.source.id,lock.slot)
            local g=groups[key]
            if not g then g=create(viewer,lock);groups[key]=g end
            draw(g)
        end)
    end
    function api.refresh()
        if next(groups)==nil then return end
        y3.player.with_local(function()
            for _,g in pairs(groups) do draw(g) end
        end)
    end
    function api.remove(lock)
        y3.player.with_local(function()
            local key=index(lock.source.id,lock.slot)
            local g=groups[key]
            if not g or g.lock~=lock then return end
            visible(g,false)
            for _,control in ipairs(g.controls) do control:remove() end
            if g.aura then for _,s in ipairs(g.aura.segments) do s.control:remove() end end
            g.root:remove()
            groups[key]=nil
        end)
    end
    function api.inspect(seat,slot)
        local g=groups[index(seat,slot)]
        if not g then return nil end
        return {viewer=g.viewer,id=g.lock.id,source=seat,slot=slot or 1,target=g.lock.target.id,visible=g.visible and g.root:is_visible(),
            aura_visible=g.aura and g.visible and g.aura.visible and g.root:is_visible() or false,
            aura_x=g.aura and g.aura.cx,aura_y=g.aura and g.aura.cy,aura_rx=g.aura and g.aura.rx,aura_ry=g.aura and g.aura.ry,
            x=g.x,y=g.y,tx=g.tx,ty=g.ty,width=g.width,height=g.height,scale=g.scale}
    end
    return api
end

return View
