-- Native training lobby, battle clock and settlement. The synchronized controller owns all state.
local View = {}
local CHANNEL = 'mifa_training_action'
local HZ = require('mifa_spell_build').hz
local FlowText = require 'mifa_flow_text'
local Relics = require 'mifa_relics'
local PANEL = {width=690,height=326,button_width=236,button_height=60}
local COLOR = {
    panel={13,29,36}, rule={63,99,105}, ink={239,247,241}, secondary={176,201,202},
    action={37,83,82}, accent={115,237,212}, warning={251,185,138}, muted={121,152,158},
}
local ACTION = {start='开始训练',retry='重试保存',['return']='返回准备页'}
local RESULT_TEXT = {
    ['result.pending']='收益保存中',
    ['result.failed']='收益保存未完成，请重试。',
    ['result.saved']='收益已保存',
}
local EXPEDITION_STAGES={'追击初至','破除封像','混合攻势','最后备战'}
local RELICS_PER_PAGE=3
local relic_counter={
    RL_004={'objectives','完成目标 %d 次'},RL_005={'level','队伍 %d 级'},RL_006={'saved_luck','蓄运 +%d 幸运'},
    RL_012={'objectives','完成目标 %d 次'},RL_015={'common_refine_stacks','素炼 %d 层'},
    RL_022={'still_stride_stacks','疾行 %d 层'},
}
local function relic_line(book,id)
    if not id then return '' end
    local card=Relics.cards[id]
    local line=('[%s]  %s　1 件'):format(card.icon,card.name)
    local counter=relic_counter[id]
    return counter and line..'　'..counter[2]:format(book[counter[1]]) or line
end
local ERRORS = {read_failed='读取测试档失败',write_failed='写入测试档失败',
    upload_failed='提交测试档失败',conflict='测试档已有不同的结算记录',
    readback_mismatch='写入后的结算记录不一致'}

local function token(s)
    return table.concat({tostring(s.round),s.match_id or '',s.phase,s.save_status or 'none',tostring(s.attempt or 0)},'/')
end

local function allowed(s,action)
    if action=='start' then return s.phase=='prepare' and s.can_start end
    if action=='retry' then return (s.phase=='saving' or s.phase=='result') and s.save_status=='failed' and s.can_retry end
    if action=='return' then return s.phase=='result' and s.can_return end
    return false
end

