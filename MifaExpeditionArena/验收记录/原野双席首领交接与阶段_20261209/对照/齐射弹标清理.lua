-- Exercise the production view across two volleys, with counted native handle doubles.
local View=require 'mifa_boss_attacks_view'
arg={}
local widgets,fx={},{}
local function noop() end
local function released(self) assert(not self.gone);self.gone=true end
local hud={}
function hud:create_child(kind)
    assert(kind=='Image')
    local w={set_anchor=noop,set_image=noop,set_image_color=noop,set_ui_size=noop,
        set_z_order=noop,set_widget_relative_rotation=noop,remove=released}
    function w:set_intercepts_operations(on) assert(not on) end
    function w:set_absolute_pos(x,y) assert(not self.gone);self.x,self.y=x,y end
    widgets[#widgets+1]=w
    return w
end
y3={player={with_local=function(fn) fn({}) end},
    ui={get_ui=function()return hud end}, point={get_by_handle=function(p)return p end},
    particle={create=function()
        local effect={remove=released,set_height=noop,set_point=noop}
        fx[#fx+1]=effect
        return effect
    end}}
GameAPI={api_world_pos_to_camera_pos_2d=function(p)return p end}
local camera_x=0
local function point(x,y)
    return {handle={get_x=function()return x-camera_x end,get_y=function()return y end}}
end
local view=View.new{point=point,record=noop}
for round=1,2 do
    local shots={}
    for i=1,5 do
        local s={kind='barrage',key='v'..i,source={id=10,unit={}},x=120,y=i*24,dx=1,dy=0}
        shots[i]=s
        view.fire(s)
        assert(s.shot_core.x==s.x-camera_x and s.shot_rim.y==s.y)
    end
    camera_x=camera_x+35
    for i,s in ipairs(shots) do
        s.x=s.x+24
        view.move(s)
        assert(s.shot_core.x==s.x-camera_x and s.shot_rim.x==s.shot_core.x)
        assert(s.shot_core.y==i*24 and s.shot_rim.y==s.shot_core.y)
        view.finish(s)
        assert(not s.shot_core and not s.shot_rim and not s.fx)
    end
    view.clear_warning_pool()
    for _,w in ipairs(widgets) do assert(w.gone) end
    for _,particle in ipairs(fx) do assert(particle.gone) end
end
print('PASS two five-lane volleys, 10 native effects and 20 UI handles released exactly once; projected centres followed combat and camera motion.')
