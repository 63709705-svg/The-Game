-- One synchronized submission channel; only the native sending player identifies the seat.
-- The visible choices, preview values and deadline come from that seat's progression snapshot.
local View = {}
local CHANNEL = 'mifa_choice'
local Build=require 'mifa_spell_build'
local Progression=require 'mifa_progression'
local Common=require 'mifa_common_upgrades'
local Relics=require 'mifa_relics'
local icons=require 'mifa_spell_icons'
local STYLE = {
    AU_002={icon='岔',stat='光束数量',note='总伤害每层+20%并均分',color={234,202,142}},
    AU_005={icon='驻',stat='站定伤害',note='站定时巡刃环每层增伤25%',color={155,224,226}},
    AU_062={icon='域',stat='束域伤害',note='目标脚下渐生伤害圈',color={166,229,247}},
    UG_006={icon='◆', stat='单次伤害', note='提高全部术式伤害', color={245,174,112}},
    UG_007={icon='◎', stat='命中半径', note='扩大全部术式范围', color={119,224,198}},
    UG_008={icon='»', stat='施法频率', note='加快全部术式施放', color={167,192,251}},
    AU_003={icon='魁',stat='光束伤害',note='优先当前血量最高者',color={242,197,116}},
    AU_007={icon='∞', note='逐影珠每次连发两枚', preview='两发间隔 0.15 秒', color={249,210,139}},
    AU_008={icon='◇',stat='分裂子珠',note='逐影珠可分出一代子珠',color={248,190,108}},
    AU_009={icon='↑',stat='逐影珠伤害',note=('优先当前最高血量 · 伤害+%d%%'):format(Build.orb_hunt_percent),color={242,168,139}},
    AU_044={icon='障',stat='条件护甲',note='炽灯域内有敌时增加护甲',color={247,197,120}},
    AU_013={icon='增',stat='每轮契石数量',note='每层每轮多射一枚契石',color={196,218,156}},
    AU_014={icon='连',stat='发射轮数',note='四向契石再齐射一轮',preview='两轮间隔 0.20 秒',color={215,200,146}},
    AU_072={icon='震',stat='到期半径',note='未踩的行震印到期引爆',color={241,186,134}},
    AU_067={icon='穿',stat='每刃可击目标',note='每把匕首多贯穿一个目标',color={173,217,239}},
    AU_076={icon='裂',stat='分裂子弹',note='抛烬弹落地后分出两枚子弹',color={249,167,100}},
    AU_077={icon='跃',stat='额外弹跳',note='抛烬弹落地后再弹跳一次',color={252,196,119}},
    SP_001={icon='束',note='锁定近敌，持续照击',color={214,210,142}},
    SP_002={icon='刃',note='绕身两圈，同一目标每圈一击',color={155,224,226}},
    SP_003={icon='●',note='发射追踪逐影珠',color={153,211,250}},
    AU_011={icon='续',stat='追击目标上限',note='每层多追击一个不同敌人',color={164,231,211}},
    SP_004={icon='翎',note='依次追击不同敌人',color={164,231,211}},
    SP_005={icon='印',note='踩入自己的印记引爆',color={226,172,126}},
    SP_006={icon='石',note='四方各射一枚，命中消散',color={196,218,156}},
    SP_007={icon='火',note='在身后留下可引爆的印记',color={248,172,113}},
    SP_008={icon='坠',note='标记敌人脚下，星辉随后落下',color={231,211,151}},
    AU_020={icon='群',stat='每次落星数量',note='总伤害每层+10%并均分',color={231,211,151}},
    AU_021={icon='猎',stat='坠辉伤害',note=('优先当前最高血量 · 伤害+%d%%'):format(Build.falling_hunt_percent),color={231,211,151}},
    SP_009={icon='抛',note='朝身后抛出烬弹，落地爆炸',color={249,167,100}},
    SP_010={icon='偶',note='召唤随行火偶，定时攻击近敌',color={248,172,113}},
    AU_022={icon='添',stat='每次召唤数量',note='每层每次多召唤一只巡火偶',color={248,172,113}},
    SP_011={icon='矢',note='沿直线贯穿目标',color={243,197,124}},
    SP_012={icon='弦',note='飞刃折返，往返各可命中一次',color={160,220,236}},
    SP_013={icon='◎',note='在定点留下持续伤害区域',color={158,218,204}},
    SP_014={icon='锋',note='朝前方呈扇形射出三把匕首',color={173,217,239}},
    SP_015={icon='岩',note='沿走过的路线留下伤敌岩径',color={207,184,136}},
    SP_016={icon='桩',note='相邻烛桩连线伤敌，桩越近伤害越高',color={235,206,134}},
    SP_017={icon='夹',note='两面岩壁相向合拢，扫过目标时造成伤害',color={210,177,133}},
    SP_019={icon='锥',note='沿选定方向逐排落锥，刺伤落点内的目标',color={169,203,240}},
    SP_020={icon='镰',note='镰刃随你移动，绕身旋转并割伤沿途敌人',color={176,226,212}},
    SP_021={icon='斩',note='向身前快速横扫，每次挥击对同一目标命中一次',color={239,195,151}},
    SP_022={icon='藤',note='在脚下种下哨藤，定时攻击藤株附近最近的敌人',color={171,223,143}},
    SP_023={icon='骰',note='向前掷骰，落定点数越高，爆炸越强',color={238,199,124}},
    SP_024={icon='震',note='在敌人附近连续引发三次小地震',color={222,174,134}},
    SP_025={icon='轮',note='旋刃锁定近敌，随后突进并切过沿途目标',color={155,217,222}},
    SP_018={icon='阳',note='周期冲击身边的目标',color={247,191,115}},
    EL_1={icon='火',note='直接命中附加灼烧',preview='持续灼伤目标',color={248,172,113}},
    EL_4={icon='❄',note='直接命中附加减速',preview='降低目标移速',color={147,217,244}},
}
local INK={239,247,241}
local common_ink={182,222,210}
for id,card in pairs(Common.cards) do
    if not STYLE[id] then STYLE[id]={icon='◆',note=card.note,color=common_ink} end
