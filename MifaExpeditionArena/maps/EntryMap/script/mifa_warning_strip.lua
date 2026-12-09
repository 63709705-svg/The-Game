-- Draw a native, uniformly white texture between two projected ground points.
local Strip={}
function Strip.project(world,x,y)
    local p=world.point(x,y)
    local screen=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
    return screen:get_x(),screen:get_y()
end
function Strip.create(parent,r,g,b)
    local w=parent:create_child('Image')
    w:set_anchor(.5,.5)
    w:set_image(106329)
    w:set_image_color(r,g,b,255)
    w:set_intercepts_operations(false)
    return w
end
function Strip.line(s,index,a,b,c,d,scale,thickness)
    local last=s.last_lines[index]
    if last and last[1]==a and last[2]==b and last[3]==c and last[4]==d and last[5]==scale then return end
    if not last then last={};s.last_lines[index]=last end
    last[1],last[2],last[3],last[4],last[5]=a,b,c,d,scale
    local dx,dy=c-a,d-b
    local x,y=(a+c)/2,(b+d)/2
    local len=math.sqrt(dx*dx+dy*dy)/scale
    local angle=-math.deg(math.atan(dy,dx))
    local back=s.group_ui.edge_backs[index]
    if back then
        back:set_absolute_pos(x,y)
        back:set_ui_size(len,thickness+4)
        back:set_widget_relative_rotation(angle)
    end
    local w=s.edges[index]
    w:set_absolute_pos(x,y)
    w:set_ui_size(len,thickness)
    w:set_widget_relative_rotation(angle)
end
return Strip
