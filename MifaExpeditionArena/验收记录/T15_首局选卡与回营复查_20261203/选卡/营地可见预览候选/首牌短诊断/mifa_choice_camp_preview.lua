-- Cold-room diagnostic. Both arms fill and place the same real controls. Only the root button
-- and the heading differ in native visibility. Actual offers and native inputs remain in the original view.
local Probe={}
local SHORT=arg.lua_mifa_camp_profile_short=='yes'
local HOLD_TICKS=SHORT and 64 or 16

function Probe.new(ctx,fill_card,set_label)
    local parity=assert(arg.lua_mifa_camp_card_preview)
    assert(parity=='odd' or parity=='even','unknown camp preview assignment')
    local api={}
    local current,entered,done=nil,false,false
    local third_shot,profile_attempted=false,false
    local slot,age=1,0
    local function mark(seat,shown,event,detail)
        ctx.record('CAMP_CARD_PREVIEW',('counter_ns=%s seat=%d arm=%s stage=%s %s'):format(
            tostring(python.debug_ns_timestamp()),seat,shown and 'shown' or 'hidden',event,detail or ''))
    end
    function api.real_cards(seat,reward)
        if profile_attempted or seat~=1 or not third_shot or arg.lua_mifa_camp_card_tracy~='yes'
            or arg.lua_mifa_camp_card_preview_capture~='yes' then return end
        profile_attempted=true
        local function profile_mark(stage,extra)
            ctx.record('CAMP_TRACY',('counter_ns=%s seat=1 stage=%s token=%s %s'):format(
                tostring(python.debug_ns_timestamp()),stage,reward,extra or ''))
        end
        local function invoke(enabled)
            -- The installed native bridge may be a callable userdata. Invoke the same public hook as y3/init.lua.
            local ok,value=pcall(function() return enable_lua_profile(enabled) end)
            local result=tostring(value):gsub('%s','_'):sub(1,240)
            profile_mark(enabled and 'enable_return' or 'disable_return',
                ('pcall_ok=%d return_type=%s result=%s'):format(ok and 1 or 0,type(value),result))
            return ok and value~=false
        end
        profile_mark('request',('binding_type=%s window_s=8 screenshots=3'):format(type(enable_lua_profile)))
        local enabled=invoke(true)
        local function qpc() return assert(tonumber(tostring(python.debug_ns_timestamp()))) end
        local deadline=qpc()+8000000000
        local function close_when_due()
            local remaining=(deadline-qpc())/1000000000
            if remaining>0 then y3.ltimer.wait(math.min(1,math.max(.05,remaining)),close_when_due);return end
            profile_mark('stop')
            local closed=invoke(false)
            if SHORT then y3.sync.send('mifa_camp_profile_closed',{run=arg.lua_mifa_run,ok=enabled and closed}) end
        end
        y3.ltimer.wait(1,close_when_due)
    end
    local function bounds(width,height,ui_height)
        if width<=0 or height<=0 or ui_height<=0 then return nil end
        local native=height/ui_height
        local scale=math.min(native,width/940)
        -- The native camp board is 1100 design units wide. Keep a gutter around its soft edge,
        -- 150 card units on each side, and leave the lower-left minimap and upper-left controls free.
        local left=16*native
        local right=width/2-550*native-32*native
        local cy=height*.52
        if right-left<300*scale or cy-105*scale<height*.25+8*native or cy+145*scale>height*.80 then return nil end
        return (left+right)/2,cy,scale
    end
    local function hide()
        local c=current
        if not c then return end
        c.panel.texts.title:set_visible(false)
        c.button.button:set_visible(false)
        for _,n in ipairs(c.panel.nodes) do
            if c.group[n.w] then n.w:set_visible(false) end
        end
        c.button.button:set_intercepts_operations(true)
        set_label(c.panel,c.panel.texts.title,c.panel.title)
        set_label(c.panel,c.button.action,'选择')
        current=nil
    end
    local function place(c,cx,cy,scale)
        for _,n in ipairs(c.panel.nodes) do
            if c.group[n.w] then
                n.w:set_absolute_pos(cx+(n.x-c.button.x)*scale,cy+(n.y-c.button.y)*scale)
            end
        end
        c.panel.texts.title:set_absolute_pos(cx,cy+112*scale)
    end
    local function show(p,b,card,cx,cy,scale,seat,shown,width,height,reference,level)
        assert(not p.token,'Cannot borrow an actionable reward panel')
        mark(seat,shown,'begin',('slot=%d level=%d option=%s'):format(slot,level,card.id))
        b.button:set_intercepts_operations(false)
        fill_card(p,b,card,'camp_preview')
        set_label(p,p.texts.title,'升级预览')
        set_label(p,b.action,'预览')
        local group={[b.button]=true,[b.background]=true,[b.accent]=true,[b.title]=true,[b.note]=true,
            [b.preview]=true,[b.action]=true,[b.icon]=true,[b.image]=true}
        current={panel=p,button=b,group=group,seat=seat,shown=shown,width=width,height=height,reference=reference,
            cx=cx,cy=cy,scale=scale,level=level,option=card.id}
        place(current,cx,cy,scale)
        for _,n in ipairs(p.nodes) do
            if group[n.w] and n.w~=b.button then
                local visible=(n.w~=b.icon or b.image_id==nil) and (n.w~=b.image or b.image_id~=nil)
                n.w:set_visible(visible)
            end
        end
        b.button:set_visible(shown)
        p.texts.title:set_visible(shown)
        assert(b.button:is_visible()==shown and p.texts.title:is_visible()==shown)
        mark(seat,shown,'ready',('slot=%d level=%d option=%s kind=%s width=%d height=%d ui_y=%d center_x=%.1f center_y=%.1f scale=%.4f capture_input=0 hard_button_visible=%d'):format(
          slot,level,card.id,card.category,width,height,reference,cx,cy,scale,shown and 1 or 0))
        local labels=table.concat({'升级预览',b.name,p.label_values[b.note],b.values,'预览'},'|'):gsub('%s','_')
        mark(seat,shown,'contents',('slot=%d option=%s labels=%s icon=%s glyph=%s font_sizes=34,30,20,24,19 glyph_font=34'):format(
            slot,card.id,labels,tostring(b.image_id or 0),b.image_id and 'none' or p.label_values[b.icon]))
    end
    function api.finished() return done end
    function api.step(viewer,panels)
        if done then return end
        entered=true
        local seat=viewer:get_id()
        local shown=seat%2==(parity=='odd' and 1 or 0)
        local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
        local reference=GameAPI.get_ui_resolution_y()
        if current then
            if current.width~=width or current.height~=height or current.reference~=reference then
                local cx,cy,scale=bounds(width,height,reference)
                if not cx then
                    hide()
                    done=true
                    mark(seat,shown,'no_space','after_resize=1')
                    return
                end
                place(current,cx,cy,scale)
                current.width,current.height,current.reference=width,height,reference
                current.cx,current.cy,current.scale=cx,cy,scale
            end
            age=age+1
            if age==(SHORT and 16 or 8) then
                assert(current.button.button:is_visible()==shown and current.panel.texts.title:is_visible()==shown)
                if arg.lua_mifa_camp_card_preview_capture=='yes' then
                    GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('campcard_%s_p%d_slot%d'):format(arg.lua_mifa_run,seat,slot),width,height)
                    if slot==3 then third_shot=true end
                end
                mark(seat,shown,'sample',('slot=%d age=%d option=%s'):format(slot,age,current.option))
            end
            if age<HOLD_TICKS then return end
            mark(seat,shown,'leave_card',('slot=%d age=%d option=%s'):format(slot,age,current.option))
            hide()
            slot,age=slot+1,0
        end
        local state=ctx.snapshot(seat,'camp_card_preview')
        if not state then return end
        if state.round~=1 or slot>#state.choices then
            done=true
            mark(seat,shown,'finished',('cards=%d round=%d'):format(slot-1,state.round))
            return
        end
        local p=panels['level/'..state.offer_kind..'/'..#state.choices]
        if not p then return end
        local cx,cy,scale=bounds(width,height,reference)
        if not cx then
            done=true
            mark(seat,shown,'no_space',('width=%d height=%d ui_y=%d'):format(width,height,reference))
            return
        end
        show(p,p.buttons[slot],state.choices[slot],cx,cy,scale,seat,shown,width,height,reference,state.level)
    end
    function api.depart()
        if not entered or done then return end
        if current then mark(current.seat,current.shown,'depart',('slot=%d age=%d'):format(slot,age)) end
        hide()
        done=true
    end
    return api
end
return Probe
