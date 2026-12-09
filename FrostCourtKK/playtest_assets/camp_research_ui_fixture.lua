-- Simulate four native camp screens, with one synchronized account mutation per owner click.
local Menu=require 'mifa_meta_view'
return function(players,session,round_state,record)
    local Widget={}
    local function noop() end
    for _,method in ipairs({'set_font_size','set_text_alignment','set_text_color','set_anchor','set_ui_size',
        'set_intercepts_operations','set_widget_relative_scale','set_image','set_show_room_background_color'}) do Widget[method]=noop end
    function Widget:create_child()
        local w=setmetatable({},{__index=Widget})
        w.handle=w
        return w
    end
    function Widget:set_visible(v) self.visible=v end
    function Widget:is_visible() return self.visible end
    function Widget:set_button_enable(v) self.enabled=v end
    function Widget:set_text(t) self.text=t end
    function Widget:set_absolute_pos(x,y) self.x,self.y=x,y end
    function Widget:get_absolute_x() return self.x end
    function Widget:get_absolute_y() return self.y end
    function Widget:add_local_event(_,fn) self.click=fn end
    local viewer,views,receivers,packets=1,{},{},{}
    y3.ui={get_ui=function() return Widget end,get_window_width=function() return 1600 end,get_window_height=function() return 900 end}
    GameAPI={get_ui_resolution_y=function() return 900 end}
    y3.player.with_local=function(fn) fn(players[viewer]) end
    y3.sync={
        onSync=function(_,fn) receivers[viewer]=fn end,
        send=function(_,packet)
            packets[viewer]=packet
            receivers[viewer](packet,players[viewer])
        end,
    }
    local function screen(id)
        viewer=id
        views[id].show(players[id],round_state())
        return views[id].inspect()
    end
    local function click(id,name)
        local b=screen(id).buttons[name]
        assert(b.visible and b.enabled,name)
        b.handle.click(players[id])
    end
    for id=1,4 do
        viewer=id
        views[id]=Menu.new({snapshot=round_state,meta_snapshot=session.snapshot,meta_request=session.request,record=record})
    end
    return screen,click,receivers,packets
end
