local viewport={width=1200,height=800,zoom=1,pan=0}
local widgets={}
local function point(x,y,z)
    local p={x=x,y=y,z=z}
    function p:get_x()return self.x end
    function p:get_y()return self.y end
    function p:get_z()return self.z end
    p.handle=p
    return p
end
local function widget(kind)
    local node={kind=kind,shown=true}
    widgets[#widgets+1]=node
    function node:create_child(k)return widget(k)end
    function node:set_visible(v)self.shown=v end
    function node:is_visible()return self.shown end
    function node:remove()assert(not self.removed);self.removed=true end
    return setmetatable(node,{__index=function(_,k)
        if k=='removed' then return false end
        return function()end
    end})
end
local viewer={get_id=function()return 2 end}
local hud=widget('hud')
y3={player={with_local=function(cb)cb(viewer)end},point={get_by_handle=function(p)return p end,create=point},
    ui={get_ui=function()return hud end,get_window_width=function()return viewport.width end,get_window_height=function()return viewport.height end}}
GameAPI={get_ui_resolution_y=function()return 1080 end,api_world_pos_to_camera_pos_2d=function(p)
    return point(viewport.pan+p.x*viewport.zoom,p.y*viewport.zoom+p.z*.5,0)
end}
local function actor(id,x,y)
    local pos=point(x,y,0)
    return {id=id,unit={is_exist=function()return true end,get_point=function()return pos end}}
end
local view=require('mifa_beam_view').new()
local one={id=31,source=actor(1,200,300),target=actor(20,500,400)}
local two={id=35,source=actor(2,210,300),target=one.target}
view.track(one)
local g=view.inspect(1)
assert(g.viewer==2 and g.x==200 and g.y==321 and g.tx==500 and g.ty==421 and g.visible and #widgets==7)
view.track(one);assert(#widgets==7)
view.track(two);assert(#widgets==13)
viewport.zoom=1.25;viewport.pan=40;view.refresh()
g=view.inspect(1);assert(g.x==290 and g.tx==665 and g.ty==521 and g.visible and #widgets==13)
viewport.pan=-2700;view.refresh();assert(not view.inspect(1).visible and not view.inspect(2).visible)
viewport.pan=0;view.refresh();assert(view.inspect(1).visible and view.inspect(2).visible)
view.remove(one);assert(not view.inspect(1) and view.inspect(2))
view.remove(two);assert(not view.inspect(2))
for i=2,#widgets do assert(widgets[i].removed) end
print('PASS two independent owner overlays; fixed actors track pan and zoom; offscreen hide/on-screen return; zero controls after lock removal.')
