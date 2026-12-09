-- Each local spectator sees the same nine ground points through their own camera.
local View={}
local FALL={136,180,231}
local STRIKE={255,199,103}
local POINT={236,249,226}
local function widget(g,color)
    local w=g.root:create_child('TextLabel')
    w:set_anchor(.5,.5);w:set_ui_size(72,72);w:set_font_size(24);w:set_text_alignment('中','中')
    w:set_text('■');w:set_intercepts_operations(false);w:set_text_color(table.unpack(color))
    g.widgets[#g.widgets+1]=w
    return w
end
local function project(p)
    local xy=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
    return xy:get_x(),xy:get_y()
end
local function line(w,x,y,tx,ty,thick,scale)
    local dx,dy=tx-x,ty-y
    local a=math.atan(dy,dx)
    local bias=.30*thick*scale
    w:set_widget_relative_rotation(-math.deg(a))
    w:set_widget_relative_scale(math.max(1,math.sqrt(dx*dx+dy*dy)/scale)/11.7,thick/11.7)
    w:set_absolute_pos((x+tx)/2-math.sin(a)*bias,(y+ty)/2+math.cos(a)*bias)
end
local function create(player,c)
    local root=y3.ui.get_ui(player,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5);root:set_visible(false);root:set_intercepts_operations(false);root:set_z_order(42)
    local g={root=root,widgets={},markers={},cast=c}
    for row,r in ipairs(c.rows) do
        for lane,p in ipairs(r.points) do
            local mark={p=p,ground=y3.point.create(p.x,p.y,c.z+6),row=row,lane=lane,due=r.due,
                bed=widget(g,FALL),shaft=widget(g,FALL),left=widget(g,POINT),right=widget(g,POINT)}
            g.markers[#g.markers+1]=mark
        end
    end
    return g
end
local function draw(g)
    local c=g.cast
    local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=height/GameAPI.get_ui_resolution_y()
    if width<=0 or scale<=0 then return end
    local x0,y0=project(g.markers[1].ground)
    if g.x==x0 and g.y==y0 and g.age==c.age and g.width==width and g.height==height and g.scale==scale then return end
    if g.width~=width or g.height~=height or g.scale~=scale then
        g.root:set_ui_size(width/scale,height/scale);g.root:set_absolute_pos(width/2,height/2)
    end
    g.x,g.y,g.age,g.width,g.height,g.scale=x0,y0,c.age,width,height,scale
    g.points={}
    local visible=false
    for _,m in ipairs(g.markers) do
        local remain=m.due-c.age
        local stage=remain>0 and 'fall' or remain>=-3 and 'impact' or 'gone'
        if m.stage~=stage then
            for _,w in ipairs({m.bed,m.shaft,m.left,m.right}) do w:set_visible(stage~='gone') end
            local color=stage=='impact' and STRIKE or FALL
            m.shaft:set_text_color(table.unpack(color));m.bed:set_text_color(table.unpack(color));m.stage=stage
        end
        if stage~='gone' then
            local bx,by=project(m.ground)
            local z=c.z+c.rows[m.row].height
            local tx,ty=project(y3.point.create(m.p.x,m.p.y,z))
            local hx,hy=project(y3.point.create(m.p.x,m.p.y,z+57))
            local dx,dy=hx-tx,hy-ty
            local length=math.max(1,math.sqrt(dx*dx+dy*dy));local ux,uy=dx/length,dy/length
            line(m.bed,bx-6*scale,by,bx+6*scale,by,3.5,scale)
            line(m.shaft,tx,ty,hx,hy,stage=='impact' and 5 or 3.5,scale)
            local arm=7*scale
            line(m.left,tx,ty,tx+(ux*1.1-uy*.7)*arm,ty+(uy*1.1+ux*.7)*arm,3,scale)
            line(m.right,tx,ty,tx+(ux*1.1+uy*.7)*arm,ty+(uy*1.1-ux*.7)*arm,3,scale)
            if bx>=0 and bx<=width and math.max(by,hy)>=0 and math.min(by,hy)<=height then visible=true end
            g.points[#g.points+1]={m.row,m.lane,stage,bx,by,tx,ty,hx,hy}
        end
    end
    if g.visible~=visible then g.root:set_visible(visible);g.visible=visible end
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
    function api.inspect(c)
        local g=groups[c]
        if g then return {visible=g.visible,points=g.points} end
    end
    function api.remove(c)
        y3.player.with_local(function()
            local g=groups[c]
            if g then
                g.root:set_visible(false);for _,w in ipairs(g.widgets) do w:remove() end
                g.root:remove();groups[c]=nil
            end
        end)
    end
    return api
end
return View
