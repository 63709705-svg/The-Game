-- Camera-projected ground rings for telegraphs and the field objective.
local View={}
local SIDES=16
local WARNING={255,172,68}
local IMPACT={255,238,159}
local OBJECTIVE={105,241,183}
local function glyph(root)
    local w=root:create_child('TextLabel')
    w:set_anchor(.5,.5);w:set_ui_size(72,72);w:set_font_size(24);w:set_text_alignment('中','中')
    w:set_text('■');w:set_intercepts_operations(false)
    return w
end
local function line(w,x,y,tx,ty,thickness,scale)
    local dx,dy=tx-x,ty-y
    local angle=math.atan(dy,dx)
    local offset=.30*thickness*scale
    w:set_widget_relative_rotation(-math.deg(angle))
    w:set_widget_relative_scale(math.max(1,math.sqrt(dx*dx+dy*dy)/scale)/11.7,thickness/11.7)
    w:set_absolute_pos((x+tx)/2-math.sin(angle)*offset,(y+ty)/2+math.cos(angle)*offset)
end
local function project(p)
    local xy=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
    return xy:get_x(),xy:get_y()
end
local function create(player,c,stage)
    -- At the 300 cm objective radius, 48 chords keep the edge within 1 cm.
    local sides=stage=='objective' and 48 or SIDES
    local root=y3.ui.get_ui(player,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5);root:set_intercepts_operations(false);root:set_z_order(stage=='objective' and 24 or 43);root:set_visible(false)
    local z=c.point:get_z()
    local g={root=root,segments={},points={},center=y3.point.create(c.x,c.y,z+4),z=z,cast=c}
    for i=1,sides do
        local a=2*math.pi*i/sides
        g.points[i]=y3.point.create(c.x+c.radius*math.cos(a),c.y+c.radius*math.sin(a),z+4)
    end
    for i=1,sides+2 do g.segments[i]=glyph(root) end
    return g
end
local function draw(g)
    local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=height/GameAPI.get_ui_resolution_y()
    if width<=0 or height<=0 or scale<=0 then return end
    if g.width~=width or g.height~=height then
        g.root:set_ui_size(width/scale,height/scale)
        g.root:set_absolute_pos(width/2,height/2)
        g.width,g.height=width,height
    end
    local cx,cy=project(g.center)
    local sides=#g.points
    local x,y=project(g.points[sides])
    local qx,qy=project(g.points[sides//4])
    local star_x,star_y=project(g.star)
    if g.cx==cx and g.cy==cy and g.east_x==x and g.east_y==y and g.north_x==qx and g.north_y==qy
        and g.star_x==star_x and g.star_y==star_y and g.scale==scale and g.drawn_stage==g.stage then return end
    g.east_x,g.east_y,g.north_x,g.north_y,g.star_x,g.star_y,g.scale,g.drawn_stage=x,y,qx,qy,star_x,star_y,scale,g.stage
    local left,right,bottom,top=x,x,y,y
    for i,p in ipairs(g.points) do
        local sx,sy=project(p)
        local segment=g.segments[i]
        line(segment,x,y,sx,sy,g.stage=='warning' and 4.5 or 6,scale)
        left,right,bottom,top=math.min(left,sx),math.max(right,sx),math.min(bottom,sy),math.max(top,sy)
        x,y=sx,sy
    end
    local sx,sy=star_x,star_y
    local arm=(g.stage=='warning' and 8 or 13)*scale
    line(g.segments[sides+1],sx-arm,sy,sx+arm,sy,4,scale)
    line(g.segments[sides+2],sx,sy-arm,sx,sy+arm,4,scale)
    g.cx,g.cy,g.rx,g.ry=cx,cy,(right-left)/2,(top-bottom)/2
    local visible=right>=0 and left<=width and math.max(top,sy)>=0 and math.min(bottom,sy)<=height
    if g.visible~=visible then g.root:set_visible(visible);g.visible=visible end
end
function View.new()
    local groups={}
    local api={}
    function api.track(c,stage,height)
        y3.player.with_local(function(player)
            local g=groups[c]
            if not g then g=create(player,c,stage);groups[c]=g end
            if g.stage~=stage then
                g.stage=stage
                local ink=stage=='objective' and OBJECTIVE or stage=='warning' and WARNING or IMPACT
                for _,segment in ipairs(g.segments) do segment:set_text_color(table.unpack(ink)) end
            end
            g.star=y3.point.create(c.x,c.y,g.z+height)
            draw(g)
        end)
    end
    function api.refresh()
        if next(groups)==nil then return end
        y3.player.with_local(function()for _,g in pairs(groups) do draw(g) end end)
    end
    function api.remove(c)
        y3.player.with_local(function()
            local g=groups[c]
            if g then
                g.root:set_visible(false)
                for _,s in ipairs(g.segments) do s:remove() end
                g.root:remove()
                groups[c]=nil
            end
        end)
    end
    function api.inspect(c)
        local g=groups[c]
        if g then return {visible=g.visible,stage=g.stage,cx=g.cx,cy=g.cy,rx=g.rx,ry=g.ry} end
    end
    return api
end
return View