end
local MUTED={171,197,193}
local relic_ink={239,203,141}
for id,card in pairs(Relics.cards) do
    STYLE[id]={icon=card.icon,note=card.note,color=relic_ink}
end
local CARD_SPACING,LEVEL_WIDTH,EVENT_WIDTH=278,904,624
-- Relics show both the full trigger condition and a separate numeric effect.
local RELIC_CARD_WIDTH,RELIC_SPACING,RELIC_TEXT_WIDTH=432,448,376
local CHOICE_TEXT={
    ['run.reward_pending']='选择本次刻印',
    ['upgrade.title']='选择成长方向',
    ['upgrade.countdown']='选择剩余 %d 秒',
    ['upgrade.reroll']='重抽 %d 次',
    ['infusion.title']='为术式调律',
}
-- The common field offers have fixed card positions. Other offers still use the live snapshot.
local prepare_offers = {
    {'level','level',{'SP_007','SP_013','SP_003'}},
    {'event','imprint',{'AU_007','AU_008'}},
    {'attune','attune',{'EL_1','EL_4'}},
    {'attune','attune',{'EL_4'}},
}
local expanded_prepare_offers = {
    {'level','level',{'SP_006','SP_007','SP_013'}},
    {'level','level',{'SP_003','SP_011','SP_006'}},
    {'event','imprint',{'AU_014','AU_013','AU_007'}},
    prepare_offers[2],prepare_offers[3],prepare_offers[4],
}

local function number(value)
    return ('%.2f'):format(value):gsub('%.?0+$','')
end

local function renewal_notice(bonus)
    if bonus then return '已获续铭 · 补领'..Build.name(bonus) end
    return '已获续铭 · 没有可补领的铭物'
end

local function spell_value(value)
    return ('%.6f'):format(value):gsub('%.?0+$','')
end

local function preview_size(label,available)
    local em=0
    for _,c in utf8.codes(label) do
        if c==32 or c==46 then em=em+.36
        elseif c<128 then em=em+.64
        else em=em+1 end
    end
    return math.min(24,math.floor(available/em))
end

local function token(s)
    return ('%s/%s/%s'):format(s.round,s.batch_id,s.reward_id)
end
local function request_token(s) return token(s)..'/'..(s.revision or 1) end
local action_names={banish='屏蔽',pin='固定'}
local action_errors={
    last_option='至少要保留一张可选牌', already_pinned='本批已有固定卡牌',
    stale_offer='候选已更新，请重新选择', wrong_kind='本次奖励不支持这项操作',
}

