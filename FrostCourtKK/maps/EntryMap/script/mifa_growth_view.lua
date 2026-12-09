-- The progression ledger owns drops and XP. This view only presents its committed changes.
local View = {}
local Build = require 'mifa_spell_build'
local Relics = require 'mifa_relics'
local TRACK_WIDTH, SQUARE_WIDTH = 290, 11.7
local PICKUP_TICKS, PICKUP_FX = 20, 134267932

local function label(viewer, parent, text, size, width, height, rgb)
    local w=parent:create_child('TextLabel')
    w:set_anchor(0.5,0.5)
    w:set_ui_size(width,height)
    w:set_font_size(size)
    w:set_text_alignment('中','中')
    w:set_text_color(rgb[1],rgb[2],rgb[3])
    w:set_text(text)
    GameAPI.set_ui_comp_swallow(viewer.handle,w.handle,false)
    return w
end

local function rect(viewer, parent, width, height, color)
    -- The solid square in this project's HUD font paints 11.7 units at font size 24.
    local w=label(viewer,parent,'■',24,40,40,color)
    w:set_widget_relative_scale(width/SQUARE_WIDTH,height/SQUARE_WIDTH)
    return w
end

-- A free pair has no drop ID, position updates or ledger references. Removing
-- all free pairs at settlement bounds their lifetime to the current battle.
function View.shard_labels(reuse,measure)
    local free={}
    local labels={}
    local made,taken,returned,peak,discarded=0,0,0,0,0
    function labels.acquire(viewer,parent)
        if measure then
            taken=taken+1
            peak=math.max(peak,taken-returned)
        end
        local pair=table.remove(free)
        if pair then
            pair[1]:set_visible(true)
            pair[2]:set_visible(true)
            return pair[1],pair[2],false
        end
        if measure then made=made+1 end
        return label(viewer,parent,'◆',42,64,64,{12,99,110}),
               label(viewer,parent,'◆',28,52,52,{116,255,236}),true
    end
    function labels.release(halo,gem)
        if measure then returned=returned+1 end
        if reuse and #free<32 then
            halo:set_visible(false)
            gem:set_visible(false)
            free[#free+1]={halo,gem}
            return true
        end
        halo:remove()
        gem:remove()
        if measure then discarded=discarded+1 end
        return false
    end
    function labels.clear()
        for _,pair in ipairs(free) do
            pair[1]:remove()
            pair[2]:remove()
        end
        if measure and taken>0 then
            measure(taken,made,returned,peak,discarded+#free)
        end
        free={}
        made,taken,returned,peak,discarded=0,0,0,0,0
    end
    return labels
end

function View.new(ctx)
    local api={}
    local state, hud
    local paused=false
    local audit_pickup_fx=arg.lua_mifa_pickup_fx_audit=='yes'
    local drops, popups={},{}
    local parent
    local idle_labels, next_label_order={},0
    local popup_handles={}
    local idle_limit=16
    local label_counts
    local function new_counts()
        return {acquired=0,created=0,reused=0,returned=0,removed=0,rebind_same=0,rebind_changed=0,peak_idle=0,peak_bound=0,sibling_checks=0,sibling_fallbacks=0}
    end
    if arg.lua_mifa_natural_party=='yes' then label_counts=new_counts() end
    local reuse_shards=arg.lua_mifa_legacy_shard_labels~='yes'
    local measure
    if arg.lua_mifa_full_expeditions=='yes' then
        measure=function(taken,made,returned,peak,destroyed)
            ctx.record('SHARD_LABEL_CLEAR',('mode=%s taken=%d made=%d returned=%d peak=%d destroyed=%d limit=%d')
                :format(reuse_shards and 'reuse' or 'create',taken,made,returned,peak,destroyed,reuse_shards and 32 or 0))
        end
    end
    local shard_labels=View.shard_labels(reuse_shards,measure)

    local function root(viewer)
        if not parent then parent=y3.ui.get_ui(viewer,'GameHUD') end
        return parent
    end
    local hud_label=label
    local popup_clock
    local function set_hud_text(widget,field,text)
        if hud[field]==text then return false end
        widget:set_text(text)
        hud[field]=text
        return true
    end
    if arg.lua_mifa_party_soak=='yes' then
        if arg.lua_mifa_party_warm_sources=='yes' then
            y3.player.with_local(function(viewer)
                if viewer:get_id()==1 then popup_clock=python.debug_ns_timestamp end
            end)
        end
        -- Store the battle round while the HUD is live. Its native controls are destroyed at settlement.
        local rounds={}
        local field_names={'level_text','xp_text','build_text','damage_title','damage_parts_text'}
        local function counter(field)
            local round=state.round
            local fields=rounds[round]
            if not fields then
                fields={}
                for _,name in ipairs(field_names) do fields[name]={init=0,writes=0,skips=0} end
                rounds[round]=fields
            end
            return fields[field]
        end
        hud_label=function(viewer,p,text,size,width,height,rgb,field)
            local w=label(viewer,p,text,size,width,height,rgb)
            local count=counter(field)
            count.init=count.init+1
            return w
        end
        local write_changed=set_hud_text
        set_hud_text=function(widget,field,text)
            local count=counter(field)
            if write_changed(widget,field,text) then count.writes=count.writes+1
            else count.skips=count.skips+1 end
        end
        function api.report_soak_text(cycle)
            local fields=assert(rounds[cycle],'missing completed HUD round '..cycle)
            local parts={('cycle=%d counter_ns=%s'):format(cycle,tostring(python.debug_ns_timestamp()))}
            local writes,skips=0,0
            for _,name in ipairs(field_names) do
                local c=fields[name]
                parts[#parts+1]=('%s_init=%d %s_writes=%d %s_skips=%d'):format(name,c.init,name,c.writes,name,c.skips)
                writes,skips=writes+c.init+c.writes,skips+c.skips
            end
            parts[#parts+1]=('native_writes=%d duplicate_skips=%d'):format(writes,skips)
            ctx.record('PARTY_SOAK_HUD_TEXT',table.concat(parts,' '))
            rounds[cycle]=nil
        end
    end
    local function make_hud(viewer)
        local p=root(viewer)
        return {
            panel=rect(viewer,p,TRACK_WIDTH+54,76,{18,34,41}),
            track=rect(viewer,p,TRACK_WIDTH,10,{74,106,113}),
            fill=rect(viewer,p,TRACK_WIDTH,10,{87,233,225}),
            level=hud_label(viewer,p,'',25,165,40,{238,254,251},'level_text'),
            xp=hud_label(viewer,p,'',23,143,40,{174,234,231},'xp_text'),
        }
    end
    local function paint_move_guide(viewer,width,height)
        if not ctx.needs_move_guide or not hud then return end
        local show=not paused and ctx.needs_move_guide(viewer:get_id())==true
        if show and not hud.move_hint then
            hud.move_back=rect(viewer,root(viewer),442,44,{18,34,41})
            hud.move_hint=label(viewer,root(viewer),'按 WASD 移动，或右键点击地面前往。',22,440,42,{235,248,240})
        end
        if hud.move_hint and hud.move_shown~=show then
            hud.move_shown=show
            hud.move_hint:set_visible(show)
            hud.move_back:set_visible(show)
        end
        if show and (hud.move_width~=width or hud.move_height~=height) then
            local scale=height/GameAPI.get_ui_resolution_y()
            hud.move_back:set_absolute_pos(width/2,132*scale)
            hud.move_hint:set_absolute_pos(width/2,119*scale)
            hud.move_width,hud.move_height=width,height
        end
    end
    function api.refresh_move_guide()
        if not ctx.needs_move_guide or not hud then return end
        y3.player.with_local(function(viewer)
            paint_move_guide(viewer,y3.ui.get_window_width(),y3.ui.get_window_height())
        end)
    end
    local function paint_hud(viewer,width,height)
        if not state or height<=0 or width<=0 then return end
        hud=hud or make_hud(viewer)
        paint_move_guide(viewer,width,height)
        if hud.width==width and hud.height==height and hud.version==state then return end
        local scale=height/GameAPI.get_ui_resolution_y()
        local resized=hud.width~=width or hud.height~=height or hud.scale~=scale
        if ctx.hero_build then
            local build=ctx.hero_build(viewer:get_id())
            if build then
                local names={('术式 %d/%d'):format(#build.slots,build.slot_limit)}
                local tuned=0
                for _,id in ipairs(build.slots) do
                    local name=('%s %d级'):format(Build.name(id),build.spell_levels[id])
                    local elements=build.spell_elements and build.spell_elements[id]
                    if elements and elements[1] then
                        tuned=tuned+1
                        name=name..'·'..Build.name(elements[2] and 'RX_04' or elements[1])
                    end
                    names[#names+1]=name
                end
                if build.companion_armor_owned then names[#names+1]=('同路甲 +%d'):format(build.companion_armor) end
                if build.backwater_armor~=nil then names[#names+1]=('背水甲 +%d'):format(build.backwater_armor) end
                if build.saved_luck_owned then names[#names+1]=('蓄运 %d/%d'):format(build.saved_luck,Relics.cards.RL_006.max_luck) end
                if build.rescue_power_stacks~=nil then names[#names+1]=('援手之力 %d层'):format(build.rescue_power_stacks) end
                if build.common_refine_stacks~=nil then names[#names+1]=('素炼 %d层'):format(build.common_refine_stacks) end
                if build.echo_healing_pct~=nil then names[#names+1]=('履约回响 治疗 +%d%%'):format(build.echo_healing_pct) end
                local still_stacks=build.still_stride_stacks
                if still_stacks~=nil then
                    names[#names+1]=('静候疾行 %d/%d · 移速 +%d%%'):format(still_stacks,Relics.cards.RL_022.max_stacks,build.still_stride_move_pct)
                end
                local still_cast=(build.stationary_cast_speed_pct or 0)>0
                local risk=(build.risk_stride_move_pct or 0)>0
                local shock=(build.shock_stride_move_pct or 0)>0
                if shock then names[#names+1]=('惊步 移速 +%d%%'):format(build.shock_stride_move_pct) end
                if risk then names[#names+1]=('危步 移速 +%d%%'):format(build.risk_stride_move_pct) end
                if still_cast then names[#names+1]=('定息 施法 +%d%%'):format(build.stationary_cast_speed_pct) end
                local span=math.min(width/scale-24,126+138*#build.slots+64*tuned
                    +(build.companion_armor_owned and 132 or 0)+(build.backwater_armor~=nil and 132 or 0)
                    +(still_stacks~=nil and 260 or 0)+(still_cast and 176 or 0)+(risk and 176 or 0)+(shock and 176 or 0)+(build.saved_luck_owned and 138 or 0)
                    +(build.rescue_power_stacks~=nil and 168 or 0)+(build.echo_healing_pct~=nil and 208 or 0)
                    +(build.common_refine_stacks~=nil and 120 or 0))
                local new_build=not hud.build_panel
                if new_build then
                    hud.build_panel=rect(viewer,root(viewer),span,45,{18,34,41})
                    hud.build_line=hud_label(viewer,root(viewer),'',22,span,42,{214,234,231},'build_text')
                elseif hud.build_span~=span then
                    hud.build_line:set_ui_size(span,42)
                    hud.build_panel:set_widget_relative_scale(span/SQUARE_WIDTH,45/SQUARE_WIDTH)
                end
                hud.build_span=span
                set_hud_text(hud.build_line,'build_text',table.concat(names,'　'))
                if resized or new_build then
                    hud.build_panel:set_absolute_pos(width/2,63*scale)
                    hud.build_line:set_absolute_pos(width/2,50*scale)
                end
                if ctx.meta_damage and build.base_damage and build.permanent_percent and build.local_percent then
                    local new_damage=not hud.damage_panel
                    if new_damage then
                        hud.damage_panel=rect(viewer,root(viewer),310,79,{18,34,41})
                        hud.damage_line=hud_label(viewer,root(viewer),'',22,305,37,{238,247,235},'damage_title')
                        hud.damage_parts=hud_label(viewer,root(viewer),'',20,305,37,{177,218,207},'damage_parts_text')
                    end
                    if resized or new_damage then
                        local x=width-180*scale
                        hud.damage_panel:set_absolute_pos(x,height-145*scale)
                        hud.damage_line:set_absolute_pos(x,height-155*scale)
                        hud.damage_parts:set_absolute_pos(x,height-186*scale)
                    end
                    local title=('%s　伤害 %g'):format(Build.name(build.spell_id or 'SP_003'),math.floor(build.damage*100+.5)/100)
                    local parts=('永久锋研 +%g%%　 本局 +%g%%'):format(build.permanent_percent,build.local_percent)
                    set_hud_text(hud.damage_line,'damage_title',title)
                    set_hud_text(hud.damage_parts,'damage_parts_text',parts)
                    hud.damage_text=title..'　'..parts
                end
            end
        end
        local left=52*scale
        local function place(w,x,from_top)
            w:set_absolute_pos(left+x*scale,height-from_top*scale)
        end
        local fraction=math.max(0,math.min(1,state.xp/state.threshold))
        set_hud_text(hud.level,'level_text',('队伍等级 %d'):format(state.level))
        set_hud_text(hud.xp,'xp_text',('经验 %d / %d'):format(state.xp,state.threshold))
        -- The rectangular glyph's ink sits below its UI pivot when stretched vertically.
        -- Keep the label line inside that ink and the entire card below the settings button.
        if resized then
            place(hud.panel,TRACK_WIDTH/2,79)
            place(hud.level,66,87)
            place(hud.xp,TRACK_WIDTH-67,87)
            place(hud.track,TRACK_WIDTH/2,113)
        end
        if hud.fill_shown~=(fraction>0) then hud.fill:set_visible(fraction>0);hud.fill_shown=fraction>0 end
        if fraction>0 then
            if hud.fill_fraction~=fraction then
                hud.fill:set_widget_relative_scale(TRACK_WIDTH*fraction/SQUARE_WIDTH,10/SQUARE_WIDTH)
            end
            -- A hidden bar can outlive a window resize. Restore its position on its first visible refresh.
            if resized or hud.fill_fraction~=fraction then place(hud.fill,TRACK_WIDTH*fraction/2,113) end
        end
        hud.width,hud.height,hud.scale,hud.version,hud.fill_fraction=width,height,scale,state,fraction
    end

    local function project(point,width,height)
        local p=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(point.handle))
        local x,y=p:get_x(),p:get_y()
        if x < -32 or x > width+32 or y < -32 or y > height+32 then return end
        return x,y
    end
    local function release_drop(d)
        if d.halo then
            if d.potion then
                d.halo:remove()
                d.gem:remove()
            else
                shard_labels.release(d.halo,d.gem)
            end
            d.halo,d.gem=nil,nil
        end
    end
    local function paint_drop(viewer,d,width,height,scale,tick)
        local x,y=project(d.point,width,height)
        if not x then
            release_drop(d)
            return
        end
        if not d.halo then
            if d.potion then
                d.halo=label(viewer,root(viewer),'●',26,62,42,{165,32,45})
                d.gem=label(viewer,root(viewer),'+',24,62,42,{255,240,208})
            else
                d.halo,d.gem=shard_labels.acquire(viewer,root(viewer))
            end
        end
        -- The same crystal and rim follow the synchronized drop position.
        local elevation=(13+2*math.sin((tick-d.born)*0.17))*scale
        if d.potion then elevation=elevation+18*scale end
        d.halo:set_absolute_pos(x,y+elevation)
        d.gem:set_absolute_pos(x,y+elevation+scale)
    end
    local function release_pickup_effect(p,reason)
        local effect=p.effect
        local born_handle,born_live=p.born_handle,p.born_live
        if not effect and born_handle==nil then return end
        p.effect,p.born_handle,p.born_live=nil,nil,nil
        -- A choice freezes battle ticks while the native particle lifetime continues.
        local removed,exists
        if effect then removed,exists=effect:remove() end
        if born_handle~=nil then
            local handle=effect and effect:get_handle()
            -- Another wrapper can have retired this generation without a new probe.
            if exists==nil and handle then exists=GameAPI.sfx_is_exist(handle) end
            ctx.record('PICKUP_FX_RETIRE',('player=%d born=%d battle_tick=%d reason=%s native_exists=%d removed=%d born_handle=%d born_live=%d retire_handle=%d')
                :format(p.player_id,p.born,ctx.tick(),reason,exists and 1 or 0,removed and 1 or 0,born_handle,born_live,handle and 1 or 0))
        end
    end
    local function record_popup_span(action,p,started,finished)
        ctx.record('PICKUP_LABEL_NATIVE_SPAN',('action=%s start_ns=%s end_ns=%s amount=%d cycle=%d effect_tick=%d born_tick=%d player=%d')
            :format(action,tostring(started),tostring(finished),p.amount,ctx.round(),ctx.tick(),p.born,p.player_id))
    end
    local function acquire_popup_label(viewer,p)
        local floor=0
        for _,other in ipairs(popups) do
            if other.label_order and other.label_order>floor then floor=other.label_order end
        end
        -- Idle labels are sorted by native creation order. A new binding follows every surviving
        -- binding even if that earlier pickup is temporarily hidden or outside this camera.
        local index
        if #idle_labels>0 and idle_labels[#idle_labels].order>floor then
            -- A new native child paints after all current siblings of the same depth. An older
            -- label can reproduce that order only among the trailing pickup children. Hidden
            -- foreign controls also count because they can become visible during this pickup.
            local siblings=y3.helper.unpack_list(GameAPI.get_ui_comp_children(viewer.handle,root(viewer).handle))
            for j=#siblings,1,-1 do
                local handle=siblings[j]
                if not popup_handles[handle] then break end
                for i,entry in ipairs(idle_labels) do
                    if entry.widget.handle==handle and entry.order>floor and (not index or i<index) then
                        index=i
                        break
                    end
                end
            end
            if label_counts then
                label_counts.sibling_checks=label_counts.sibling_checks+1
                if not index then label_counts.sibling_fallbacks=label_counts.sibling_fallbacks+1 end
            end
        end
        if index then
            local entry=table.remove(idle_labels,index)
            p.label,p.label_order=entry.widget,entry.order
            if entry.amount~=p.amount then
                local text=('+%d 经验'):format(p.amount)
                local started=popup_clock and ctx.round()>1 and popup_clock()
                p.label:set_text(text)
                if started then record_popup_span('set_text',p,started,popup_clock()) end
                if label_counts then label_counts.rebind_changed=label_counts.rebind_changed+1 end
            elseif label_counts then
                label_counts.rebind_same=label_counts.rebind_same+1
            end
        else
            local layer,text,color=root(viewer),('+%d 经验'):format(p.amount),{174,255,227}
            local started=popup_clock and ctx.round()>1 and popup_clock()
            p.label=label(viewer,layer,text,25,170,46,color)
            if started then record_popup_span('create',p,started,popup_clock()) end
            popup_handles[p.label.handle]=true
            next_label_order=next_label_order+1
            p.label_order=next_label_order
        end
        if label_counts then
            local c=label_counts
            c.acquired=c.acquired+1
            if index then c.reused=c.reused+1 else c.created=c.created+1 end
            c.peak_bound=math.max(c.peak_bound,c.acquired-c.returned)
        end
    end
    local function remove_label(widget)
        popup_handles[widget.handle]=nil
        widget:remove()
        if label_counts then label_counts.removed=label_counts.removed+1 end
    end
    local function release_popup_label(p)
        if not p.label then return end
        if label_counts then label_counts.returned=label_counts.returned+1 end
        if #idle_labels==idle_limit and p.label_order<idle_labels[1].order then
            remove_label(p.label)
        else
            if #idle_labels==idle_limit then remove_label(table.remove(idle_labels,1).widget) end
            p.label:set_visible(false)
            local i=#idle_labels+1
            while i>1 and idle_labels[i-1].order>p.label_order do i=i-1 end
            table.insert(idle_labels,i,{widget=p.label,order=p.label_order,amount=p.amount})
            if label_counts then label_counts.peak_idle=math.max(label_counts.peak_idle,#idle_labels) end
        end
        p.label,p.label_order=nil,nil
    end
    local function clear_popup_labels()
        for _,entry in ipairs(idle_labels) do remove_label(entry.widget) end
        idle_labels,popup_handles,next_label_order={},{},0
        if label_counts and (state or label_counts.acquired>0) then
            local c=label_counts
            ctx.record('PICKUP_LABEL_CACHE', ('cycle=%d acquired=%d created=%d reused=%d rebind_same=%d rebind_changed=%d returned=%d removed=%d peak_idle=%d peak_bound=%d remaining=%d limit=%d sibling_checks=%d sibling_fallbacks=%d')
                :format(state and state.round or ctx.round(),c.acquired,c.created,c.reused,c.rebind_same,c.rebind_changed,c.returned,c.removed,c.peak_idle,c.peak_bound,c.created-c.removed,idle_limit,c.sibling_checks,c.sibling_fallbacks))
            label_counts=new_counts()
        end
    end
    local function paint_popup(viewer,p,width,height,scale,tick)
        if paused or (ctx.choice_paused and ctx.choice_paused()) then
            if p.label then p.label:set_visible(false) end
            return
        end
        local x,y=project(p.point,width,height)
        if not x then
            if p.label then p.label:set_visible(false) end
            return
        end
        if not p.label then acquire_popup_label(viewer,p) end
        local side=x<width-150*scale and 1 or -1
        p.label:set_absolute_pos(x+side*85*scale,y+(26+(tick-p.born)*1.2)*scale)
        p.label:set_visible(true)
    end

    function api.update(s)
        if not s or not s.threshold or s.threshold<=0 then return end
        if state and state.round==s.round and state.level==s.level and state.xp==s.xp
            and state.threshold==s.threshold then return end
        state={round=s.round,level=s.level,xp=s.xp,threshold=s.threshold}
        y3.player.with_local(function(viewer)
            paint_hud(viewer,y3.ui.get_window_width(),y3.ui.get_window_height())
        end)
    end
    function api.build_changed(seat)
        y3.player.with_local(function(viewer)
            if viewer:get_id()~=seat or not hud or not state then return end
            hud.version=nil
            paint_hud(viewer,y3.ui.get_window_width(),y3.ui.get_window_height())
        end)
    end
    function api.set_paused(value)
        paused=value
        api.refresh_move_guide()
        if value then y3.player.with_local(function()
            for _,p in ipairs(popups) do if p.label then p.label:set_visible(false) end end
        end) end
    end
    function api.drop(shard)
        if drops[shard.id] then return end
        drops[shard.id]={point=ctx.point(shard.x,shard.y),born=ctx.tick()}
    end
    function api.drop_potion(p)
        if drops[p.id] then return end
        drops[p.id]={point=ctx.point(p.x,p.y),born=ctx.tick(),potion=true}
    end
    function api.move(id,x,y)
        local d=drops[id]
        if not d then return end
        d.point=ctx.point(x,y)
        local tick=ctx.tick()
        if tick%2==0 then return end -- The regular HUD pass paints even ticks.
        y3.player.with_local(function(viewer)
            local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
            if width>0 and height>0 then
                paint_drop(viewer,d,width,height,height/GameAPI.get_ui_resolution_y(),tick)
            end
        end)
    end
    function api.remove(shard)
        local d=drops[shard.id]
        if not d then return end
        y3.player.with_local(function() release_drop(d) end)
        drops[shard.id]=nil
    end
    function api.pickup(shard,player_id,s)
        local d=drops[shard.id]
        if not d then return end
        local arrival=ctx.point(shard.x,shard.y)
        if ctx.feedback then ctx.feedback.cue('pickup',arrival,player_id,('r%d.orb.%s'):format(ctx.round(),shard.id)) end
        api.remove(shard)
        api.update(s)
        local tick=ctx.tick()
        -- Merge one collector's simultaneous awards into one short feedback label.
        for _,p in ipairs(popups) do
            if p.player_id==player_id and p.born==tick then
                p.amount=p.amount+shard.amount
                y3.player.with_local(function()
                    if p.label then p.label:set_text(('+%d 经验'):format(p.amount)) end
                end)
                return
            end
        end
        local popup={point=arrival,amount=shard.amount,player_id=player_id,born=tick}
        popup.effect=y3.particle.create {type=PICKUP_FX,target=arrival,scale=0.24,
            height=42,time=(PICKUP_TICKS+2)/20,immediate=true}
        if audit_pickup_fx then
            local handle=popup.effect and popup.effect:get_handle()
            popup.born_handle=handle and 1 or 0
            popup.born_live=handle and GameAPI.sfx_is_exist(handle) and 1 or 0
            ctx.record('PICKUP_FX_BORN',('player=%d born=%d born_handle=%d born_live=%d')
                :format(player_id,tick,popup.born_handle,popup.born_live))
        end
        popups[#popups+1]=popup
    end

    function api.step(tick)
        if not state or tick%2~=0 then return end
        for i=#popups,1,-1 do
            if tick-popups[i].born>=PICKUP_TICKS then
                local p=table.remove(popups,i)
                release_pickup_effect(p,'age')
                y3.player.with_local(function() release_popup_label(p) end)
            end
        end
        y3.player.with_local(function(viewer)
            local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
            if width<=0 or height<=0 then return end
            local scale=height/GameAPI.get_ui_resolution_y()
            paint_hud(viewer,width,height)
            for _,d in pairs(drops) do paint_drop(viewer,d,width,height,scale,tick) end
            for _,p in ipairs(popups) do paint_popup(viewer,p,width,height,scale,tick) end
        end)
    end
    function api.reset(s)
        for _,p in ipairs(popups) do
            release_pickup_effect(p,'reset')
        end
        y3.player.with_local(function()
            for _,d in pairs(drops) do release_drop(d) end
            shard_labels.clear()
            for _,p in ipairs(popups) do release_popup_label(p) end
            clear_popup_labels()
            if hud then
                for _,name in ipairs({'fill','track','panel','level','xp'}) do hud[name]:remove() end
                if hud.build_panel then hud.build_panel:remove();hud.build_line:remove() end
                if hud.damage_panel then hud.damage_panel:remove();hud.damage_line:remove();hud.damage_parts:remove() end
                if hud.move_hint then hud.move_hint:remove();hud.move_back:remove() end
            end
            hud,parent=nil,nil
        end)
        drops,popups,state,paused={},{},nil,false
        if s then api.update(s) end
    end
    -- Call on the viewer's client. TextLabel exposes a setter only; fill geometry and visibility
    -- below are read back from native controls and can be compared against renderer captures.
    function api.inspect_orb(id)
        local d=drops[id]
        if d and d.gem and d.gem:is_visible() then
            return true,d.gem:get_absolute_x(),d.gem:get_absolute_y()
        end
        return false,0,0
    end
    function api.inspect()
        local n,v,meds,visible_meds=0,0,0,0
        for _,d in pairs(drops) do
            local visible=d.gem and d.gem:is_visible()
            if d.potion then
                meds=meds+1
                if visible then visible_meds=visible_meds+1 end
            else
                n=n+1
                if visible then v=v+1 end
            end
        end
        local ratio=0
        if hud and hud.fill:is_visible() then
            local width=hud.track:get_relative_scale_x()
            if width>0 then ratio=hud.fill:get_relative_scale_x()/width end
        end
        return {level_text=hud and hud.level_text or '',xp_text=hud and hud.xp_text or '',build_text=hud and hud.build_text or '',
            move_guide_visible=hud and hud.move_hint and hud.move_hint:is_visible() or false,
            damage_text=hud and hud.damage_text or '',damage_visible=hud and hud.damage_line and hud.damage_line:is_visible() or false,
            label_visible=hud and hud.level:is_visible() and hud.xp:is_visible() or false,
            ratio=ratio,orb_count=n,visible_orbs=v,potion_count=meds,visible_potions=visible_meds,feedback_count=#popups}
    end
    return api
end
return View
