-- Real view and SDK listener wrapper; model both replacement and additive native listener stores.
return function(View,visits,mode)
    local function noop() end
    local viewer={handle=1,get_id=function() return 1 end}
    local delivery,storage,packet,registrations,dispatches,starts,buys=nil,{},nil,0,0,0,0
    local next_handle=0
    Class=function() return {} end
    y3={const={UIEventMap={['左键-点击']=1}},proxy={new=function(t)return t end},
        player={with_local=function(cb) cb(viewer) end},sync={
            onSync=function(_,cb) delivery=cb end,send=function(_,p) packet=p end}}
    GameAPI={get_ui_resolution_y=function()return 1080 end,
        bind_local_listener=function(h,e,fn)
            assert(e==1)
            registrations=registrations+1
            if mode=='replace' or not storage[h] then storage[h]={} end
            table.insert(storage[h],fn)
        end,
        get_ui_comp_path=function(_,h) return tostring(h) end,
        get_comp_by_absolute_path=function(_,path) return tonumber(path) end,
        trigger_ui_touch_event_by_path=function(path)
            for _,callback in ipairs(assert(storage[tonumber(path)])) do
                callback(); dispatches=dispatches+1
            end
        end}
    log={error=function(e) error(e,0) end}
    local SDK=dofile('maps/EntryMap/script/y3/object/scene_object/ui.lua')
    local widget={}
    local function make()
        next_handle=next_handle+1
        return setmetatable({handle=next_handle,visible=false},{__index=widget})
    end
    function widget:create_child(_) return make() end
    function widget:set_visible(v) self.visible=v end
    function widget:is_visible() return self.visible end
    function widget:get_absolute_x() return 0 end
    function widget:get_absolute_y() return 0 end
    widget.add_local_event=SDK.add_local_event
    setmetatable(widget,{__index=function(_,name)
        assert(name:match('^set_') or name:match('^change_showroom_'),name)
        return noop
    end})
    local root=make()
    y3.ui={get_ui=function()return root end,get_window_width=function()return 1920 end,get_window_height=function()return 1080 end}
    local seat={phase='prepare',host=1,round=1,can_start=true}
    local meta={status='loading'}
    local logs={}
    local active=View.new({snapshot=function()return seat end,meta_snapshot=function()return meta end,
        test=true,feedback={inspect=function()return {density='full'} end},
        record=function(ev,msg) if ev=='META_UI_SYNC' then logs[#logs+1]=msg end end,
        meta_request=function() buys=buys+1;return true,'ok' end},
        function() starts=starts+1;return true end)
    local form={}
    local stale
    for i,v in ipairs(visits) do
        seat.phase,seat.round,seat.match_id='prepare',i,'source.r'..i
        meta.status,meta.profile='loading',nil
        assert(active.show(viewer,seat))
        meta.status='ready'
        meta.profile={balance=v,revision=i-1,rank=0,permanent_percent=0,max_rank=5,next_cost=100,
            next_percent=7,hunt_unlocked=i>1,quest_progress=i>1 and 1 or 0}
        for j=1,5 do active.show(viewer,seat) end
        local ui=active.inspect()
        assert(ui.visible and ui.tab=='prepare' and ui.balance==v)
        if i==3 then
            delivery(stale,viewer)
            assert(buys==0 and logs[#logs]:find('accepted=0 code=stale',1,true))
        end
        local before=starts
        assert(active.test_native(viewer,'start') and starts==before+1)
        assert(active.test_native(viewer,'research') and active.inspect().tab=='research')
        if i==2 then
            assert(active.test_native(viewer,'buy'))
            stale=packet;assert(stale.round==2 and stale.revision==1)
        end
        if i==3 then
            assert(active.test_native(viewer,'buy'));delivery(packet,viewer);assert(buys==1)
        end
        assert(active.test_native(viewer,'prepare'))
        form[i]={round=i,registrations=registrations,dispatches=dispatches,
            start_count=starts,widgets=next_handle,bound_start_handle=ui.buttons.start.handle}
        local old_handle=ui.buttons.start.handle
        active.hide();seat.phase='battle'
        GameAPI.trigger_ui_touch_event_by_path(tostring(old_handle))
        assert(starts==before+1,'hidden widget accepted input')
    end
    assert(starts==#visits and buys==1)
    return form
end