local function clock(seconds)
    return ('%02d:%02d'):format(seconds//60,seconds%60)
end

local function status_line(s,id)
    if s.phase=='confirm' then return '正在确认本局结果',COLOR.secondary end
    if s.save_status=='failed' then
        return (ERRORS[s.save_error] or '测试档保存失败')..'，可重试。',COLOR.warning
    end
    if s.save_status=='saved' then
        local text='已提交（测试档）'
        if not s.can_return then
            text=text..(s.phase=='result' and s.host~=id and '，等待队长返回。' or '，等待队友完成保存。')
        end
        return text,COLOR.accent
    end
    if s.save_status=='left' then return '已离开本局',COLOR.muted end
    return '正在保存至测试档…',COLOR.secondary
end

function View.new(ctx)
    local api={}
    local ui,pending,last_request

    local function request(viewer,action,origin)
        local id=viewer:get_id()
        local s=ctx.snapshot(id)
        if not ui or not s or pending or ui.token~=token(s) or not allowed(s,action) then
            if ctx.test then
                ctx.record('ROUND_INPUT_BLOCKED',('source=%d action=%s pending=%s displayed=%s current=%s allowed=%s')
                    :format(id,action,tostring(pending),tostring(ui and ui.token),tostring(s and token(s)),
                        tostring(s and allowed(s,action))))
            end
            return false
        end
        local data={action=action,round=s.round,token=ui.token,attempt=s.attempt or 0,origin=origin}
        pending,last_request=data.token,data
        ctx.record('ROUND_INPUT_SENT',('source=%d action=%s round=%d origin=%s attempt=%d')
            :format(id,action,s.round,origin,data.attempt))
        y3.sync.send(CHANNEL,data)
        return true
    end
    local meta=ctx.meta_snapshot and require('mifa_meta_view').new(ctx,function(viewer)
        return request(viewer,'start','ui')
    end)

    y3.sync.onSync(CHANNEL,function(data,source)
        if not source or type(data)~='table' or not ACTION[data.action] or type(data.round)~='number'
            or type(data.token)~='string' or type(data.attempt)~='number' then return end
        if data.origin~='ui' and (data.origin~='local_test' or not ctx.test) then return end
        local id=source:get_id()
        local s=ctx.snapshot(id)
        local ok,reason=false,'stale'
        if s and data.round==s.round and data.token==token(s) and data.attempt==(s.attempt or 0) then
            if allowed(s,data.action) then
                ok,reason=ctx.submit(id,data.round,data.action,data.attempt)
            else reason='unavailable' end
        end
        ctx.record('ROUND_INPUT_SYNC',('source=%d action=%s round=%d origin=%s accepted=%d reason=%s attempt=%d')
            :format(id,data.action,data.round,data.origin,ok and 1 or 0,tostring(reason or 'ok'),data.attempt))
        y3.player.with_local(function(viewer)
            if viewer:get_id()==id and pending==data.token then pending=nil end
        end)
    end)

    local function create(viewer,expedition)
        local root=y3.ui.get_ui(viewer,'GameHUD')
        local p={nodes={},buttons={},texts={}}
        local function node(parent,kind,group,x,y,width,height)
            local w=parent:create_child(kind)
            w:set_anchor(.5,.5)
            w:set_ui_size(width,height)
            w:set_visible(false)
            p.nodes[#p.nodes+1]={w=w,group=group,x=x,y=y}
            return w
        end
        local function label(parent,group,x,y,text,size,width,color)
            local w=node(parent,'TextLabel',group,x,y,width,math.max(42,size*1.7))
            w:set_font_size(size)
            w:set_text_alignment('中','中')
            w:set_text_color(color[1],color[2],color[3])
            w:set_text(text)
            w:set_intercepts_operations(false)
            return w
        end
        local function box(parent,group,x,y,width,height,color)
            -- Match the calibrated square glyph used by the XP and choice panels.
            local w=label(parent,group,x,y+.30*height,'■',24,40,color)
            w:set_widget_relative_scale(width/11.7,height/11.7)
            return w
        end
        box(root,'modal',0,0,PANEL.width,PANEL.height,COLOR.panel)
        box(root,'modal',0,56,PANEL.width-90,2,COLOR.rule)
        p.texts.title=label(root,'modal',0,107,'',36,PANEL.width-36,COLOR.ink)
        p.texts.reason=label(root,'modal',0,30,'',24,PANEL.width-24,COLOR.ink)
        p.texts.stats=label(root,'modal',0,-15,'',23,PANEL.width-24,COLOR.secondary)
        p.texts.save=label(root,'modal',0,-60,'',21,PANEL.width-24,COLOR.secondary)
        for _,action in ipairs({'start','retry','return'}) do
            local y=-119
            local b=node(root,'Button',action,0,y,PANEL.button_width,PANEL.button_height)
            b:set_intercepts_operations(true)
            b:add_local_event('左键-点击',function(player) request(player,action,'ui') end)
            box(b,action,0,y,PANEL.button_width-2,PANEL.button_height-2,COLOR.action)
            local caption=label(b,action,0,y,ACTION[action],24,PANEL.button_width,COLOR.ink)
            if action=='start' then p.texts.start=caption end
            p.buttons[action]=b
        end
        local clock_width=expedition and 310 or 246
        box(root,'clock',0,0,clock_width,52,COLOR.panel)
        p.texts.clock=label(root,'clock',0,0,'',24,clock_width,COLOR.accent)
        function p.create_relic_book()
            local function control(group,x,y,w,text,delta)
                local b=node(root,'Button',group,x,y,w,48)
                b:set_intercepts_operations(true)
                b:add_local_event('左键-点击',function(player)
                    local s=ctx.snapshot(player:get_id())
                    if player:get_id()~=viewer:get_id() or not b:is_visible() or not s or not s.result_relics
                        or s.match_id~=p.match_id or s.death_scene then return end
                    local pages=math.max(1,math.ceil(#s.result_relics.ids/RELICS_PER_PAGE))
                    if delta then p.book_page=math.max(1,math.min(pages,p.book_page+delta))
                    else p.book_page=p.book_page==0 and 1 or 0 end
                    api.step()
                end)
                box(b,group,x,y,w-2,46,COLOR.action)
                return label(b,group,x,y,text,20,w-4,COLOR.ink)
            end
            p.book_page=0
            p.texts.relic_toggle=control('relic_toggle',-222,-119,184,'本局铭物',nil)
            box(root,'relic_book',0,-286,PANEL.width,234,COLOR.panel)
            p.texts.relic_heading=label(root,'relic_book',0,-195,'',23,PANEL.width-30,COLOR.accent)
            for i=1,RELICS_PER_PAGE do
                p.texts['relic_line'..i]=label(root,'relic_book',0,-195-i*41,'',21,PANEL.width-30,COLOR.ink)
            end
            control('relic_prev',-151,-368,164,'上一页',-1)
            control('relic_next',151,-368,164,'下一页',1)
            p.width=nil
        end
        return p
    end

    local function content(p,name,str,color)
        if p[name]~=str then p.texts[name]:set_text(str); p[name]=str end
        if color and p.save_color~=color then
            p.texts[name]:set_text_color(color[1],color[2],color[3])
            p.save_color=color
        end
    end

    local function update(viewer)
        local s=ctx.snapshot(viewer:get_id())
        if not s then api.reset(); return end
        local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
        if width<=0 or height<=0 then return end
        ui=ui or create(viewer,s.expedition)
        local p=ui
        p.map_name=s.map_name or '苔灯原野'
        if p.match_id~=s.match_id then p.book_page=0 end
        if ctx.feedback and s.phase=='result' and s.result and p.result_audio~=s.match_id then
            p.result_audio=s.match_id
            ctx.feedback.cue(s.result.outcome=='win' and 'result_win' or 'result_loss',nil,viewer:get_id(),s.match_id)
        end
        local bound=token(s)
        if p.token~=bound then pending=nil end
        p.token,p.phase,p.round,p.save_status=bound,s.phase,s.round,s.save_status
        p.match_id,p.save_error=s.match_id,s.save_error
        p.seconds=math.max(0,math.ceil((s.limit-s.ticks)/HZ))
        local camp=false
        if meta then
            if s.phase=='prepare' then camp=meta.show(viewer,s) else meta.hide() end
            meta.set_chrome(viewer,camp or (s.phase~='battle' and s.phase~='boss' and not s.death_scene))
        end
        local action
        if s.phase=='battle' then
            local title=s.paused and '训练暂停' or '训练剩余'
            if s.expedition then
                title=EXPEDITION_STAGES[s.stage] or EXPEDITION_STAGES[1]
                if s.paused then title=title..' · 暂停' end
            end
            content(p,'clock',title..'  '..clock(p.seconds))
        elseif s.phase=='prepare' then
            content(p,'start',s.expedition and FlowText['menu.start'] or ACTION.start)
            content(p,'title',(s.map_name or '苔灯原野')..(s.expedition and ' · 远征' or ' · 生存训练'))
            content(p,'reason',s.expedition and '坚持八分钟，击败来袭首领。' or ('存活 %g 秒完成训练，全队倒下会提前结束。'):format(s.limit/HZ))
            content(p,'stats','闻烛  ·  起始术式  逐影珠')
            local hint=s.can_start and '本局收益记入专用测试档。' or '等待队长开始训练。'
            if s.expedition then hint=s.can_start and '全队倒下会结束本次远征。' or '等待队长开始远征。' end
            if s.reserve_error then hint='参战记录保存失败，请稍后再次开始远征。' end
            content(p,'save',hint,COLOR.secondary)
            if s.can_start then action='start' end
        elseif s.phase=='boss' then
            content(p,'clock',(s.paused and '首领战 · 暂停  ' or '首领战  ')..clock((s.ticks-s.limit)//HZ))
        else
            local r=s.result
            if r then
                local won=r.outcome=='win'
                content(p,'title',s.expedition and (won and '远征胜利' or '远征失败') or won and '训练胜利' or '训练失败')
                local reason=r.reason=='boss_defeated' and ('击败%s  ·  战斗用时 %s'):format(s.boss_name or '渊脊长君',clock(r.ticks//HZ)) or won and ('已生存 %g 秒'):format(s.limit/HZ)
                    or ('队伍团灭  ·  战斗用时 %s'):format(clock(math.floor(r.ticks/HZ)))
                if s.expedition then reason=FlowText[won and 'result.win' or 'result.loss']..'  ·  '..reason end
                content(p,'reason',reason)
                if meta and r.account_total~=nil then
                    content(p,'stats',('个人击杀 %d　队伍等级 %d　结算 %d + 封像 %d'):format(
                        r.personal_kills,r.level,r.account_base,r.account_bonus))
                else
                    content(p,'stats',('个人击杀 %d    队伍等级 %d    测试收益 +%d'):format(r.personal_kills,r.level,r.reward))
                end
            else
                content(p,'title','训练结算')
                content(p,'reason','正在汇总本局统计')
                content(p,'stats','')
            end
            local message,color=status_line(s,viewer:get_id())
            local copy_key
            if meta and r and r.account_total~=nil and s.phase~='confirm' then
                local account=ctx.meta_snapshot(viewer:get_id())
                local profile=account and account.profile
                local receipt=profile and profile.receipt
                if not receipt or receipt.match_id~=s.match_id then receipt=profile and profile.last end
                if s.save_status=='saved' then
                    copy_key='result.saved'
                    if receipt and receipt.match_id==s.match_id and receipt.total~=nil then
                        message=('%s　+%d 铸辉币　余额 %d'):format(RESULT_TEXT[copy_key],receipt.total,profile.balance)
                        if receipt.unlocked_now then message=message..'　珠猎已解锁' end
                    else
                        message=RESULT_TEXT[copy_key]
                        if profile then message=message..('　当前余额 %d 铸辉币'):format(profile.balance) end
                    end
                    color=COLOR.accent
                elseif s.save_status=='failed' then
                    copy_key='result.failed'
                    message=('%s　%d 铸辉币待入账'):format(RESULT_TEXT[copy_key],r.account_total)
                    color=COLOR.warning
                elseif s.save_status=='pending' or s.save_status=='saving' then
                    copy_key='result.pending'
                    message=('%s　%d 铸辉币待入账'):format(RESULT_TEXT[copy_key],r.account_total)
                    color=COLOR.secondary
                end
            end
            if s.seal_error then
                message=message..(s.seal_error=='awaiting_witness' and '　正在确认队伍结算凭据。' or '　队伍结算凭据保存失败，正在重试。')
                color=COLOR.warning
            end
            if ctx.test and copy_key and p.save~=message then
                ctx.record('RESULT_COPY_VIEW',('seat=%d match=%s phase=%s status=%s attempt=%d key=%s text=%s')
                    :format(viewer:get_id(),s.match_id,s.phase,s.save_status,s.attempt or 0,copy_key,message))
            end
            content(p,'save',message,color)
            if allowed(s,'retry') then action='retry'
            elseif allowed(s,'return') then action='return' end
        end
        local book=s.expedition and s.result and not s.death_scene and s.result_relics
        local page,pages=0,0
        if book then
            if not p.texts.relic_toggle then p.create_relic_book() end
            page=p.book_page
            pages=math.max(1,math.ceil(#book.ids/RELICS_PER_PAGE))
            content(p,'relic_toggle',page>0 and '收起铭物' or ('本局铭物（%d）'):format(#book.ids))
            if page>0 then
                content(p,'relic_heading',#book.ids==0 and '本局未获得铭物'
                    or ('本席铭物　%d 件　%d / %d 页'):format(#book.ids,page,pages))
                for i=1,RELICS_PER_PAGE do
                    content(p,'relic_line'..i,relic_line(book,book.ids[(page-1)*RELICS_PER_PAGE+i]))
                end
            end
        end
        local reposition=p.width~=width or p.height~=height
        local scale=height/GameAPI.get_ui_resolution_y()
        for _,n in ipairs(p.nodes) do
            local is_clock=n.group=='clock'
            local fighting=s.phase=='battle' or s.phase=='boss'
            local show=not camp and (is_clock and fighting or n.group=='modal' and not fighting and not s.death_scene or n.group==action
                or n.group=='relic_toggle' and not not book or n.group=='relic_book' and page>0
                or n.group=='relic_prev' and page>1 or n.group=='relic_next' and page>0 and page<pages)
            if n.visible~=show then n.w:set_visible(show); n.visible=show end
            if reposition then
                local x=is_clock and width-(s.expedition and 180 or 150)*scale or width/2
                local y=is_clock and height-80*scale or height/2
                n.w:set_absolute_pos(x+n.x*scale,y+n.y*scale)
            end
        end
        for name,b in pairs(p.buttons) do
            local enabled=name==action and not pending
            if not p.enabled or p.enabled[name]~=enabled then b:set_button_enable(enabled) end
            p.enabled=p.enabled or {}
            p.enabled[name]=enabled
        end
        p.width,p.height=width,height
        if ctx.test and s.expedition and s.phase=='battle' then
            if p.clock_stage~=s.stage or p.clock_paused~=s.paused or p.clock_round~=s.round then
                local w=p.texts.clock
                ctx.record('EXPEDITION_CLOCK_VIEW',('seat=%d stage=%d seconds=%d paused=%d visible=%d x=%.1f y=%.1f width=%d height=%d caption=%s')
                    :format(viewer:get_id(),s.stage or 1,p.seconds,s.paused and 1 or 0,w:is_visible() and 1 or 0,
                        w:get_absolute_x(),w:get_absolute_y(),width,height,p.clock:gsub('%s+','_')))
                p.clock_stage,p.clock_paused,p.clock_round=s.stage,s.paused,s.round
            end
        end
    end

    function api.step()
        y3.player.with_local(update)
    end
    function api.reset()
        y3.player.with_local(function(viewer)
            if meta then meta.hide();meta.set_chrome(viewer,false) end
            if ui then
                for _,n in ipairs(ui.nodes) do n.w:set_visible(false); n.visible=false end
                ui.phase,ui.token,ui.book_page=nil,nil,0
            end
            pending=nil
        end)
    end
    function api.test_click(action)
        if not ctx.test then return false end
        local sent=false
        y3.player.with_local(function(viewer) sent=request(viewer,action,'local_test') end)
        return sent
    end
    function api.test_native_click(action)
        if not ctx.test then return false end
        local fired,path=false,nil
        y3.player.with_local(function(viewer)
            if meta and meta.inspect().visible then fired,path=meta.test_native(viewer,action);return end
            local b=ui and ui.buttons[action]
            if not b or not b:is_visible() or not ui.enabled[action] then return end
            path=GameAPI.get_ui_comp_path(viewer.handle,b.handle)
            if type(path)~='string' or path=='' or GameAPI.get_comp_by_absolute_path(viewer.handle,path)~=b.handle then return end
            ctx.record('ROUND_NATIVE_PROBE',('source=%d action=%s path=%s'):format(viewer:get_id(),action,path))
            GameAPI.trigger_ui_touch_event_by_path(path,0)
            fired=true
        end)
        return fired,path
    end
    function api.test_repeat()
        if not ctx.test or not last_request then return false end
        y3.player.with_local(function() y3.sync.send(CHANNEL,last_request) end)
        return true
    end
    function api.test_repeat_meta()
        return meta and meta.test_repeat() or false
    end
    function api.inspect_roles()
        local menu=meta and meta.inspect()
        local out={visible=false,buttons={},width=y3.ui.get_window_width(),height=y3.ui.get_window_height()}
        if not ctx.roles or not menu or not menu.visible then return out end
        y3.player.with_local(function(viewer) out.selected=ctx.roles.get(viewer:get_id()) end)
        if menu.tab~='roles' then return out end
        for _,role in ipairs(require('mifa_roles').order) do out.buttons[role]=menu.buttons[role] end
        out.future_role_visible=menu.future_role_visible
        out.visible=true
        return out
    end
    function api.inspect()
        local out={visible=false,buttons={}}
        if not ui or not ui.phase then return out end
        out.phase,out.round,out.match_id,out.token=ui.phase,ui.round,ui.match_id,ui.token
        out.seconds,out.save_status,out.save_error=ui.seconds,ui.save_status,ui.save_error
        out.visible=ui.phase~='battle' and ui.texts.title:is_visible()
        out.clock_visible=ui.texts.clock:is_visible()
        out.clock_text=ui.clock
        out.title,out.reason,out.stats,out.save_text=ui.title,ui.reason,ui.stats,ui.save
        for name,b in pairs(ui.buttons) do
            local x,y=b:get_absolute_x(),b:get_absolute_y()
            out.buttons[name]={visible=b:is_visible(),enabled=ui.enabled[name],x=x,y=y,screen_x=x,screen_y=ui.height-y,handle=b.handle}
        end
        if meta then
            out.meta=meta.inspect()
            if out.meta.visible then
                out.visible=true;out.title=out.meta.tab=='roles' and '选择角色' or ui.map_name;out.reason=out.meta.heading
                for name,b in pairs(out.meta.buttons) do out.buttons[name]=b end
            end
        end
        return out
    end
    return api
end
return View
