-- Local billboard over the native fire effect. Seat colors are on the chest and never affect combat.
local View={}
local FIRE={255,138,67}
local DARK={82,46,51}
local EYE={255,245,193}
local seats={{98,200,255},{122,241,162},{247,196,103},{223,155,255}}
-- x/y offsets, width, height, rotation and palette. Dimensions are fractions of half-body width.
local pieces={
    {-.58,.76,.25,.78,-26,FIRE},{.58,.76,.25,.78,26,FIRE},
    {-.50,-.80,.40,.32,8,DARK},{.50,-.80,.40,.32,-8,DARK},
    {0,.04,1.95,1.50,0,DARK},{0,.08,1.60,1.20,0,FIRE},
    {-.40,.21,.25,.25,0,EYE},{.40,.21,.25,.25,0,EYE},{0,-.35,.53,.19,0},
}
local function group(player,f)
    local root=y3.ui.get_ui(player,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5);root:set_intercepts_operations(false);root:set_z_order(42);root:set_visible(false)
    local parts={}
    for i,v in ipairs(pieces) do
        local w=root:create_child('TextLabel')
        w:set_anchor(.5,.5);w:set_ui_size(72,72);w:set_font_size(24);w:set_text_alignment('中','中')
        w:set_text('■');w:set_text_color(table.unpack(v[6] or seats[f.source.id]))
        w:set_intercepts_operations(false);w:set_widget_relative_rotation(v[5]);parts[i]=w
    end
    return {root=root,parts=parts,visible=false}
end
local function project(x,y,z)
    local p=y3.point.create(x,y,z)
    local s=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
    return s:get_x(),s:get_y()
end
function View.new()
    local api,groups={},{}
    function api.show(f)
        y3.player.with_local(function(player)
            local g=groups[f]
            if not g then g=group(player,f);groups[f]=g end
            local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
            local scale=height/GameAPI.get_ui_resolution_y()
            if width<=0 or scale<=0 then g.visible=false;g.root:set_visible(false);return end
            local z=f.source.unit:get_point():get_z()+57+3*math.sin(f.age*math.pi/8)
            local x,y=project(f.x,f.y,z)
            local sx,sy=project(f.x+30,f.y,z)
            local size=math.max(7*scale,math.sqrt((sx-x)^2+(sy-y)^2))
            if g.x==x and g.y==y and g.width==width and g.height==height and g.scale==scale and g.size==size then return end
            if g.width~=width or g.height~=height or g.scale~=scale then
                g.root:set_ui_size(width/scale,height/scale);g.root:set_absolute_pos(width/2,height/2)
            end
            g.x,g.y,g.width,g.height,g.scale,g.size=x,y,width,height,scale,size
            local visible=x+size>=0 and x-size<=width and y+2*size>=0 and y-2*size<=height
            if visible then
                for i,v in ipairs(pieces) do
                    local a=math.rad(-v[5])
                    local bias=.30*size*v[4]
                    g.parts[i]:set_absolute_pos(x+v[1]*size-math.sin(a)*bias,y+v[2]*size+math.cos(a)*bias)
                    g.parts[i]:set_widget_relative_scale(v[3]*size/(11.7*scale),v[4]*size/(11.7*scale))
                end
            end
            if g.visible~=visible then g.visible=visible;g.root:set_visible(visible) end
        end)
    end
    function api.hide(f)
        y3.player.with_local(function()
            local g=groups[f]
            if not g then return end
            for _,p in ipairs(g.parts) do p:remove() end
            g.root:remove();groups[f]=nil
        end)
    end
    function api.inspect(f)
        local g=groups[f]
        if g then return {visible=g.visible and g.root:is_visible(),x=g.x,y=g.y,size=g.size,width=g.width,height=g.height} end
    end
    return api
end
return View