function View.new(ctx)
    local api={}
    local camp_offers=ctx.expanded_spells and expanded_prepare_offers or prepare_offers
    local panel, pending, last_request, notice
    local panels={}
    local prepare_index,prepare_job,prepare_key=1,nil,nil
    local control_tick=0
    local trace_cards = arg and arg.lua_mifa_natural_party=='yes'
    local visibility_probe=trace_cards and arg.lua_mifa_choice_visibility=='yes'
    local legacy_choice = trace_cards and arg.lua_mifa_legacy_choice=='yes'
    local display = trace_cards and arg.lua_mifa_choice_display == 'yes'
        and require('mifa_choice_display_study').new(ctx.record)
    local prepare_delay = 6
    local function card_trace(action,detail)
        if trace_cards then
            ctx.record('NATURAL_CARD_TRACE',('action=%s counter_ns=%s %s')
                :format(action,tostring(python.debug_ns_timestamp()),detail or ''))
        end
    end
    local function emit(message)
        last_request=message
        y3.sync.send(CHANNEL,message)
    end
    local function fit_centered_label(p,widget,value,max_width)
        if p.submitted then return end
        -- Both lines use a 20-unit font. Leave 32 units of padding and enough room for full-width glyphs.
        local width=32
        for _,codepoint in utf8.codes(value) do
            width=width+(codepoint==32 and 12 or 24)
        end
        width=math.min(max_width,math.max(112,math.ceil(width/8)*8))
        if p.line_widths[widget]~=width then
            widget:set_ui_size(width,42)
            p.line_widths[widget]=width
        end
    end
    local function show_action_mode(p,mode,reason)
        p.action_mode=mode
        for name,control in pairs(p.card_actions) do
            control.label:set_text(mode==name and '取消'..action_names[name] or control.caption)
        end
        for _,entry in ipairs(p.buttons) do
            entry.action:set_text(mode and action_names[mode]..'此牌' or entry.action_caption)
        end
        p.action_hint=reason or (mode and ('选择一张要%s的卡牌'):format(action_names[mode]))
        local subtitle=p.action_hint or p.subtitle
        fit_centered_label(p,p.texts.subtitle,subtitle,p.design_width-100)
        p.texts.subtitle:set_text(subtitle)
    end
    local function toggle_action(viewer,p,name)
        local s=ctx.snapshot(viewer:get_id())
        if not s or not s.active or s.submitted or token(s)~=p.token or s.revision~=p.revision
            or pending==request_token(s) then return end
        show_action_mode(p,p.action_mode~=name and name or nil)
    end
    local function request(viewer,index,origin,p)
        local s=ctx.snapshot(viewer:get_id())
        if not s or not s.active or not s.reward_id or s.submitted or token(s)~=p.token or s.revision~=p.revision then return false end
        local c=s.choices[index]
        if not c or not p.buttons[index] or c.id~=p.buttons[index].id or pending==request_token(s) then return false end
        if p.action_mode then
            pending=request_token(s)
            emit({round=s.round,batch_id=s.batch_id,reward_id=s.reward_id,revision=s.revision,
                option=c.id,action=p.action_mode,origin='ui'})
            return true
        end
        if display and origin=='ui' then display.request(p.token) end
        pending=request_token(s)
        card_trace('request_begin','token='..p.token)
        if ctx.record then ctx.record('CHOICE_INPUT_SENT',('source=%d batch=%s reward=%s option=%s origin=%s')
            :format(viewer:get_id(),s.batch_id,s.reward_id,c.id,origin)) end
        emit({round=s.round,batch_id=s.batch_id,reward_id=s.reward_id,revision=s.revision,option=c.id,origin=origin})
        card_trace('request_end','token='..p.token)
        return true
    end
    local function request_reroll(viewer,p)
        local s=ctx.snapshot(viewer:get_id())
        if not s or s.rerolls==nil or s.submitted or token(s)~=p.token or s.revision~=p.revision or pending==request_token(s) then return end
        if p.action_mode then show_action_mode(p,nil) end
        pending=request_token(s)
        emit({round=s.round,batch_id=s.batch_id,reward_id=s.reward_id,revision=s.revision,action='reroll',origin='ui'})
    end
    y3.sync.onSync(CHANNEL,function(data,source)
        if type(data)~='table' or not source or type(data.round)~='number'
            or type(data.batch_id)~='string' or type(data.reward_id)~='string'
            or (data.revision~=nil and math.type(data.revision)~='integer') then return end
        local seat=source:get_id()
        if data.action=='banish' or data.action=='pin' then
            local apply=ctx[data.action]
            if not apply or data.revision==nil or type(data.option)~='string' then return end
            local ok,reason=apply(seat,data.round,data.batch_id,data.reward_id,data.revision,data.option)
            if ctx.record then ctx.record('CHOICE_CARD_ACTION_SYNC',('source=%d action=%s batch=%s reward=%s revision=%d option=%s accepted=%d reason=%s')
                :format(seat,data.action,data.batch_id,data.reward_id,data.revision,data.option,ok and 1 or 0,tostring(reason))) end
            y3.player.with_local(function(viewer)
                if viewer:get_id()~=seat or pending~=request_token(data) then return end
                pending=nil
                if not ok and panel and panel.token==token(data) and panel.revision==data.revision then
                    local hint=reason=='insufficient' and action_names[data.action]..'次数不足' or action_errors[reason] or '当前无法操作，请重新选择'
                    show_action_mode(panel,nil,hint)
                end
            end)
            return
        end
        if data.action=='reroll' then
            if not ctx.reroll or data.revision==nil then return end
            local ok,reason=ctx.reroll(seat,data.round,data.batch_id,data.reward_id,data.revision)
            if ctx.record then ctx.record('CHOICE_REROLL_SYNC',('source=%d batch=%s reward=%s revision=%d accepted=%d reason=%s')
                :format(seat,data.batch_id,data.reward_id,data.revision,ok and 1 or 0,reason)) end
            y3.player.with_local(function(viewer)
                if viewer:get_id()~=seat or pending~=request_token(data) then return end
                pending=nil
                if not ok and reason=='no_alternative' and panel and panel.token==token(data) and panel.revision==data.revision then
                    panel.texts.reroll:set_text('暂无其他可选牌')
                end
            end)
            return
        end
        if data.action~=nil or type(data.option)~='string' or not (STYLE[data.option] or Build.spell_upgrade_owner(data.option)) then return end
        if data.origin=='local_test' and ctx.test~=true then return end
        local origin=data.origin=='local_test' and 'local_test' or 'ui'
        local ok,reason=ctx.submit(seat,data.round,data.batch_id,data.reward_id,data.option,origin,data.revision)
        if ok and reason=='applied' and ctx.feedback then y3.player.with_local(function(p)
            if p:get_id()==seat then ctx.feedback.cue('choice_confirm',nil,seat,token(data)) end
        end) end
        if ctx.record then ctx.record('CHOICE_INPUT_SYNC',('source=%d batch=%s reward=%s option=%s origin=%s accepted=%d reason=%s')
            :format(seat,data.batch_id,data.reward_id,data.option,origin,ok and 1 or 0,tostring(reason))) end
        if not ok then
            y3.player.with_local(function(local_player)
                if local_player:get_id()==seat and pending==request_token(data) then pending=nil end
            end)
        end
    end)

    local function clear()
        if panel then
            for _,n in ipairs(panel.nodes) do n.w:set_visible(false) end
            panel.token=nil
        end
        panel,pending=nil,nil
    end
    local function bind_image(entry,icon,context)
        if not icon or not legacy_choice and entry.bound_icon==icon then return end
        card_trace('image_begin','context='..context..' icon='..icon)
        entry.image:set_image(icon)
        entry.bound_icon=icon
        card_trace('image_end','context='..context..' icon='..icon)
    end
    -- The panel owns these controls for its entire lifetime. Hiding it preserves their text.
    local function set_label(p,widget,value)
        if p.label_values[widget]==value then return end
        widget:set_text(value)
        p.label_values[widget]=value
    end
    local function make_panel(viewer,submitted,kind,card_count,offer_kind,park,columns,last_slot)
        local event=kind=='event'
        local relic=kind=='relic'
        columns=columns or card_count
        -- Three-card upgrade and imprint offers use a compact heading and action.
        local compact_labels=not submitted and card_count==3
            and (kind=='level' and offer_kind=='level' or event and offer_kind=='imprint')
        local width=(event or relic or kind=='attune' or kind=='spell_upgrade') and columns<=2 and EVENT_WIDTH or LEVEL_WIDTH
        local card_width,spacing=252,CARD_SPACING
        if relic and not submitted then
            card_width,spacing=RELIC_CARD_WIDTH,RELIC_SPACING
            width=math.max(EVENT_WIDTH,columns*spacing+66)
        end
        local p={submitted=submitted,kind=kind,nodes={},option_visuals={},buttons={},card_actions={},texts={},label_values={},line_widths={},design_width=width}
        local hud=y3.ui.get_ui(viewer,'GameHUD')
        local function node(parent,kind,x,y,width,height)
            local w=parent:create_child(kind)
            if park then w:set_visible(false) end
            if parent==hud then w:set_z_order(500+#p.nodes) end
            w:set_anchor(0.5,0.5)
            w:set_ui_size(width,height)
            p.nodes[#p.nodes+1]={w=w,x=x,y=y}
            if park then park() end
            return w
        end
        local function text(parent,str,x,y,size,width,color)
            local w=node(parent,'TextLabel',x,y,width,math.max(42,size*1.6))
            w:set_font_size(size)
            w:set_text_alignment('中','中')
            w:set_text_color(color[1],color[2],color[3])
            w:set_text(str)
            w:set_intercepts_operations(false)
            return w
        end
        local function box(parent,x,y,width,height,color)
            -- Stretched solid glyph as in the project's XP HUD, with its ink centered on y.
            local w=node(parent,'TextLabel',x,y+0.30*height,40,40)
            w:set_text_alignment('中','中')
            w:set_font_size(24)
            w:set_text_color(color[1],color[2],color[3])
            w:set_text('■')
            w:set_widget_relative_scale(width/11.7,height/11.7)
            w:set_intercepts_operations(false)
            return w
        end
        local has_actions=not submitted and (kind=='level' or event or relic)
        local h=submitted and 186 or has_actions and 420 or 364
        box(hud,0,0,width,h,{13,29,36})
        local header_y=submitted and 50 or 134
        p.title=submitted and '已确认升级' or CHOICE_TEXT['upgrade.title']
        if relic then
            p.title=submitted and '已领取铭物' or card_count==1 and '领取铭物' or '选择铭物'
        elseif event and offer_kind~='generic' then
            p.title=submitted and '已领取刻印' or CHOICE_TEXT['run.reward_pending']
        elseif kind=='attune' then
            p.title=submitted and '已确认调律' or CHOICE_TEXT['infusion.title']
        elseif kind=='spell_upgrade' then
            p.title=submitted and '已确认强化' or '新术式专属强化'
        end
        p.texts.title=text(hud,p.title,0,header_y,34,compact_labels and 248 or 360,INK)
        p.texts.timer=text(hud,'',width/2-112,header_y,20,194,MUTED)
        if Progression.allows_reroll(kind) and not submitted then
            local x=112-width/2
            local button=node(hud,'Button',x,header_y,174,46)
            p.reroll_button=button
            button:set_button_enable(true)
            button:set_intercepts_operations(true)
            button:add_local_event('左键-点击',function(player) if panel==p and p.token then request_reroll(player,p) end end)
            box(button,x,header_y,170,43,{31,56,63})
            p.texts.reroll=text(button,'',x,header_y,20,170,INK)
        end
        if submitted then
            p.texts.subtitle=text(hud,'',0,0,24,width-100,INK)
        else
            p.texts.subtitle=text(hud,'',0,91,20,width-100,MUTED)
            for i=1,card_count do
                local slot=(i==card_count and last_slot) or i
                local x=(slot-(columns+1)/2)*spacing
                local button=node(hud,'Button',x,-15,card_width,170)
                button:set_button_enable(true)
                button:set_intercepts_operations(true)
                local entry={button=button,x=x,y=-15,slot=slot}
                p.buttons[i]=entry
                local function click(player)
                    if panel==p and p.token then request(player,i,'ui',p) end
                end
                button:add_local_event('左键-点击',click)
                box(button,x,-15,card_width-3,168,{31,56,63})
                entry.accent=box(button,x,66,card_width-8,4,INK)
                entry.icon=text(button,'',x-62,36,34,64,INK)
                entry.image=node(button,'Image',x-62,36,44,44)
                entry.image:set_intercepts_operations(false)
                p.option_visuals[entry.icon],p.option_visuals[entry.image]=true,true
                entry.title=text(button,'',x+20,36,30,135,INK)
                entry.note=text(button,'',x,-7,20,relic and RELIC_TEXT_WIDTH or 252,MUTED)
                entry.preview=text(button,'',x,-43,24,relic and RELIC_TEXT_WIDTH or 259,INK)
                local action=kind=='attune' and '进行调律' or (relic or event and offer_kind~='generic') and card_count==1 and '确认领取' or '选择'
                entry.base_action=action
                entry.action=text(button,action,x,-81,19,has_actions and 206 or compact_labels and 72 or 123,INK)
            end
            if has_actions then
                local names=event and columns==1 and {'banish'} or {'banish','pin'}
                for i,name in ipairs(names) do
                    local x=(i-(#names+1)/2)*194
                    local button=node(hud,'Button',x,-133,180,46)
                    button:set_button_enable(true)
                    button:set_intercepts_operations(true)
                    button:add_local_event('左键-点击',function(player)
                        if panel==p and p.token then toggle_action(player,p,name) end
                    end)
                    local background=box(button,x,-133,176,42,{37,64,68})
                    local label=text(button,'',x,-133,20,174,INK)
                    p.card_actions[name]={button=button,background=background,label=label}
                end
            end
        end
        p.texts.members=text(hud,'',0,submitted and -50 or has_actions and -180 or -138,20,width-59,MUTED)
        return p
    end
    local function advance_prepare()
        local ok,why=coroutine.resume(prepare_job)
        if not ok then error(why) end
        if coroutine.status(prepare_job)=='dead' then
            prepare_job,prepare_key=nil,nil
            prepare_index=prepare_index+1
        end
    end
    function api.prepare_step()
        if legacy_choice or prepare_index>#camp_offers then return end
        if prepare_delay>0 then prepare_delay=prepare_delay-1;return end
        y3.player.with_local(function(viewer)
            local template=camp_offers[prepare_index]
            if not prepare_job then
                if y3.ui.get_window_width()<=0 or y3.ui.get_window_height()<=0 then return end
                local kind,offer,ids=template[1],template[2],template[3]
                local key=kind..'/'..offer..'/'..#ids
                if panels[key] then prepare_index=prepare_index+1;return end
                prepare_key=key
                prepare_job=coroutine.create(function()
                    local p=make_panel(viewer,false,kind,#ids,offer,coroutine.yield)
                    for i,id in ipairs(ids) do
                        bind_image(p.buttons[i],icons[id],'camp')
                        coroutine.yield()
                    end
                    panels[key]=p
                end)
            end
            card_trace('prepare_begin')
            -- Spread construction through the existing 20 Hz lobby updates, independent of readiness.
            for _=1,2 do
                advance_prepare()
                if not prepare_job then break end
            end
            card_trace('prepare_end')
        end)
    end
    local function build(viewer,s)
        clear()
        -- Y3 may recycle the absolute names of deleted runtime controls. Keep one native
        -- button per position so every real click continues to resolve to the same handle.
        local kind=s.kind or 'level'
        local offer_kind=s.offer_kind or (kind=='event' and 'imprint' or 'level')
        local count=s.submitted and 0 or #s.choices
        local mode=kind..'/'..offer_kind..(s.submitted and '/waiting' or '/'..count)
        -- Keep the original physical slot when a reward loses candidates, without
        -- creating a clickable empty card. Input still addresses dense choices.
        local columns,last_slot
        if s.pin_columns and s.pin_columns>count then
            columns=s.pin_columns
            last_slot=math.max(count,s.pin_slot)
            mode=mode..'/slots'..columns..'-'..last_slot
        end
        card_trace('mode_begin','mode='..mode..' cached='..tostring(panels[mode]~=nil))
        -- A player may depart immediately. Finish only the template that is actually needed.
        while prepare_job and prepare_key==mode do advance_prepare() end
        local p=panels[mode] or make_panel(viewer,s.submitted,kind,count,offer_kind,nil,columns,last_slot)
        panels[mode],panel=p,p
        p.token=token(s)
        p.batch_id,p.reward_id=s.batch_id,s.reward_id
        p.revision,p.offer_kind,p.spell_id,p.node=s.revision,offer_kind,s.spell_id,s.node
        p.check_layout=true
        p.seconds,p.members=nil,nil
        p.action_mode,p.action_hint=nil,nil
        -- The image and its text fallback receive their final visibility together below.
        for _,n in ipairs(p.nodes) do
            if not p.option_visuals[n.w] then n.w:set_visible(true) end
        end
        if p.reroll_button then
            p.reroll_caption=(s.rerolls or 0)>0 and CHOICE_TEXT['upgrade.reroll']:format(s.rerolls) or '重抽次数不足'
            p.texts.reroll:set_text(p.reroll_caption)
        end
        for name,control in pairs(p.card_actions) do
            local count=name=='banish' and s.banishes or name=='pin' and s.pins
            local visible=type(count)=='number'
            control.button:set_visible(visible)
            control.background:set_visible(visible)
            control.label:set_visible(visible)
            control.caption=visible and (count>0 and ('%s %d 次'):format(action_names[name],count) or action_names[name]..'次数不足') or ''
            control.label:set_text(control.caption)
        end
        if s.submitted then
            local chosen=Build.name(s.selected)
            local message=chosen and ('已选择%s，正在等待其他巡灯者。'):format(chosen)
                or '你的选择已完成，正在等待其他巡灯者。'
            p.subtitle=offer_kind=='imprint' and ('你已获得%s，正在等待其他巡灯者确认。'):format(chosen or '刻印') or message
            if s.selected=='RL_016' then
                p.subtitle=renewal_notice(s.bonus_relic)..'，等待队友。'
            elseif kind=='attune' then
                p.subtitle=('%s已调律为%s，等待其他巡灯者。'):format(Build.name(s.spell_id),s.node==14 and '霜烬' or chosen)
            elseif kind=='spell_upgrade' then
                for _,c in ipairs(s.choices) do
                    if c.id==s.selected then
                        p.subtitle=('%s的%s已提升，等待其他巡灯者。'):format(Build.name(s.spell_id),c.name)
                        break
                    end
                end
            end
        else
            if kind=='attune' then
                p.subtitle=('%s · 术式 %d 级 · %s调律，选择相性'):format(Build.name(s.spell_id),s.node,s.node==7 and '首次' or '第二次')
            elseif kind=='spell_upgrade' then
                p.subtitle=('选择一项属性，只强化你刚学会的%s'):format(Build.name(s.spell_id))
            elseif kind=='relic' then
                local source=s.chest_source=='extra' and '续铭额外匣' or '铭物匣'
                p.subtitle=source..' · 选择一件本局生效的铭物'
            elseif offer_kind=='imprint' then
                p.subtitle=s.event=='EV_004' and '已完成献火镇域' or s.event=='EV_001' and '已拾集全部夜孢' or '已击破全部封像'
            elseif offer_kind=='generic' then p.subtitle='本次没有可领取的刻印，选择一项通用提升'
            else p.subtitle=('队伍 %d 级 · 选择你的升级'):format(s.level) end
            local preview_spell,personal
            for i,c in ipairs(s.choices) do
                local b=p.buttons[i]
                local special=c.category=='spell_upgrade'
                local style=STYLE[special and c.spell_id or c.id]
                b.id,b.name=c.id,c.name
                b.pinned=c.pinned==true
                b.action_caption=b.pinned and '已固定 · 选择' or b.base_action
                b.action:set_text(b.action_caption)
                b.values=style.preview or ('%s → %s %s'):format(number(c.before),number(c.after),c.unit or '')
                if c.category=='generic' then
                    if c.spell_id then preview_spell=Build.name(c.spell_id) else personal=true end
                end
                if c.category=='new_spell' then b.values=('第 %d 槽 · 术式 %d 级'):format(c.slot,c.after)
                elseif c.category=='relic' then b.values=c.display_value
                elseif special then b.values=('%s → %s %s'):format(spell_value(c.before),spell_value(c.after),c.unit)
                elseif c.category=='spell_level' then b.values=('术式等级 %d → %d'):format(c.before,c.after)
                elseif c.reaction then b.values='合成霜烬 · 命中击退' end
                if special or c.category=='relic' then
                    local size=preview_size(b.values,special and 220 or RELIC_TEXT_WIDTH-16)
                    if b.preview_size~=size then b.preview:set_font_size(size);b.preview_size=size end
                end
                b.caption=c.tier and not special and (c.name..' · '..Common.names[c.tier]) or c.name
                local title_size=special and 26 or c.tier and 23 or 30
                if b.title_size~=title_size then b.title:set_font_size(title_size);b.title_size=title_size end
                set_label(p,b.title,b.caption)
                b.image_id=icons[special and c.spell_id or c.id]
                b.image:set_visible(b.image_id~=nil)
                b.icon:set_visible(b.image_id==nil)
                if b.image_id then bind_image(b,b.image_id,'offer') else set_label(p,b.icon,style.icon) end
                b.description=special and ('%s · 基础值 +%g%%'):format(Common.names[c.tier],c.delta) or style.note
                set_label(p,b.note,b.description)
                set_label(p,b.preview,b.values)
                if b.applied_color~=style.color then
                    for _,w in ipairs({b.icon,b.action,b.accent}) do
                        w:set_text_color(style.color[1],style.color[2],style.color[3])
                    end
                    b.applied_color=style.color
                end
            end
            if personal then
                local context=('队伍 %d 级'):format(s.level)
                if offer_kind=='generic' then
                    context=s.event=='EV_004' and '镇域奖励' or s.event=='EV_001' and '夜孢奖励' or '封像奖励'
                end
                p.subtitle=context..(preview_spell and ' · 本局属性加成与'..preview_spell..'数值' or ' · 本席本局属性加成')
            elseif preview_spell then
                local context=offer_kind=='generic' and '本次没有可领取的刻印' or ('队伍 %d 级'):format(s.level)
                p.subtitle=context..' · 通用卡数值以'..preview_spell..'为例'
            end
            if kind=='level' and s.omen_option then
                p.subtitle=('定期奇遇 · 第 %d 次升级 · 圣遗保底'):format(s.omen_count)
                if preview_spell then p.subtitle=p.subtitle..' · 数值以'..preview_spell..'为例' end
            end
        end
        fit_centered_label(p,p.texts.subtitle,p.subtitle,p.design_width-100)
        p.texts.subtitle:set_text(p.subtitle)
        card_trace('mode_end','mode='..mode)
    end
    function api.test_visibility(viewer,stage,shown)
        if not visibility_probe or not panel or panel.submitted then return false end
        local p=panel
        if p.study_token==p.token and p.study_stage==stage then return true end
        local function mark(action,extra)
            ctx.record('CHOICE_VIS_WINDOW',('action=%s counter_ns=%s token=%s stage=%d shown=%d %s')
                :format(action,tostring(python.debug_ns_timestamp()),p.token,stage,shown and 1 or 0,extra or ''))
        end
        if p.study_token==p.token and p.study_stage and p.study_stage>0 then mark('end','previous='..p.study_stage) end
        mark('switch')
        local desired={}
        for _,b in ipairs(p.buttons) do desired[b.image]=b.image_id~=nil;desired[b.icon]=b.image_id==nil end
        for _,n in ipairs(p.nodes) do n.w:set_visible(shown and desired[n.w]~=false) end
        local visible=0
        for _,n in ipairs(p.nodes) do
            local actual=n.w:is_visible()
            assert(actual==(shown and desired[n.w]~=false),'card visibility mask not applied')
            if actual then visible=visible+1 end
        end
        p.study_token,p.study_stage=p.token,stage
        mark(stage==0 and 'restore' or 'begin',('native_visible=%d total=%d'):format(visible,#p.nodes))
        return true
    end
    local function update(viewer)
        local seat=viewer:get_id()
        local s=ctx.snapshot(seat)
        if not s or not s.active or (not s.reward_id and not s.submitted) then
            if display and (not s or not s.active) then display.pause_closed() end
            if panel then clear() end
            return
        end
        if not panel or token(s)~=panel.token or s.submitted~=panel.submitted or s.revision~=panel.revision then
            if display and not s.submitted then
                local key=token(s)
                if not display.open(seat,key,ctx.feedback,clear,panels) then return end
            end
            card_trace('rebuild_begin','token='..token(s))
            if not display and ctx.feedback and not s.submitted and (not panel or panel.token~=token(s)) then ctx.feedback.cue('choice_open',nil,seat,token(s)) end
            build(viewer,s)
            card_trace('rebuild_end','token='..token(s))
        end
        local p=panel
        local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
        if width<=0 or height<=0 then return end
        if p.check_layout or width~=p.width or height~=p.height then
            local native=height/GameAPI.get_ui_resolution_y()
            local scale=math.min(native,width/940)
            if width~=p.width or height~=p.height or scale~=p.scale then
                card_trace('layout_begin')
                for _,n in ipairs(p.nodes) do
                    n.w:set_absolute_pos(width/2+n.x*scale,height/2+n.y*scale)
                end
                p.width,p.height,p.scale=width,height,scale
                card_trace('layout_end')
            else
                card_trace('layout_reused')
            end
            p.check_layout=false
            if trace_cards and not p.submitted then
                local actual={}
                for _,button in ipairs(p.buttons) do
                    local icon=button.image:is_visible() and button.bound_icon or 0
                    assert(icon==(button.image_id or 0),'visible card icon differs from offer')
                    actual[#actual+1]=button.id..':'..icon
                end
                card_trace('cards_visible','options='..table.concat(actual,','))
            end
        end
        local seconds=s.seconds or math.ceil((s.remaining_ticks or 0)/20)
        if p.seconds~=seconds then
            p.seconds=seconds
            set_label(p,p.texts.timer,CHOICE_TEXT['upgrade.countdown']:format(seconds))
        end
        local entries={}
        for _,m in ipairs(s.members or {}) do
            local who=m.seat==seat and ('P%d（你）'):format(m.seat) or ('P%d'):format(m.seat)
            entries[#entries+1]=who..' '..(m.left and '已离开' or m.submitted and '已确认' or (p.kind=='event' or p.kind=='relic') and '待领取' or '选择中')
        end
        local line=table.concat(entries,'     ')
        if p.members~=line then
            p.members=line
            fit_centered_label(p,p.texts.members,line,p.design_width-59)
            set_label(p,p.texts.members,line)
        end
        if display and not p.submitted then
            display.visible(p.token,p)
        end
        if trace_cards and (visibility_probe or arg.lua_mifa_choice_graphics=='yes') and not p.submitted and p.label_token~=p.token then
            p.label_token=p.token
            local labels={p.title,p.subtitle,line,CHOICE_TEXT['upgrade.countdown']:format(seconds)}
            for _,b in ipairs(p.buttons) do labels[#labels+1]=b.name..'/'..b.values..'/'..b.description end
            card_trace('actual_labels','labels='..table.concat(labels,'|'):gsub('%s','_'))
            if arg.lua_mifa_choice_graphics=='yes' then
                card_trace('native_dimensions',('screen_w=%d screen_h=%d engine_initial_w=%d engine_initial_h=%d ui_w=%d ui_h=%d')
                    :format(width,height,GameAPI.get_game_x_resolution(),GameAPI.get_game_y_resolution(),
                        GameAPI.get_ui_resolution_x(),GameAPI.get_ui_resolution_y()))
            end
        end
        if visibility_probe and not p.submitted and p.study_token~=p.token then
            api.test_visibility(viewer,1,(seat+s.level)%2==0)
        end
    end
    local function remove_notice()
        if notice and notice.label then notice.label:remove() end
        notice=nil
    end
    function api.on_award(seat,option,change)
        y3.player.with_local(function(viewer)
            if viewer:get_id()~=seat or not change then return end
            remove_notice()
            local text
            if option=='RL_016' then text=renewal_notice(change.bonus_relic)
            elseif change.category=='relic' then text=('已获得铭物 · %s'):format(change.name)
            elseif change.category=='attune' then text=('%s已调律为%s'):format(Build.name(change.spell_id),Build.name(change.reaction or option))
            elseif change.category=='spell_upgrade' then
                text=('%s · %s %s %s'):format(Build.name(change.spell_id),change.name,spell_value(change.after),change.unit)
            elseif option=='AU_007' then text='已获得珠串 · 逐影珠连发两枚'
            elseif option=='AU_009' then text=('珠猎 · 逐影珠伤害+%d%%，优先当前最高血量'):format(change.percent)
            elseif change.category=='new_spell' or change.category=='spell_level' then
                text=('%s · 术式等级 %d'):format(change.name,change.after)
            else
                local stat=STYLE[option].stat
                text=('已选%s · %s%s %s'):format(change.name,stat and stat..' ' or '',number(change.after),change.unit)
            end
            local label=y3.ui.get_ui(viewer,'GameHUD'):create_child('TextLabel')
            label:set_anchor(0.5,0.5)
            label:set_ui_size(390,42)
            label:set_font_size(22)
            label:set_text_alignment('左','中')
            label:set_text_color(178,251,219)
            label:set_text(text)
            label:set_intercepts_operations(false)
            label:set_visible(false)
            notice={label=label,text=text,born=control_tick}
        end)
    end
    function api.step()
        control_tick=control_tick+1
        y3.player.with_local(function(viewer)
            update(viewer)
            if not notice then return end
            if control_tick-notice.born>=45 then remove_notice(); return end
            local height=y3.ui.get_window_height()
            local scale=height/GameAPI.get_ui_resolution_y()
            notice.label:set_absolute_pos(237*scale,height-157*scale)
            notice.label:set_visible(not (panel and panel.submitted))
        end)
    end
    function api.reset()
        y3.player.with_local(function() clear(); remove_notice(); last_request=nil end)
    end
    -- For local test drivers. Both test and native buttons traverse the same sender-owned channel.
    if display then
        function api.test_display_input(state) return display.input_ready(token(state)) end
    end
    function api.test_click(index)
        if ctx.test~=true then return false end
        local sent=false
        y3.player.with_local(function(viewer)
            if panel then sent=request(viewer,index,'local_test',panel) end
        end)
        return sent
    end
    function api.test_repeat()
        if ctx.test~=true then return false end
        local sent=false
        y3.player.with_local(function()
            if last_request then
                y3.sync.send(CHANNEL,last_request)
                sent=true
            end
        end)
        return sent
    end
    function api.test_native_click(index)
        if ctx.test~=true then return false,'disabled' end
        local fired,path=false,nil
        y3.player.with_local(function(viewer)
            local control=panel and panel.card_actions[index]
            local button=panel and (index=='reroll' and panel.reroll_button or control and control.button or panel.buttons[index] and panel.buttons[index].button)
            if not button or not button:is_visible() then return end
            card_trace('probe_begin','index='..index)
            path=GameAPI.get_ui_comp_path(viewer.handle,button.handle)
            if type(path)~='string' or path=='' then return end
            local resolved=GameAPI.get_comp_by_absolute_path(viewer.handle,path)
            if ctx.record then ctx.record('CHOICE_NATIVE_PROBE',('source=%d path=%s button=%s resolved=%s touch=0 batch=%s reward=%s offer_kind=%s')
                :format(viewer:get_id(),path,button.handle,tostring(resolved),panel.batch_id or '-',
                    panel.reward_id or '-',panel.offer_kind or '-')) end
            if resolved~=button.handle then return end
            -- UI automation's native left/right selector; this dispatches a real UI event.
            card_trace('touch_begin','index='..index)
            GameAPI.trigger_ui_touch_event_by_path(path,0)
            card_trace('touch_end','index='..index)
            fired=true
        end)
        return fired,path
    end
    function api.cached_counts()
        local count,nodes=0,0
        for _,p in pairs(panels) do
            count=count+1
            nodes=nodes+#p.nodes
        end
        return count,nodes
    end
    function api.inspect()
        local p=panel
        local result={visible=p~=nil,kind=p and p.kind,offer_kind=p and p.offer_kind,spell_id=p and p.spell_id,node=p and p.node,
            title=p and p.title,subtitle=p and (p.action_hint or p.subtitle),revision=p and p.revision,action_mode=p and p.action_mode,
            banish_caption=p and p.card_actions.banish and p.card_actions.banish.caption,pin_caption=p and p.card_actions.pin and p.card_actions.pin.caption,
            reroll_caption=p and p.reroll_caption,reroll_visible=p and p.reroll_button and p.reroll_button:is_visible(),
            submitted=p and p.submitted or false,buttons={},button_count=p and #p.buttons or 0,
            visible_button_count=0,hidden_panel_visible_buttons=0,width=p and p.width,
            height=p and p.height,token=p and p.token,batch_id=p and p.batch_id,reward_id=p and p.reward_id,
            members=p and p.members,seconds=p and p.seconds,
            confirmation=notice and notice.text or '',confirmation_visible=notice and notice.label:is_visible() or false}
        for i,b in ipairs(p and p.buttons or {}) do
            local x,y=b.button:get_absolute_x(),b.button:get_absolute_y()
            local visible=b.button:is_visible()
            if visible then result.visible_button_count=result.visible_button_count+1 end
            result.buttons[i]={id=b.id,name=b.name,caption=b.caption,description=b.description,values=b.values,slot=b.slot,x=x,y=y,screen_x=x,
                screen_y=(p.height or 0)-y,visible=visible,handle=b.button.handle,
                image_id=b.image_id,image_visible=b.image:is_visible(),glyph_visible=b.icon:is_visible(),pinned=b.pinned}
        end
        for _,cached in pairs(panels) do
            if cached~=p then
                for _,b in ipairs(cached.buttons) do
                    if b.button:is_visible() then result.hidden_panel_visible_buttons=result.hidden_panel_visible_buttons+1 end
                end
            end
        end
        return result
    end
    return api
end
return View
