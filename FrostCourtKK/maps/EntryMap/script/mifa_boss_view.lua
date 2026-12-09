local View={}
local names={'一','二','三'}
local tints={{210,113,80},{237,143,66},{231,76,94}}
local SQUARE,TRACK=11.7,428

local function label(parent,size,width,color)
    local ui=parent:create_child('TextLabel')
    ui:set_anchor(.5,.5)
    ui:set_ui_size(width,44)
    ui:set_font_size(size)
    ui:set_text_alignment('中','中')
    ui:set_text_color(table.unpack(color))
    ui:set_intercepts_operations(false)
    return ui
end
local function rect(parent,color)
    local ui=label(parent,24,40,color)
    ui:set_text('■')
    return ui
end
local function place(w,x,y,width,height,scale)
    w:set_widget_relative_scale(width/SQUARE,height/SQUARE)
    w:set_absolute_pos(x,y+.30*height*scale)
end

function View.new(world)
    local api,ui,caption={},nil,''
    local last={}
    function api.inspect()
        local ratio=0
        if ui and ui.fill:is_visible() then ratio=ui.fill:get_relative_scale_x()/ui.track:get_relative_scale_x() end
        return {visible=ui and ui.title:is_visible() or false,phase=last.phase or 0,ratio=ratio,
            hp=last.hp or 0,max_hp=last.max_hp or 0,caption=caption}
    end
    function api.update(phase,hp,max_hp,transition,defeated,returning,name)
        y3.player.with_local(function(player)
            local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
            if width<=0 or height<=0 then return end
            if last.phase==phase and last.hp==hp and last.max_hp==max_hp and last.transition==transition and
                last.defeated==defeated and last.returning==returning and last.width==width and last.height==height then return end
            if not ui then
                local p=y3.ui.get_ui(player,'GameHUD')
                ui={panel=rect(p,{23,28,30}),track=rect(p,{72,64,63}),fill=rect(p,tints[phase]),
                    first=rect(p,{235,202,168}),second=rect(p,{235,202,168}),
                    title=label(p,23,375,{253,233,212}),number=label(p,21,163,{240,223,201})}
            end
            local scale=height/GameAPI.get_ui_resolution_y()
            local cx,cy=width*.5,height-99*scale
            local ratio=math.max(0,math.min(1,hp/max_hp))
            local left=cx-TRACK*.5*scale
            local resized=last.width~=width or last.height~=height or last.scale~=scale
            if resized then
                place(ui.panel,cx,cy+4*scale,TRACK+34,62,scale)
                place(ui.track,cx,cy-13*scale,TRACK,10,scale)
                place(ui.first,left+TRACK*.7*scale,cy-13*scale,2,14,scale)
                place(ui.second,left+TRACK*.35*scale,cy-13*scale,2,14,scale)
                ui.title:set_absolute_pos(cx-69*scale,cy+12*scale)
                ui.number:set_absolute_pos(cx+145*scale,cy+11*scale)
            end
            if last.fill_shown~=(ratio>0) then ui.fill:set_visible(ratio>0);last.fill_shown=ratio>0 end
            if ratio>0 then
                if last.fill_phase~=phase then ui.fill:set_text_color(table.unpack(tints[phase]));last.fill_phase=phase end
                if resized or last.ratio~=ratio then
                    place(ui.fill,left+TRACK*ratio*.5*scale,cy-13*scale,TRACK*ratio,10,scale)
                end
            end
            local title=(name or '囊腹吞母')..'　·　'..(defeated and '已击败' or ('阶段'..names[phase]..
                (returning and '　即将回场' or transition and '　转换中' or '')))
            if caption~=title then ui.title:set_text(title);caption=title end
            local number=('%d / %d'):format(math.ceil(hp),math.ceil(max_hp))
            if last.number~=number then ui.number:set_text(number);last.number=number end
            local milestone=not last.phase or last.phase~=phase or last.defeated~=defeated or
                last.transition~=transition or last.returning~=returning
            last.phase,last.hp,last.max_hp,last.ratio=phase,hp,max_hp,ratio
            last.transition,last.defeated,last.returning=transition,defeated,returning
            last.width,last.height,last.scale=width,height,scale
            if milestone then
                local s=api.inspect()
                world.record('BOSS_VIEW',('seat=%d phase=%d hp=%.2f max_hp=%d visible=%d ratio=%.5f transition=%d defeated=%d returning=%d')
                    :format(player:get_id(),phase,hp,max_hp,s.visible and 1 or 0,s.ratio,transition and 1 or 0,
                        defeated and 1 or 0,returning and 1 or 0))
            end
        end)
    end
    function api.clear()
        y3.player.with_local(function()
            if ui then for _,w in pairs(ui) do w:remove() end end
            ui,caption,last=nil,'',{}
        end)
    end
    return api
end
return View
