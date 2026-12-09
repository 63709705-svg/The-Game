-- Project the sampled polyline into each seat's camera. No UI state enters the simulation.
local View={}
local BED={167,123,92}
local CRYSTAL={226,183,210}
local function glyph(g,color)
    local w=g.root:create_child('TextLabel')
    w:set_anchor(.5,.5);w:set_ui_size(72,72);w:set_font_size(24);w:set_text_alignment('中','中')
    w:set_text('■');w:set_text_color(table.unpack(color));w:set_intercepts_operations(false)
    g.widgets[#g.widgets+1]=w
    return w
end
local function create(player,c)
    local root=y3.ui.get_ui(player,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5);root:set_intercepts_operations(false);root:set_z_order(41);root:set_visible(false)
    return {root=root,cast=c,z=c.source.unit:get_point():get_z()+6,lines={},stones={},widgets={},next_stone=0}
end
local function project(p)
    local xy=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
    return xy:get_x(),xy:get_y()
end
local function append(g)
    for i=#g.lines+1,#g.cast.segments do
        local s=g.cast.segments[i]
        local len=math.sqrt(s.length2)
        g.lines[i]={w=glyph(g,BED),a=y3.point.create(s.x,s.y,g.z),b=y3.point.create(s.tx,s.ty,g.z)}
        while g.next_stone<=len do
            local k=g.next_stone/len
            g.stones[#g.stones+1]={w=glyph(g,CRYSTAL),p=y3.point.create(s.x+k*s.dx,s.y+k*s.dy,g.z+6)}
            g.next_stone=g.next_stone+36
        end
        g.next_stone=g.next_stone-len
    end
end
local function shape(w,x,y,width,height,a,scale)
    local bias=.30*height
    w:set_widget_relative_rotation(-math.deg(a))
    w:set_widget_relative_scale(width/(11.7*scale),height/(11.7*scale))
    w:set_absolute_pos(x-math.sin(a)*bias,y+math.cos(a)*bias)
end
local function draw(g)
    local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=height/GameAPI.get_ui_resolution_y()
    if width<=0 or scale<=0 then return end
    local count=#g.cast.segments
    local previous=#g.lines
    if count~=previous then append(g) end
    local ax,ay=project(g.lines[1].a)
    local bx,by=project(g.lines[count].b)
    if g.width==width and g.height==height and g.scale==scale and g.ax==ax and g.ay==ay
        and g.bx==bx and g.by==by and count==previous then return end
    if g.width~=width or g.height~=height or g.scale~=scale then
        g.root:set_ui_size(width/scale,height/scale);g.root:set_absolute_pos(width/2,height/2)
    end
    g.width,g.height,g.scale,g.ax,g.ay,g.bx,g.by=width,height,scale,ax,ay,bx,by
    local minx,miny,maxx,maxy=ax,ay,ax,ay
    g.projected={}
    for _,s in ipairs(g.lines) do
        local x,y=project(s.a)
        local tx,ty=project(s.b)
        local dx,dy=tx-x,ty-y
        g.projected[#g.projected+1]={x,y,tx,ty}
        shape(s.w,(x+tx)/2,(y+ty)/2,math.sqrt(dx*dx+dy*dy)+2*scale,9*scale,math.atan(dy,dx),scale)
        minx,miny,maxx,maxy=math.min(minx,x,tx),math.min(miny,y,ty),math.max(maxx,x,tx),math.max(maxy,y,ty)
    end
    for i,s in ipairs(g.stones) do
        local x,y=project(s.p)
        shape(s.w,x,y,9*scale,12*scale,math.rad(i%2==1 and 56 or 35),scale)
    end
    local visible=minx<width and miny<height and maxx>=0 and maxy>=0
    if visible~=g.visible then g.root:set_visible(visible);g.visible=visible end
end
function View.new()
    local api,groups={},{}
    function api.track(c)
        y3.player.with_local(function(player)
            local g=groups[c]
            if not g then g=create(player,c);groups[c]=g end
            draw(g)
        end)
    end
    function api.refresh()
        if next(groups) then y3.player.with_local(function()for _,g in pairs(groups) do draw(g) end end) end
    end
    function api.remove(c)
        y3.player.with_local(function()
            local g=groups[c]
            if g then
                g.root:set_visible(false)
                for _,w in ipairs(g.widgets) do w:remove() end
                g.root:remove();groups[c]=nil
            end
        end)
    end
    function api.inspect(c)
        local g=groups[c]
        if g then return {visible=g.visible,ax=g.ax,ay=g.ay,bx=g.bx,by=g.by,stones=#g.stones,segments=g.projected} end
    end
    return api
end
return View
