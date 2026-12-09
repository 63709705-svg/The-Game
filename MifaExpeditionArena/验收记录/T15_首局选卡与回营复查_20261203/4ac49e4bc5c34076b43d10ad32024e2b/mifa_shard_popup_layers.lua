-- Test-only native rendering control. The room's regular growth view and experience ledger stay live.
local Layers={}
local function cell(fn,wanted)
    for index=1,100 do
        local key,value=debug.getupvalue(fn,index)
        if not key then break end
        if key==wanted then return value,index end
    end
    error('missing_popup_diagnostic_upvalue_'..wanted)
end
local function square(parent,color,x,y,width,height)
    local w=parent:create_child('TextLabel')
    w:set_anchor(.5,.5);w:set_ui_size(64,64);w:set_font_size(24)
    w:set_text_alignment('中','中');w:set_text_color(table.unpack(color));w:set_text('■')
    w:set_intercepts_operations(false);w:set_widget_relative_scale(width/11.7,height/11.7)
    w:set_absolute_pos(x,y)
    return w
end
local function child_index(parent,w)
    for i,child in ipairs(parent:get_childs()) do if child.handle==w.handle then return i end end
    return 0
end
function Layers.run(ctx,wait,x,y)
    local panel,cx,cy,viewer,width,height
    local real_total=ctx.growth.state().total
    local photographed=0
    y3.player.with_local(function(player)
        viewer=player
        width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
        cx,cy=math.floor(width*.64),math.floor(height*.55)
        panel=y3.ui.get_ui(player,'GameHUD'):create_child('Layout')
        panel:set_intercepts_operations(false);panel:set_z_order(900)
        for _,offset in ipairs({-90,0,90}) do
            local bg=square(panel,{12,20,28},cx,cy+offset,700,350)
            bg:set_z_order(-100)
        end
    end)
    local f=require 'mifa_growth_view'
    -- Each view is an independent instance of the game's actual F module. Only the root is redirected
    -- to the isolated high-depth diagnostic layer; the real acquisition, amount cache and pool are used.
    local function instance(group,path)
        local t=0
        local v=f.new{point=ctx.point,tick=function() return t end,round=ctx.round,record=function(ev,body)
            if ev=='PICKUP_LABEL_CACHE' then ctx.record('PICKUP_LAYERS_CACHE','group='..group..' path='..path..' '..body) end
        end}
        local paint=cell(v.step,'paint_popup')
        local acquire=cell(paint,'acquire_popup_label')
        local root=cell(acquire,'root')
        local _,parent_at=cell(root,'parent')
        debug.setupvalue(root,parent_at,panel)
        local _,counts_at=cell(acquire,'label_counts')
        local counters=cell(cell(v.reset,'clear_popup_labels'),'new_counts')()
        debug.setupvalue(acquire,counts_at,counters)
        v.update(ctx.growth.state())
        local seq=0
        local function show(amount1,amount2)
            for owner,value in ipairs({amount1,amount2}) do
                seq=seq+1
                local shard={id='layers_'..path..seq,x=x,y=y,amount=value}
                v.drop(shard);v.pickup(shard,owner,ctx.growth.state())
            end
            t=t+4;v.step(t)
            local handles={}
            for index,p in ipairs(cell(v.step,'popups')) do
                assert(p.label and p.label:is_visible() and p.amount==(index==1 and amount1 or amount2),'expected_two_native_popup_labels')
                p.label:set_absolute_pos(cx,cy)
                assert(math.abs(p.label:get_absolute_x()-cx)<1 and math.abs(p.label:get_absolute_y()-cy)<1)
                handles[index]=p.label
            end
            assert(#handles==2 and handles[1].handle~=handles[2].handle)
            return handles
        end
        return {view=v,counts=counters,show=show,retire=function()t=t+22;v.step(t) end}
    end
    local function sentinel(group,kind)
        if kind=='clean' then return {} end
        if kind=='gem' then
            local holder=instance(group,'object')
            local shard={id='layers_gem',x=x,y=y,amount=4}
            holder.view.drop(shard);holder.view.step(0)
            local drop=cell(holder.view.drop,'drops')[shard.id]
            assert(drop and drop.halo and drop.gem)
            drop.halo:set_absolute_pos(cx-22,cy);drop.gem:set_absolute_pos(cx-22,cy+1)
            return {widget=drop.gem,cleanup=function()holder.view.reset() end}
        end
        local button=panel:create_child('Button')
        button:set_anchor(.5,.5);button:set_ui_size(52,34);button:set_absolute_pos(cx-22,cy)
        button:set_intercepts_operations(false)
        if kind=='button_high' then button:set_z_order(500) end
        square(button,{244,51,186},cx-22,cy,35,24)
        return {widget=button,cleanup=function()button:remove() end}
    end
    local configurations={
        {'clean_same','clean',false,true},{'clean_changed','clean',false,false},
        {'gem_first','gem',true,true},{'gem_later','gem',false,false},
        {'button_first','button',true,true},{'button_later','button',false,false},
        {'button_high','button_high',false,true}}
    for _,config in ipairs(configurations) do
        local group,kind,earlier,same=table.unpack(config)
        local warm=instance(group,'warm')
        local guarded=warm.counts.sibling_checks~=nil
        local fresh=instance(group,'fresh')
        local experiment=not guarded and (group=='gem_later' or group=='button_later')
        local trial=experiment and instance(group,'reparent')
        local marker=earlier and sentinel(group,kind)
        local seed=warm.show(same and 17 or 4,same and 88 or 5)
        warm.retire()
        local trial_seed
        if trial then
            trial_seed=trial.show(4,5)
            trial.retire()
        end
        if not earlier then marker=sentinel(group,kind) end
        local function photos(path,handles)
            -- Native coordinates and label amounts are fixed while screenshots are captured on different frames.
            wait(5)
            for nth=1,3 do
                local function info(i)
                    local w=handles[i]
                    return ('uid%d=%s x%d=%.3f y%d=%.3f index%d=%d visible%d=%d'):format(i,tostring(w.handle),i,w:get_absolute_x(),i,w:get_absolute_y(),i,child_index(panel,w),i,w:is_visible() and 1 or 0)
                end
                local mark=marker.widget
                ctx.record('PICKUP_LAYERS_FRAME',('group=%s path=%s photo=%d seat=%d width=%.1f height=%.1f amount1=17 amount2=88 marker=%s object_index=%d %s %s')
                    :format(group,path,nth,viewer:get_id(),width,height,kind,mark and child_index(panel,mark) or 0,info(1),info(2)))
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('popuplayers_%s_p%d_%s_%s_%d'):format(ctx.run,viewer:get_id(),group,path,nth),1280,720)
                photographed=photographed+1
                wait(15)
            end
        end
        local original=fresh.show(17,88)
        assert(fresh.counts.created==2 and fresh.counts.reused==0)
        photos('fresh',original);fresh.view.reset()
        local reused=warm.show(17,88)
        local matched,equal=0,0
        local old_amounts={same and 17 or 4,same and 88 or 5}
        local new_amounts={17,88}
        for i,w in ipairs(reused) do
            for j,old in ipairs(seed) do
                if old.handle==w.handle then
                    assert(rawequal(old,w))
                    matched=matched+1
                    if old_amounts[j]==new_amounts[i] then equal=equal+1 end
                end
            end
        end
        assert(warm.counts.created==4-matched and warm.counts.reused==matched and warm.counts.rebind_same==equal)
        local expected=not guarded or kind=='clean' or earlier
        assert(matched==(expected and 2 or 0),'unexpected_sibling_reuse_'..group..'_'..matched)
        ctx.record('PICKUP_LAYERS_BINDINGS',('group=%s path=warm policy=%s matched=%d equal=%d seed1=%s seed2=%s bound1=%s bound2=%s')
            :format(group,guarded and 'trailing' or 'creation',matched,equal,seed[1].handle,seed[2].handle,reused[1].handle,reused[2].handle))
        photos('warm',reused)
        if experiment then
            -- Independent diagnostic only. Check if restoring the default depth can restore arrival order.
            for _,w in ipairs(reused) do w:set_z_order(1);w:set_z_order(0) end
            photos('depth_control',reused)
        end
        warm.retire()
        if trial then
            local widgets=trial.show(17,88)
            assert(rawequal(widgets[1],trial_seed[1]) and rawequal(widgets[2],trial_seed[2]))
            local park=panel:create_child('Layout')
            park:set_intercepts_operations(false)
            local before1,before2=child_index(panel,widgets[1]),child_index(panel,widgets[2])
            local ok,reason=pcall(function()
                for _,w in ipairs(widgets) do
                    w:set_ui_comp_parent(park.handle,true,true,true)
                    assert(w:get_parent().handle==park.handle,'native_reparent_out')
                    w:set_ui_comp_parent(panel.handle,true,true,true)
                    assert(w:get_parent().handle==panel.handle,'native_reparent_back')
                    w:set_absolute_pos(cx,cy)
                end
            end)
            ctx.record('PICKUP_LAYERS_REPARENT',('group=%s path=reparent_control ok=%d before1=%d before2=%d after1=%d after2=%d reason=%s')
                :format(group,ok and 1 or 0,before1,before2,child_index(panel,widgets[1]),child_index(panel,widgets[2]),tostring(reason or 'none'):gsub('%s','_')))
            if ok then photos('reparent_control',widgets) end
            trial.retire();trial.view.reset();park:remove()
        end
        warm.view.reset()
        if marker.cleanup then marker.cleanup() end
        assert(ctx.growth.state().total==real_total)
    end
    panel:remove()
    ctx.record('PICKUP_LAYERS_END',('groups=7 photos=%d total=%d'):format(photographed,real_total))
end
return Layers
