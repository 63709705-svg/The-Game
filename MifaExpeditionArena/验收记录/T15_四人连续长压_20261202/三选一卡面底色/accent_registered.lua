-- One synchronized submission channel; only the native sending player identifies the seat.
-- The visible choices, preview values and deadline come from that seat's progression snapshot.
local View = {}
local CHANNEL = 'mifa_choice'
local Build=require 'mifa_spell_build'
local icons=require 'mifa_spell_icons'
local STYLE = {
    AU_002={icon='岔',stat='光束数量',note='总伤害每层+20%并均分',color={234,202,142}},
    AU_062={icon='域',stat='束域伤害',note='目标脚下渐生伤害圈',color={166,229,247}},
    UG_006={icon='◆', stat='单次伤害', note='提高全部术式伤害', color={245,174,112}},
    UG_007={icon='◎', stat='命中半径', note='扩大全部术式范围', color={119,224,198}},
    UG_008={icon='»', stat='施法频率', note='加快全部术式施放', color={167,192,251}},
    AU_003={icon='魁',stat='光束伤害',note='优先当前血量最高者',color={242,197,116}},
    AU_007={icon='∞', note='逐影珠每次连发两枚', preview='两发间隔 0.15 秒', color={249,210,139}},
    AU_008={icon='◇',stat='分裂子珠',note='逐影珠可分出一代子珠',color={248,190,108}},
    AU_009={icon='↑',note='逐影珠改变索敌顺序',preview='追踪当前生命最高者',color={242,168,139}},
    AU_014={icon='连',stat='发射轮数',note='四向契石再齐射一轮',preview='两轮间隔 0.20 秒',color={215,200,146}},
    AU_072={icon='震',stat='到期半径',note='未踩的行震印到期引爆',color={241,186,134}},
    AU_067={icon='穿',stat='每刃可击目标',note='每把匕首多贯穿一个目标',color={173,217,239}},
    AU_076={icon='裂',stat='分裂子弹',note='抛烬弹落地后分出两枚子弹',color={249,167,100}},
    AU_077={icon='跃',stat='额外弹跳',note='抛烬弹落地后再弹跳一次',color={252,196,119}},
    SP_001={icon='束',note='锁定近敌，持续照击',color={214,210,142}},
    SP_002={icon='刃',note='绕身两圈，同一目标每圈一击',color={155,224,226}},
    SP_003={icon='●',note='发射追踪逐影珠',color={153,211,250}},
    SP_004={icon='翎',note='追击最多三个不同敌人',color={164,231,211}},
    SP_005={icon='印',note='踩入自己的印记引爆',color={226,172,126}},
    SP_006={icon='石',note='四方各射一枚，命中消散',color={196,218,156}},
    SP_007={icon='火',note='在身后留下可引爆的印记',color={248,172,113}},
    SP_008={icon='坠',note='标记敌人脚下，星辉随后落下',color={231,211,151}},
    SP_009={icon='抛',note='朝身后抛出烬弹，落地爆炸',color={249,167,100}},
    SP_010={icon='偶',note='召唤随行火偶，定时攻击近敌',color={248,172,113}},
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
local MUTED={171,197,193}
local CARD_SPACING,LEVEL_WIDTH,EVENT_WIDTH=278,904,624
-- Registered 200 × 200 panel texture. The board and card bodies retain the original soft edges.
local WHITE_RECT=106329
-- The old solid ink measured 136–142 px across, centered 7.5–10.5 px left, at 1280 × 720.
local ACCENT_WIDTH,ACCENT_OFFSET_X=210,-14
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
    {'event','imprint',{'AU_014','AU_007','AU_008'}},
    prepare_offers[2],prepare_offers[3],prepare_offers[4],
}

local function number(value)
    return ('%.2f'):format(value):gsub('%.?0+$','')
end

local function token(s)
    return ('%s/%s/%s'):format(s.round,s.batch_id,s.reward_id)
