local baseline=dofile('验收记录/T15_首局选卡与回营复查_20261203/回营标识/原标识.lua')
local current=require 'mifa_feedback'
local function replay(module,seat)
    local widgets,history,heroes={},{},{}
    local owner={get_id=function() return seat end}
    local window={x=1280,y=720,design=1080}
    local function point(x,y)
        local p={get_x=function() return x end,get_y=function() return y end}
        p.handle=p
        function p:get_point_offset_vector(angle,dist)
            return point(x+dist*math.cos(math.rad(angle)),y+dist*math.sin(math.rad(angle)))
        end
        return p
    end
    local function create()
        local w={visible=true,rotation=0}
        function w:set_absolute_pos(x,y) self.x,self.y=x,y end
        function w:set_text(t) self.text=t end
        function w:set_visible(v) self.visible=v end
        function w:remove() assert(not rawget(self,'removed'));self.removed=true end
        function w:is_visible() return self.visible end
        function w:get_absolute_x() return self.x end
        function w:get_absolute_y() return self.y end
        function w:get_relative_rotation() return self.rotation end
        function w:set_widget_relative_rotation(value) self.rotation=value end
        setmetatable(w,{__index=function(_,name)
            assert(name:match('^set_'),name)
            return function() end
        end})
        widgets[#widgets+1]=w
        return w
    end
    y3={player={with_local=function(fn) fn(owner) end},ui={
        get_ui=function() return {create_child=create} end,
        get_window_width=function() return window.x end,get_window_height=function() return window.y end
    },point={get_by_handle=function(p) return p end}}
    GameAPI={get_ui_resolution_y=function() return window.design end,
        api_world_pos_to_camera_pos_2d=function(p) return p end}
    local f=module.new{record=function() end,heroes=function() return heroes end,roster=function() return {1,2,3,4} end}
    local function snapshot()
        local visible={}
        for _,w in ipairs(widgets) do
            if not rawget(w,'removed') and w.visible then
                visible[#visible+1]=('%s/%.4f/%.4f/%.4f'):format(w.text,w.x,w.y,w.rotation)
            end
        end
        table.sort(visible)
        local bound={}
        for id=1,4 do
            local state=f.inspect_seat(id)
            bound[id]=state and (state.unit..'/'..state.caption) or '-'
        end
        history[#history+1]=table.concat(visible,';')..' '..table.concat(bound,',')
    end
    for cycle=1,4 do
        for _,phase in ipairs({'field_end','round_ended'}) do
            heroes={}
            for id=1,4 do
                local uid=cycle*100+(phase=='field_end' and 20 or 40)+id
                local angle=seat*35+id*15
                heroes[id]={id=id,unit={get_id=function() return uid end,
                    get_point=function() return point(320+id*10,200+id*14) end,
                    get_facing=function() return angle end}}
            end
            f.step();snapshot()
            f.set_paused(true);f.step();snapshot()
            f.set_paused(false);f.step();snapshot()
            table.remove(heroes,2);f.step();snapshot()
            window.x,window.y=window.x+8,window.y+8
            f.step();snapshot()
            f.clear(phase);snapshot()
            f.clear('reset');snapshot()
        end
    end
    return table.concat(history,'\n'),#widgets,#history
end
for seat=1,4 do
    local before,created_before,observed=replay(baseline,seat)
    local after,created_after=replay(current,seat)
    assert(before==after)
    assert(created_before==88 and created_after==11)
    print(('seat=%d snapshots=%d old_widgets=%d reused_widgets=%d'):format(seat,observed,created_before,created_after))
end
