-- Local expedition camp. Browsing is local; account mutations travel through the owner's sync channel.
local View={}
local Build=require 'mifa_spell_build'
local Roles=require 'mifa_roles'
local icons=require 'mifa_spell_icons'
local channel='mifa_account_ui'
local C={panel={13,29,36},tile={25,46,51},line={66,91,94},ink={240,245,237},dim={175,195,194},
    mint={123,231,207},gold={246,205,119},button={39,89,82},off={62,73,75},error={250,174,143}}
local errors={insufficient='铸辉币不足',max_rank='锋研已满级',stale_rank='锋研等级已更新',wrong_phase='请在准备页购买'}

function View.new(ctx,start)
    local api,ui,tab={},nil,'prepare'
    local open_round,pending,notice,last_packet
    local resource_bar,resource_visible
    function api.set_chrome(viewer,account_screen)
        if account_screen and resource_visible==nil then
            resource_bar=resource_bar or y3.ui.get_ui(viewer,'GameHUD.player_attr_list')
            resource_visible=resource_bar:is_visible()
            resource_bar:set_visible(false)
        elseif not account_screen and resource_visible~=nil then
            resource_bar:set_visible(resource_visible)
            resource_visible=nil
        end
    end
    local function available(action,s,m)
        local p=m.profile
        if s.phase~='prepare' then return false end
        if Roles.catalog[action] then return ctx.roles~=nil and tab=='prepare' and not ctx.roles.locking() end
        if action=='buy' then return m.status=='ready' and p and p.rank<p.max_rank and p.balance>=p.next_cost end
        if action=='retry_profile' then return m.status=='load_failed' or m.status=='purchase_failed' end
        if action=='start' then return m.status=='ready' and s.can_start end
        return action=='prepare' or action=='research' or action=='tasks' or action=='density' and ctx.feedback~=nil
    end
    local function send(viewer,action)
        local id=viewer:get_id()
        local s,m=ctx.snapshot(id),ctx.meta_snapshot(id)
        if not ui or not ui.visible or not s or s.round~=open_round or not m or not available(action,s,m) then return false end
        if Roles.catalog[action] then return ctx.roles.send(id,s.round,action) end
        if action=='density' then
            ctx.feedback.set_density(ctx.feedback.inspect().density=='full' and 'low' or 'full')
            api.show(viewer,s)
            return true
        end
        if action=='research' or action=='tasks' or action=='prepare' then
            tab,notice=action,nil
            api.show(viewer,s)
            return true
        end
        if pending then return false end
        if action=='start' then return start(viewer) end
        local revision=m.profile and m.profile.revision or 0
        local nonce=('%s.p%d.%s.%d'):format(s.match_id,id,action,revision)
        local packet={round=s.round,match=s.match_id,action=action,nonce=nonce,revision=revision}
        pending,last_packet,notice=nonce,packet,nil
        ctx.record('META_UI_SEND',('player=%d action=%s nonce=%s revision=%d'):format(id,action,nonce,revision))
        y3.sync.send(channel,packet)
        return true
    end
    y3.sync.onSync(channel,function(d,source)
        if not source or type(d)~='table' or (d.action~='buy' and d.action~='retry_profile') or
            type(d.round)~='number' or type(d.match)~='string' or type(d.nonce)~='string' or
            type(d.revision)~='number' or math.type(d.revision)~='integer' then return end
        local id=source:get_id()
        local s=ctx.snapshot(id)
        local expected=('%s.p%d.%s.%d'):format(d.match,id,d.action,d.revision)
        local ok,why=false,'stale'
        if s and s.phase=='prepare' and s.round==d.round and s.match_id==d.match and d.nonce==expected then
            ok,why=ctx.meta_request(id,d.round,d.action,d.nonce,d.revision)
        end
        ctx.record('META_UI_SYNC',('player=%d action=%s nonce=%s revision=%d accepted=%d code=%s')
            :format(id,d.action,d.nonce,d.revision,ok and 1 or 0,tostring(why or 'ok')))
        y3.player.with_local(function(owner)
            if owner:get_id()==id and pending==d.nonce then
                pending=nil
                if not ok then notice=errors[why] end
            end
        end)
    end)

    local function create(viewer)
        local root=y3.ui.get_ui(viewer,'GameHUD'):create_child('Layout')
        root:set_anchor(.5,.5);root:set_intercepts_operations(false);root:set_visible(false)
        local u={root=root,nodes={},texts={},buttons={},enabled={},captions={},last_color={},clicks=0}
        local function node(parent,kind,group,x,y,w,h)
            local v=parent:create_child(kind)
            v:set_anchor(.5,.5);v:set_ui_size(w,h);v:set_visible(false)
            v:set_intercepts_operations(kind=='Button')
            u.nodes[#u.nodes+1]={v=v,group=group,x=x,y=y}
            return v
        end
        local function label(parent,key,group,x,y,w,font,rgb,align)
            local v=node(parent,'TextLabel',group,x,y,w,math.max(42,font*1.7))
            v:set_font_size(font);v:set_text_alignment(align or '中','中');v:set_text_color(table.unpack(rgb))
            if key then u.texts[key]=v end
            return v
        end
        local function box(parent,group,x,y,w,h,rgb)
            local v=label(parent,nil,group,x,y+h*.30,40,24,rgb)
            v:set_text('■');v:set_widget_relative_scale(w/11.7,h/11.7)
            return v
        end
        local function button(action,group,x,y,w,h,caption)
            local b=node(root,'Button',group,x,y,w,h)
            u.nodes[#u.nodes].button=action
            u.buttons[action]=b
            u.texts[action..'_box']=box(b,group,x,y,w-2,h-2,C.button)
            label(b,action,group,x,y,w-4,23,C.ink):set_text(caption)
            b:add_local_event('左键-点击',function(p)
                if not u.visible or not open_round then return end
                u.clicks=u.clicks+1;u.last_click=action
                u.accepted=send(p,action)
                if ctx.test then ctx.record('META_UI_CLICK',('player=%d action=%s accepted=%d'):format(p:get_id(),action,u.accepted and 1 or 0)) end
            end)
        end
        box(root,'all',0,0,1100,574,C.panel)
        label(root,'title','all',-220,230,485,37,C.ink,'左'):set_text('苔灯原野')
        label(root,'wallet','all',294,228,334,26,C.gold,'右')
        if ctx.feedback then button('density','all',35,228,207,40,'术式效果 · 完整') end
        for i,t in ipairs({{'prepare','远征准备'},{'research','研习'},{'tasks','任务'}}) do
            button(t[1],'all',(i-2)*310,152,295,46,t[2])
        end
        box(root,'all',0,109,924,2,C.line)
        box(root,'all',-326,-24,274,218,C.tile)
        u.model=node(root,'Model','portrait',-326,-17,267,185)
        u.model:set_show_room_background_color(25,46,51,0)
        local function icon(group,id)
            local w=node(root,'Image',group,-326,-10,118,118)
            w:set_image(id)
        end
        icon('research_icon',icons.SP_003);icon('task_icon',icons.AU_009)
        label(root,'figure','all',-326,-102,260,21,C.dim)
        label(root,'heading','all',125,65,614,35,C.ink,'左')
        label(root,'first','first_text',125,10,614,24,C.mint,'左')
        label(root,'second','all',125,-44,614,23,C.ink,'左')
        label(root,'third','all',89,-93,542,22,C.dim,'左')
        if ctx.roles then
            for index,id in ipairs(Roles.order) do
                local def=Roles.catalog[id]
                button(id,'roles',-46+(index-1)*300,8,275,48,def.name..' · '..Build.name(def.spell))
            end
        end
        box(root,'all',0,-147,924,2,C.line)
        label(root,'status','all',-222,-206,479,22,C.dim,'左')
        button('start','start',331,-207,226,58,'开始远征')
        button('buy','buy',331,-207,226,58,'购买锋研')
        button('retry_profile','retry_profile',331,-207,226,58,'重试')
        return u
    end
    local function content(key,value,color)
        if ui.captions[key]~=value then ui.texts[key]:set_text(value);ui.captions[key]=value end
        if color and ui.last_color[key]~=color then ui.texts[key]:set_text_color(table.unpack(color));ui.last_color[key]=color end
    end
    function api.show(viewer,s)
        local m=ctx.meta_snapshot(viewer:get_id())
        if not m or s.phase~='prepare' then api.hide();return false end
        local w,h=y3.ui.get_window_width(),y3.ui.get_window_height()
        if w<=0 or h<=0 then return true end
        ui=ui or create(viewer)
        if open_round~=s.round then
            open_round,tab,pending,notice=s.round,'prepare',nil,nil
            ui.rank=nil;ui.enabled={};ui.root:set_visible(true)
        end
        if m.profile and ui.rank and m.profile.rank>ui.rank then notice='研习成功，下局将应用新的锋研加成。' end
        local p=m.profile
        ui.rank=p and p.rank;ui.profile=p;ui.status=m.status;ui.visible=true
        local known=p~=nil
        local balance=known and ('◆  铸辉币  %d'):format(p.balance) or '◆  铸辉币  —'
        content('wallet',balance)
        if ctx.feedback then content('density',ctx.feedback.inspect().density=='full' and '术式效果 · 完整' or '术式效果 · 精简') end
        local unknown=m.status=='load_failed' and '　—' or '读取中'
        local rank=known and ('锋研 %d / %d 级　永久伤害 +%g%%'):format(p.rank,p.max_rank,p.permanent_percent) or '锋研等级'..unknown
        local hunt=known and (p.hunt_unlocked and '珠猎已解锁' or '珠猎待解锁') or '任务进度'..unknown
        local action,feedback
        local selected=ctx.roles and ctx.roles.get(viewer:get_id()) or Roles.default
        local role=Roles.catalog[selected]
        if tab=='prepare' then
            content('figure',role.name..'  ·  '..Build.name(role.spell))
            if ctx.roles then
                content('heading','选择巡灯者 · 占位试玩')
                content('first','')
                content('second','本席 '..role.name..'　起始术式 '..Build.name(role.spell))
                content('third',ctx.roles.party())
            else
                content('heading','闻烛出征');content('first',rank);content('second',hunt)
                content('third','成功破除一次封像，并正常结束该局。')
            end
            feedback=s.can_start and '坚持八分钟，击败渊脊长君。' or
                (s.host==viewer:get_id() and '等待队友的远征档案就绪。' or '等待队长开始远征。')
            if ctx.roles and ctx.roles.locking() then feedback='正在确认全队出征角色…' end
            action='start'
        elseif tab=='research' then
            content('figure','术式研习');content('heading','锋研')
            content('first',rank)
            local next_text='档案读取后显示下一级加成。'
            local price=''
            if known then
                local base=Build.spell_base_damage(role.spell)
                local caption='下局'..Build.name(role.spell)..'起始伤害  '
                if p.rank==p.max_rank then
                    next_text='已达到最高等级。'
                    price=caption..('%g'):format(base*(1+p.permanent_percent/100))
                else
                    next_text=('下一级永久伤害  +%g%%'):format(p.next_percent)
                    price=caption..('%g → %g'):format(base*(1+p.permanent_percent/100),base*(1+p.next_percent/100))
                end
            end
            content('second',next_text);content('third',price)
            feedback='购买后，下次出征的所有术式获得加成。'
            if known and p.rank==p.max_rank then feedback='锋研已满级。'
            elseif known and p.balance<p.next_cost then feedback=('铸辉币不足，还差 %d 枚。'):format(p.next_cost-p.balance) end
            action='buy'
            content('buy',known and (p.rank==p.max_rank and '已满级' or ('购买  ◆ %d'):format(p.next_cost)) or '购买锋研')
        else
            content('figure','逐影珠刻印');content('heading','破除封像')
            content('first',known and ('任务进度　%d / 1'):format(math.min(1,p.quest_progress)) or '任务进度'..unknown)
            content('second','成功破除一次封像，并正常结束该局。')
            content('third','奖励　珠猎：逐影珠优先追击当前生命最高的敌人。')
            feedback=known and p.hunt_unlocked and '珠猎已解锁，下一局可从封像奖励中选取。' or '结算入档后，珠猎将加入下一局的封像奖励。'
        end
        local failed=m.status=='load_failed' or m.status=='purchase_failed'
        if failed then
            action='retry_profile'
            content('retry_profile',m.status=='load_failed' and '重新读取' or '重试保存')
            feedback=m.status=='load_failed' and '档案读取失败，请重新读取。' or '研习保存失败，可重试本次购买。'
        elseif m.status=='loading' then feedback='正在读取远征档案…'
        elseif m.status=='saving' or pending then feedback='正在保存研习…'
        elseif notice then feedback=notice end
        content('status',feedback,failed and C.error or (m.status=='saving' or pending) and C.gold or C.dim)
        local is_portrait=tab=='prepare'
        local unit=ctx.hero and ctx.hero(viewer:get_id())
        if is_portrait and unit and unit:is_exist() and ui.bound_unit~=unit then
            ui.model:set_ui_model_unit(unit,false,false,false)
            -- The showroom uses metres and Y-up, unlike the arena's centimetre coordinates.
            ui.model:change_showroom_cposition(0,1.45,4.6)
            ui.model:set_ui_model_focus_pos(0,1.10,0)
            ui.model:change_showroom_fov(44)
            ui.bound_unit=unit
        end
        local scale=h/GameAPI.get_ui_resolution_y()
        if ui.w~=w or ui.h~=h then ui.root:set_ui_size(w/scale,h/scale);ui.root:set_absolute_pos(w/2,h/2) end
        for _,n in ipairs(ui.nodes) do
            local show=n.group=='all' or n.group==action or n.group=='portrait' and is_portrait or
                n.group=='research_icon' and tab=='research' or n.group=='task_icon' and tab=='tasks' or n.group=='roles' and tab=='prepare'
                or n.group=='first_text' and ui.captions.first~=''
            if n.visible~=show then
                n.v:set_visible(show);n.visible=show
                if show and n.button then ui.enabled[n.button]=nil end
            end
            if ui.w~=w or ui.h~=h then n.v:set_absolute_pos(w/2+n.x*scale,h/2+n.y*scale) end
        end
        for name,b in pairs(ui.buttons) do
            local enabled=available(name,s,m) and not (pending and (name=='start' or name=='buy' or name=='retry_profile'))
            if ui.enabled[name]~=enabled then b:set_button_enable(enabled);ui.enabled[name]=enabled end
            local color=Roles.catalog[name] and (name==selected and C.button or C.tile)
                or (name=='prepare' or name=='research' or name=='tasks') and (name==tab and C.button or C.tile)
                or enabled and C.button or C.off
            if ui.last_color[name..'_box']~=color then
                ui.texts[name..'_box']:set_text_color(table.unpack(color));ui.last_color[name..'_box']=color
            end
        end
        ui.w,ui.h=w,h
        local evidence=table.concat({tostring(s.round),tab,m.status,tostring(ui.rank),balance,feedback},'/')
        if ctx.test and evidence~=ui.evidence then
            ctx.record('META_VIEW',('player=%d tab=%s status=%s balance=%d rank=%d hunt=%d buy_enabled=%d visible=%d')
                :format(viewer:get_id(),tab,m.status,known and p.balance or -1,known and p.rank or -1,
                    known and p.hunt_unlocked and 1 or 0,ui.enabled.buy and ui.buttons.buy:is_visible() and 1 or 0,ui.texts.heading:is_visible() and 1 or 0))
        end
        ui.evidence=evidence
        return true
    end
    function api.hide()
        if not ui or not ui.visible then return end
        ui.visible=false;open_round=nil;pending=nil
        ui.root:set_visible(false)
        for _,n in ipairs(ui.nodes) do if n.visible then n.v:set_visible(false);n.visible=false end end
    end
    function api.inspect()
        if not ui or not ui.visible then return {visible=false,buttons={}} end
        local p=ui.profile
        local result={visible=ui.texts.heading:is_visible(),tab=tab,status=ui.status,heading=ui.captions.heading,
            first=ui.captions.first,second=ui.captions.second,third=ui.captions.third,feedback=ui.captions.status,
            wallet=ui.captions.wallet,buttons={},portrait_visible=ui.model:is_visible() and ui.bound_unit~=nil,
            legacy_resource_visible=resource_bar and resource_bar:is_visible() or false}
        if p then for _,k in ipairs({'balance','rank','permanent_percent','next_percent','next_cost','max_rank',
            'hunt_unlocked','quest_progress','revision','version'}) do result[k]=p[k] end end
        for name,b in pairs(ui.buttons) do result.buttons[name]={visible=b:is_visible(),enabled=not not ui.enabled[name],
            x=b:get_absolute_x(),y=b:get_absolute_y(),screen_x=b:get_absolute_x(),screen_y=ui.h-b:get_absolute_y(),handle=b.handle} end
        return result
    end
    function api.test_native(viewer,action)
        if not ctx.test or not ui or not ui.visible then return false end
        local b=ui.buttons[action]
        if not b then return false end
        local path=GameAPI.get_ui_comp_path(viewer.handle,b.handle)
        local mapped=type(path)=='string' and path~='' and GameAPI.get_comp_by_absolute_path(viewer.handle,path)
        local visible=b:is_visible()
        if not visible or not ui.enabled[action] or mapped~=b.handle then
            local detail=('player=%d action=%s tab=%s visible=%d enabled=%d path=%s handle=%s mapped=%s')
                :format(viewer:get_id(),action,tab,visible and 1 or 0,ui.enabled[action] and 1 or 0,tostring(path),tostring(b.handle),tostring(mapped))
            if ui.last_reject~=detail then ui.last_reject=detail;ctx.record('META_NATIVE_REJECT',detail) end
            return false
        end
        ctx.record('META_NATIVE_PROBE',('player=%d action=%s path=%s'):format(viewer:get_id(),action,path))
        local current=ui
        local before=current.clicks
        GameAPI.trigger_ui_touch_event_by_path(path,0)
        return current.clicks>before and current.last_click==action and current.accepted==true,path
    end
    function api.test_repeat()
        if not ctx.test or not last_packet then return false end
        y3.player.with_local(function()y3.sync.send(channel,last_packet)end)
        return true
    end
    return api
end
return View
