-- Status markers follow the native unit. Their lifetime is owned by the battle clock.
local View={}
local fire={body=100237,shot=100500,scale=.54}
local ice={body=100511,shot=100855,scale=.60}
local ash={body=100412,shot=100412,scale=.48}
local icons=require 'mifa_spell_icons'

local function style(snapshot)
    if not snapshot then return end
    if snapshot.recipe=='RX_04' or snapshot.reaction=='RX_04' then return ash end
    local first=snapshot.element1 or (snapshot.elements and snapshot.elements[1])
    if first=='EL_1' then return fire elseif first=='EL_4' then return ice end
end

function View.new(world)
    local api={}
    local marks,tails={},{}
    local paused=false
    local function particle(id,target,scale)
        local effect=y3.particle.create{type=id,target=target,scale=scale,
            follow_scale=false,immediate=true,time=-1,height=22}
        if paused then effect:set_animation_speed(0) end
        return effect
    end
    function api.projectile_type(snapshot,default)
        local s=style(snapshot)
        return s and s.shot or default
    end
    function api.impact_type(snapshot,default)
        local s=style(snapshot)
        return s and s.body or default
    end
    function api.layer(snapshot,point)
        local s=style(snapshot)
        if s then return particle(s.body,point,s.scale) end
    end
    local function clear_mark(id)
        local m=marks[id]
        if not m then return end
        for _,fx in pairs(m.fx) do fx:remove() end
        for _,w in ipairs(m.widgets or {}) do w:remove() end
        marks[id]=nil
    end
    local function handle(m,key,wanted,s)
        if wanted and not m.fx[key] then
            m.fx[key]=particle(s.body,m.target.unit,s.scale)
        elseif not wanted and m.fx[key] then
            m.fx[key]:remove();m.fx[key]=nil
        end
    end
    function api.state(target,summary)
        local burn,cold=#summary.burns>0,#summary.slows>0
        if not burn and not cold then clear_mark(target.id);return end
        local m=marks[target.id] or {target=target,fx={}}
        marks[target.id]=m
        handle(m,'burn',burn,fire)
        handle(m,'frost',cold,ice)
        m.text=burn and (cold and '灼烧 · 减速' or '灼烧') or '减速'
        m.color=burn and (cold and {255,230,211} or {255,188,105}) or {165,233,255}
    end
    function api.knock(target,result)
        local m=marks[target.id] or {target=target,fx={}}
        marks[target.id]=m
        m.notice=result.reason=='boss_immune' and '霜烬 · 免疫击退' or
            (result.reason=='clear' and '霜烬 · 击退' or '霜烬 · 受阻')
        m.notice_until=world.tick()+12
    end
    function api.attune(hero,option)
        if not hero or not hero.unit:is_exist() then return end
        local s=option=='EL_1' and fire or ice
        tails[#tails+1]={fx=particle(s.body,hero.unit,s.scale*1.55),expires=world.tick()+13}
    end
    local function make_widgets(m,viewer)
        local hud=y3.ui.get_ui(viewer,'GameHUD')
        m.widgets={}
        local function widget(kind,w,h)
            local node=hud:create_child(kind)
            node:set_anchor(.5,.5);node:set_ui_size(w,h)
            node:set_intercepts_operations(false)
            m.widgets[#m.widgets+1]=node
            return node
        end
        m.shadow=widget('TextLabel',216,40)
        m.label=widget('TextLabel',216,40)
        for _,w in ipairs({m.shadow,m.label}) do
            w:set_font_size(22);w:set_text_alignment('中','中')
        end
        m.shadow:set_text_color(20,26,33)
        m.fire_icon=widget('Image',28,28);m.fire_icon:set_image(icons.EL_1)
        m.frost_icon=widget('Image',28,28);m.frost_icon:set_image(icons.EL_4)
    end
    function api.step(tick)
        for i=#tails,1,-1 do
            if tick>=tails[i].expires then tails[i].fx:remove();table.remove(tails,i) end
        end
        if not next(marks) then return end
        y3.player.with_local(function(viewer)
            local height,width=y3.ui.get_window_height(),y3.ui.get_window_width()
            local scale=height/GameAPI.get_ui_resolution_y()
            for _,m in pairs(marks) do
                local unit=m.target.unit
                if unit:is_exist() then
                    local camera=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(unit:get_point().handle))
                    local x,y=camera:get_x(),camera:get_y()+139*scale
                    local visible=x>=0 and x<=width and y>=0 and y<height
                    if visible and not m.label then
                        make_widgets(m,viewer)
                    end
                    if m.label then
                        m.label:set_visible(visible)
                        m.shadow:set_visible(visible)
                        m.fire_icon:set_visible(visible and m.fx.burn~=nil)
                        m.frost_icon:set_visible(visible and m.fx.frost~=nil)
                        if visible then
                            local text=(m.notice_until or 0)>tick and m.notice or m.text
                            if m.displayed~=text then
                                m.label:set_text(text)
                                m.shadow:set_text(text)
                                m.label:set_text_color(table.unpack(m.color))
                                m.displayed=text
                            end
                            local badges=(m.fx.burn and 30 or 0)+(m.fx.frost and 30 or 0)
                            local middle=x+badges*scale/2
                            m.shadow:set_absolute_pos(middle+2*scale,y-2*scale)
                            m.label:set_absolute_pos(middle,y)
                            local first=x-(badges+utf8.len(text)*20)*scale/2+14*scale
                            if m.fx.burn then m.fire_icon:set_absolute_pos(first,y);first=first+30*scale end
                            if m.fx.frost then m.frost_icon:set_absolute_pos(first,y) end
                        end
                    end
                end
            end
        end)
    end
    function api.set_paused(value)
        paused=value
        for _,m in pairs(marks) do
            for _,fx in pairs(m.fx) do fx:set_animation_speed(value and 0 or 1) end
        end
        for _,t in ipairs(tails) do t.fx:set_animation_speed(value and 0 or 1) end
    end
    function api.reset()
        for id in pairs(marks) do clear_mark(id) end
        for _,t in ipairs(tails) do t.fx:remove() end
        tails={};paused=false
    end
    function api.inspect(actor)
        local m=actor and marks[actor.id]
        local count=0
        for _ in pairs(marks) do count=count+1 end
        return {targets=count,tails=#tails,paused=paused,burn=m and m.fx.burn~=nil or false,
            frost=m and m.fx.frost~=nil or false,caption=m and m.displayed or ''}
    end
    return api
end
return View
