-- The dead hero keeps its combat identity and build. A separate native unit carries
-- movement and pickups until that life is restored or the seat leaves.
local Ghost={}
local Trace=require 'mifa_event_trace'

function Ghost.new(world,combat)
    local api={}
    local ended,reason=false,nil
    local local_ui={}
    local function clear_ui()
        y3.player.with_local(function()
            for _,w in ipairs(local_ui) do w:remove() end
            local_ui={}
        end)
    end
    local function message(seat,defeat)
        y3.player.with_local(function(viewer)
            if seat and viewer:get_id()~=seat then return end
            for _,w in ipairs(local_ui) do w:remove() end
            local_ui={}
            local hud=y3.ui.get_ui(viewer,'GameHUD')
            local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
            local scale=height/GameAPI.get_ui_resolution_y()
            local y=defeat and height*.66 or height-182*scale
            local function label(str,size,offset,color)
                local w=hud:create_child('TextLabel')
                w:set_anchor(0.5,0.5)
                w:set_ui_size(650,60)
                w:set_font_size(size)
                w:set_text_alignment('中','中')
                w:set_text_color(color[1],color[2],color[3])
                w:set_text(str)
                w:set_intercepts_operations(false)
                w:set_absolute_pos(width*.5,y+offset*scale)
                local_ui[#local_ui+1]=w
            end
            if defeat then
                label('队伍团灭',40,8,{255,218,186})
                label('所有巡灯者已倒下。在聊天框输入 mifa reset 可重新开始。',22,-34,{248,245,229})
            else
                label('幽影可移动和拾取灵屑。',23,0,{180,249,248})
            end
        end)
    end
    function api.unit(seat)
        local h=combat.hero(seat)
        return h and h.ghost_unit
    end
    function api.enter(h)
        if ended or h.departed or h.ghost_unit or not h.death_recorded then return end
        local body=h.unit
        local pos=body:get_point()
        local avatar=assert(y3.unit.create_unit(h.player,body:get_key(),pos,body:get_facing()),'unable to create ghost')
        h.ghost,h.ghost_unit=true,avatar
        avatar:set_name(('P%d · 幽影'):format(h.id))
        avatar:set_name_show_type('单位名')
        avatar:set_blood_bar_type(65537)
        avatar:set_attr('移动速度',body:get_attr('移动速度'))
        avatar:set_alert_range(0)
        for _,flag in ipairs({'禁止普攻','禁止施法','无敌','无法被攻击','AI无视','无法被技能指示器锁定','无法被筛选器选中','无视动态碰撞'}) do
            avatar:add_state(flag)
        end
        y3.game.set_object_color(avatar,115,193,248,70,.56)
        if arg.lua_mifa_ghost_outline_probe=='yes' then
            avatar:set_outlined_color(112,229,255)
            require('mifa_ghost_outline_probe').defer(world,h,avatar)
        end
        if world.on_control_unit then world.on_control_unit(h,avatar) end
        if h.player:get_id()==h.id then message(h.id,false) end
        world.record('GHOST_ENTER',('player=%d life=%d body=%d avatar=%d x=%.2f y=%.2f cause=%s source=%d deaths=%d')
            :format(h.id,h.life,body:get_id(),avatar:get_id(),pos:get_x(),pos:get_y(),h.last_kind or 'native',h.last_source or 0,h.deaths))
    end
    function api.release(h,why)
        local avatar=h and h.ghost_unit
        if not avatar then return end
        h.ghost_unit=nil
        if avatar:is_exist() then avatar:remove() end
        if why=='revived' and world.on_control_unit then world.on_control_unit(h,h.unit) end
        y3.player.with_local(function(viewer)
            if viewer:get_id()==h.id and not ended then
                for _,w in ipairs(local_ui) do w:remove() end
                local_ui={}
            end
        end)
        world.record('GHOST_EXIT',('player=%d life=%d reason=%s'):format(h.id,h.life,why))
    end
    function api.state()
        local living,ghosts,left,seats=0,0,0,0
        for id=1,4 do
            local h=combat.hero(id)
            if h then
                seats=seats+1
                if h.departed or not h.player:is_alive() then left=left+1
                elseif h.ghost_unit then ghosts=ghosts+1
                elseif combat.alive(h) then living=living+1 end
            end
        end
        return {ended=ended,reason=reason,living=living,ghosts=ghosts,left=left,seats=seats}
    end
    function api.all_down()
        local s=api.state()
        return s.seats>0 and s.left+s.ghosts==s.seats
    end
    function api.finish_if_down()
        if ended or not api.all_down() then return false end
        ended,reason=true,'all_down'
        local s=api.state()
        world.record('PARTY_DEFEAT',('living=%d ghosts=%d left=%d seats=%d reason=%s')
            :format(s.living,s.ghosts,s.left,s.seats,reason)..Trace.fields(world,'party.defeat'))
        if world.on_defeat then world.on_defeat('party.defeat') end
        if not world.managed_round then message(nil,true) end
        return true
    end
    function api.ended() return ended end
    function api.reset()
        for id=1,4 do api.release(combat.hero(id),'reset') end
        clear_ui()
        ended,reason=false,nil
    end
    return api
end
return Ghost