end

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
    local function request(viewer,index,origin,p)
        local s=ctx.snapshot(viewer:get_id())
        if not s or not s.active or not s.reward_id or s.submitted or token(s)~=p.token or s.revision~=p.revision then return false end
        local c=s.choices[index]
        if not c or not p.buttons[index] or c.id~=p.buttons[index].id or pending==p.token then return false end
        if display and origin=='ui' then display.request(p.token) end
        pending=p.token
        card_trace('request_begin','token='..p.token)
        if ctx.record then ctx.record('CHOICE_INPUT_SENT',('source=%d batch=%s reward=%s option=%s origin=%s')
            :format(viewer:get_id(),s.batch_id,s.reward_id,c.id,origin)) end
        emit({round=s.round,batch_id=s.batch_id,reward_id=s.reward_id,option=c.id,origin=origin})
        card_trace('request_end','token='..p.token)
        return true
    end
    y3.sync.onSync(CHANNEL,function(data,source)
        if type(data)~='table' or not source or type(data.round)~='number'
            or type(data.batch_id)~='string' or type(data.reward_id)~='string'
            or type(data.option)~='string' or not STYLE[data.option] then return end
        if data.origin=='local_test' and ctx.test~=true then return end
        local origin=data.origin=='local_test' and 'local_test' or 'ui'
        local seat=source:get_id()
        local ok,reason=ctx.submit(seat,data.round,data.batch_id,data.reward_id,data.option,origin)
        if ok and ctx.feedback then y3.player.with_local(function(p)
            if p:get_id()==seat then ctx.feedback.cue('choice_confirm',nil,seat,token(data)) end
        end) end
        if ctx.record then ctx.record('CHOICE_INPUT_SYNC',('source=%d batch=%s reward=%s option=%s origin=%s accepted=%d reason=%s')
            :format(seat,data.batch_id,data.reward_id,data.option,origin,ok and 1 or 0,tostring(reason))) end
        if not ok then
            y3.player.with_local(function(local_player)
                if local_player:get_id()==seat and pending==token(data) then pending=nil end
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
    local function make_panel(viewer,submitted,kind,card_count,offer_kind,park)
        local event=kind=='event'
        -- These two panels have a fixed four-character heading and a two-character action.
        local compact_labels=not submitted and card_count==3
            and (kind=='level' and offer_kind=='level' or event and offer_kind=='imprint')
        local width=(event or kind=='attune') and card_count<=2 and EVENT_WIDTH or LEVEL_WIDTH
        local p={submitted=submitted,kind=kind,nodes={},buttons={},texts={},label_values={},line_widths={},design_width=width}
        p.image_accents=not submitted and card_count==3 and (kind=='level' or event and offer_kind=='imprint')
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
        local function box(parent,x,y,width,height,color,accent)
            if accent and p.image_accents then
                local w=node(parent,'Image',x+ACCENT_OFFSET_X,y,ACCENT_WIDTH,height)
                w:set_image(WHITE_RECT)
                w:set_image_color(color[1],color[2],color[3],255)
                w:set_intercepts_operations(false)
                return w
            end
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
        local h=submitted and 186 or 364
        box(hud,0,0,width,h,{13,29,36})
        local header_y=submitted and 50 or 134
        p.title=submitted and '已确认升级' or '选择升级'
        if event and offer_kind~='generic' then
            p.title=submitted and '已领取刻印' or card_count==1 and '领取刻印' or '选择刻印'
        elseif kind=='attune' then
            p.title=submitted and '已确认调律' or '为术式调律'
        end
        p.texts.title=text(hud,p.title,0,header_y,34,compact_labels and 184 or 360,INK)
        p.texts.timer=text(hud,'',width/2-112,header_y,20,168,MUTED)
        if submitted then
            p.texts.subtitle=text(hud,'',0,0,24,width-100,INK)
        else
            p.texts.subtitle=text(hud,'',0,91,20,width-100,MUTED)
            for i=1,card_count do
                local x=(i-(card_count+1)/2)*CARD_SPACING
                local button=node(hud,'Button',x,-15,252,170)
                button:set_button_enable(true)
                button:set_intercepts_operations(true)
                local entry={button=button,x=x,y=-15}
                p.buttons[i]=entry
                local function click(player)
                    if panel==p and p.token then request(player,i,'ui',p) end
                end
                button:add_local_event('左键-点击',click)
                box(button,x,-15,249,168,{31,56,63})
                entry.accent=box(button,x,66,244,4,INK,true)
                entry.icon=text(button,'',x-62,36,34,64,INK)
                entry.image=node(button,'Image',x-62,36,44,44)
                entry.image:set_intercepts_operations(false)
                entry.title=text(button,'',x+20,36,30,135,INK)
                entry.note=text(button,'',x,-7,20,252,MUTED)
                entry.preview=text(button,'',x,-43,24,259,INK)
                local action=kind=='attune' and '确认调律' or event and offer_kind~='generic' and card_count==1 and '确认领取' or '选择'
                entry.action=text(button,action,x,-81,19,compact_labels and 72 or 123,INK)
            end
        end
        p.texts.members=text(hud,'',0,submitted and -50 or -138,20,width-59,MUTED)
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
        card_trace('mode_begin','mode='..mode..' cached='..tostring(panels[mode]~=nil))
        -- A player may depart immediately. Finish only the template that is actually needed.
        while prepare_job and prepare_key==mode do advance_prepare() end
        local p=panels[mode] or make_panel(viewer,s.submitted,kind,count,offer_kind)
        panels[mode],panel=p,p
        p.token=token(s)
        p.revision,p.offer_kind,p.spell_id,p.node=s.revision,offer_kind,s.spell_id,s.node
        p.width,p.height,p.seconds,p.members=nil,nil,nil,nil
        for _,n in ipairs(p.nodes) do n.w:set_visible(true) end
        if s.submitted then
            local chosen=Build.name(s.selected)
            local message=chosen and ('已选择%s，正在等待其他巡灯者。'):format(chosen)
                or '你的选择已完成，正在等待其他巡灯者。'
            p.subtitle=offer_kind=='imprint' and ('你已获得%s，正在等待其他巡灯者确认。'):format(chosen or '刻印') or message
            if kind=='attune' then
                p.subtitle=('%s已调律为%s，等待其他巡灯者。'):format(Build.name(s.spell_id),s.node==14 and '霜烬' or chosen)
            end
        else
            if kind=='attune' then
                p.subtitle=('%s · 术式 %d 级 · %s'):format(Build.name(s.spell_id),s.node,s.node==7 and '首次调律' or '第二次调律')
            elseif offer_kind=='imprint' then p.subtitle='已击破全部封像'
            elseif offer_kind=='generic' then p.subtitle='本次没有可领取的刻印，选择一项通用提升'
            else p.subtitle=('队伍 %d 级 · 选择你的升级'):format(s.level) end
            for i,c in ipairs(s.choices) do
                local b=p.buttons[i]
                local style=STYLE[c.id]
                b.id,b.name=c.id,c.name
                b.values=style.preview or ('%s → %s %s'):format(number(c.before),number(c.after),c.unit or '')
                if c.category=='generic' then b.values='逐影珠 '..b.values end
                if c.category=='new_spell' then b.values='新术式 · 加入空槽'
                elseif c.category=='spell_level' then b.values=('术式等级 %d → %d'):format(c.before,c.after)
                elseif c.reaction then b.values='合成霜烬 · 命中击退' end
                set_label(p,b.title,c.name)
                b.image_id=icons[c.id]
                b.image:set_visible(b.image_id~=nil)
                b.icon:set_visible(b.image_id==nil)
                if b.image_id then bind_image(b,b.image_id,'offer') else set_label(p,b.icon,style.icon) end
                set_label(p,b.note,style.note)
                set_label(p,b.preview,b.values)
                if b.applied_color~=style.color then
                    local r,g,blue=table.unpack(style.color)
                    b.icon:set_text_color(r,g,blue)
                    b.action:set_text_color(r,g,blue)
                    if p.image_accents then b.accent:set_image_color(r,g,blue,255)
                    else b.accent:set_text_color(r,g,blue) end
                    b.applied_color=style.color
                end
            end
        end
        fit_centered_label(p,p.texts.subtitle,p.subtitle,p.design_width-100)
        set_label(p,p.texts.subtitle,p.subtitle)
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
        if width~=p.width or height~=p.height then
            card_trace('layout_begin')
            p.width,p.height=width,height
            local native=height/GameAPI.get_ui_resolution_y()
            local scale=math.min(native,width/940)
            for _,n in ipairs(p.nodes) do
                n.w:set_absolute_pos(width/2+n.x*scale,height/2+n.y*scale)
            end
            card_trace('layout_end')
            if trace_cards and not p.submitted then
                local actual={}
                for _,button in ipairs(p.buttons) do
                    local icon=button.image:is_visible() and button.bound_icon or 0
                    assert(icon==(icons[button.id] or 0),'visible card icon differs from offer')
                    actual[#actual+1]=button.id..':'..icon
                end
                card_trace('cards_visible','options='..table.concat(actual,','))
            end
        end
        local seconds=s.seconds or math.ceil((s.remaining_ticks or 0)/20)
        if p.seconds~=seconds then
            p.seconds=seconds
            set_label(p,p.texts.timer,('剩余 %d 秒'):format(seconds))
        end
        local entries={}
        for _,m in ipairs(s.members or {}) do
            local who=m.seat==seat and ('P%d（你）'):format(m.seat) or ('P%d'):format(m.seat)
            entries[#entries+1]=who..' '..(m.left and '已离开' or m.submitted and '已确认' or p.kind=='event' and '待领取' or '选择中')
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
            local labels={p.title,p.subtitle,line,('剩余%d秒'):format(seconds)}
            for _,b in ipairs(p.buttons) do labels[#labels+1]=b.name..'/'..b.values..'/'..STYLE[b.id].note end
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
            if viewer:get_id()~=seat or not STYLE[option] or not change then return end
            remove_notice()
            local text
            if change.category=='attune' then text=('%s已调律为%s'):format(Build.name(change.spell_id),Build.name(change.reaction or option))
            elseif option=='AU_007' then text='已获得珠串 · 逐影珠连发两枚'
            elseif option=='AU_009' then text='已获得珠猎 · 优先当前生命最高的敌人'
            elseif change.category=='new_spell' or change.category=='spell_level' then
                text=('%s · 术式等级 %d'):format(change.name,change.after)
            else text=('已选%s · %s %s %s'):format(change.name,STYLE[option].stat,number(change.after),change.unit) end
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
            local entry=panel and panel.buttons[index]
            if not entry or not entry.button:is_visible() then return end
            card_trace('probe_begin','index='..index)
            path=GameAPI.get_ui_comp_path(viewer.handle,entry.button.handle)
            if type(path)~='string' or path=='' then return end
            local resolved=GameAPI.get_comp_by_absolute_path(viewer.handle,path)
            if ctx.record then ctx.record('CHOICE_NATIVE_PROBE',('source=%d path=%s button=%s resolved=%s touch=0')
                :format(viewer:get_id(),path,entry.button.handle,tostring(resolved))) end
            if resolved~=entry.button.handle then return end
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
            title=p and p.title,subtitle=p and p.subtitle,
            submitted=p and p.submitted or false,buttons={},button_count=p and #p.buttons or 0,
            visible_button_count=0,hidden_panel_visible_buttons=0,width=p and p.width,
            height=p and p.height,token=p and p.token,members=p and p.members,seconds=p and p.seconds,
            confirmation=notice and notice.text or '',confirmation_visible=notice and notice.label:is_visible() or false}
        for i,b in ipairs(p and p.buttons or {}) do
            local x,y=b.button:get_absolute_x(),b.button:get_absolute_y()
            local visible=b.button:is_visible()
            if visible then result.visible_button_count=result.visible_button_count+1 end
            result.buttons[i]={id=b.id,name=b.name,values=b.values,x=x,y=y,screen_x=x,
                screen_y=(p.height or 0)-y,visible=visible,handle=b.button.handle,
                image_id=b.image_id,image_visible=b.image:is_visible(),glyph_visible=b.icon:is_visible()}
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
