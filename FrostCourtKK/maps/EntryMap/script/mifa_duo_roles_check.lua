-- Three ordinary camp transitions use the two real players, native UI, and normal combat and rescue.
local Check={}
local selections={{'CH_002','CH_002'},{'CH_001','CH_002'},{'CH_002','CH_001'}}
local starter={CH_001='SP_003',CH_002='SP_018'}
local camp_shot={'camp_same','camp_mixed','camp_swapped'}

function Check.start(ctx)
    local combat=ctx.combat
    local receipts,headings,released,moving_hits={},{},{},{}
    local menu_sent,menu_accepted={},{}
    local tracking=false
    local mouse=arg.lua_mifa_role_mouse=='yes'
    local function capture(stage)
        if arg.lua_mifa_capture~='yes' then return end
        y3.player.with_local(function(p)
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('duoroles_%s_p%d_%s'):format(ctx.run,p:get_id(),stage),1280,720)
        end)
    end
    require('mifa_native_scenario').start(ctx,'DUOROLE',300,function(wait,await,check,owners)
        assert(ctx.expected_players==2 and ctx.expedition and ctx.expanded_spells and ctx.pace_profile=='tuned')
        local function capture_cards(stage)
            if arg.lua_mifa_capture=='yes' then
                capture(stage)
                -- Keep the card image on screen while the native screenshot writer is busy.
                wait(60)
            end
        end
        local function snapshot(stage,round,rank)
            for seat,role in ipairs(selections[round]) do
                local h=assert(combat.hero(seat))
                local s=assert(combat.spell_stats(h))
                assert(ctx.role_selection.get(seat)==role and h.kind==role and h.role_id==role and h.player:get_id()==seat)
                assert(s.spell_id==starter[role] and #s.slots==1 and s.slots[1]==s.spell_id and s.spell_level==rank)
                assert(h.unit:get_owner():get_id()==seat)
                local label=h.unit:get_name():gsub('%s+','_')
                ctx.record('DUOROLE_BUILD',('stage=%s player=%d role=%s spell=%s rank=%d slots=%d damage=%.3f radius=%.3f frequency=%.4f power=%d size=%d haste=%d life=%d native=%d template=%d model=%d label=%s signature_size_pct=%d')
                    :format(stage,seat,role,s.spell_id,s.spell_level,#s.slots,s.damage,s.radius,s.frequency,
                        s.ranks.UG_006,s.ranks.UG_007,s.ranks.UG_008,h.life,h.unit:get_id(),h.unit:get_key(),h.unit:get_model(),label,
                        require('mifa_roles').catalog[role].signature_size_pct))
            end
        end
        local function host_button(action,round)
            local expected=action=='start' and 'prepare' or 'result'
            local token=round..':'..action
            owners(action..'_'..round,function(id)
                local view=ctx.round_view.inspect()
                local b=view.buttons[action]
                if view.phase~=expected or view.round~=round or not view.visible then return false end
                if id==1 and not (b and b.visible and b.enabled) then return false end
                ctx.record('DUOROLE_MENU',('player=%d action=%s phase=%s visible=%d enabled=%d')
                    :format(id,action,view.phase,b and b.visible and 1 or 0,b and b.enabled and 1 or 0))
                return true
            end)
            await(function()
                if menu_accepted[token]~=nil then
                    assert(menu_accepted[token],'host button sync rejected '..action)
                    return true
                end
                y3.player.with_local(function(p)
                    if p:get_id()==1 and not menu_sent[token] then ctx.round_view.test_native_click(action) end
                end)
                return false
            end,100,'no native result for host '..action)
        end
        local function camp(round)
            local pair=selections[round]
            receipts={}
            owners('prepare_'..round,function(id)
                if #ctx.roster()~=2 or ctx.round()~=round or ctx.training.phase()~='prepare' then return false end
                local menu=ctx.round_view.inspect()
                if not (menu.visible and menu.meta and menu.meta.status=='ready') then return false end
                if round>1 and menu.meta.tab=='prepare' then ctx.round_view.test_native_click('select_role') end
                local v=ctx.role_view.inspect()
                if round==1 then assert(not ctx.training.state(1).can_start and not menu.buttons.start.visible) end
                return v.visible and v.future_role_visible
            end)
            if round==1 and arg.lua_mifa_capture=='yes' then
                -- Let the native level-loading overlay finish before capturing the first screen.
                wait(100);capture('role_selection');wait(12)
            end
            owners('role_buttons_'..round,function(id)
                local v=ctx.role_view.inspect()
                local a,b=v.buttons.CH_001,v.buttons.CH_002
                if not (a and b and a.enabled and a.visible and b.enabled and b.visible) then return false end
                local chosen=v.buttons[pair[id]]
                ctx.record('DUOROLE_PROMPT',('player=%d option=%s x=%.2f y=%.2f width=%d height=%d method=%s')
                    :format(id,pair[id],chosen.screen_x,chosen.screen_y,v.width,v.height,mouse and 'os_mouse' or 'native_event'))
                return mouse or ctx.role_view.test_native_click(pair[id])
            end)
            await(function() return receipts[1]==pair[1] and receipts[2]==pair[2] end,1200,'camp selection receipts')
            owners('role_readback_'..round,function(id)
                local v=ctx.role_view.inspect()
                local meta=ctx.round_view.inspect().meta
                if v.visible or meta.tab~='prepare' or v.selected~=pair[id]
                    or ctx.role_selection.get(1)~=pair[1] or ctx.role_selection.get(2)~=pair[2] then return false end
                local detail=pair[id]=='CH_001' and '逐影珠范围 +25%' or '炽灯域范围 +33%'
                if not meta.second or not meta.second:find(detail,1,true) then return false end
                ctx.record('DUOROLE_LOCAL',('player=%d selected=%s peer=%s'):format(id,v.selected,ctx.role_selection.get(3-id)))
                return true
            end)
            capture(camp_shot[round]);wait(6)
            host_button('start',round)
            await(function() return ctx.training.phase()=='battle' end,90,'native start')
            owners('battle_ui_'..round,function() return not ctx.role_view.inspect().visible end)
            snapshot('opening',round,1)
        end
        local function place(actor,x,y)
            actor.unit:stop()
            actor.unit:set_point(ctx.point(x,y),false)
        end
        local function exercise_move(round,spawn)
            local from={}
            headings,released,moving_hits={},{},{}
            for seat=1,2 do
                local h=combat.hero(seat)
                local side=seat==1 and -1 or 1
                place(h,485*side,240*side)
                from[seat]=h.unit:get_point()
            end
            local function key(down)
                y3.player.with_local(function(p)
                    ctx.set_local_key(p:get_id()==1 and 'D' or 'A',down,'injected')
                end)
            end
            key(true)
            await(function() return headings[1] and headings[2] end,50,'missing synchronized movement')
            local origin=ctx.point(0,0)
            for seat=1,2 do
                local angle=math.rad(headings[seat])
                local dx,dy=math.cos(angle),math.sin(angle)
                local p=combat.hero(seat).unit:get_point()
                for _,ahead in ipairs({50,195,370,540,705}) do
                    spawn(p:get_x()-origin:get_x()+ahead*dx-80*dy,p:get_y()-origin:get_y()+ahead*dy+80*dx,'EN_001',1500)
                end
            end
            tracking=true
            ctx.record('DUOROLE_MOVE_BEGIN','round_case='..round)
            combat.set_autocast(true)
            await(function()
                if not (moving_hits[1] and moving_hits[2]) then return false end
                for seat=1,2 do
                    if from[seat]:get_distance_with(combat.hero(seat).unit:get_point())<45 then return false end
                end
                return true
            end,75,'both moving starters must hit living enemies')
            if round==2 then capture('moving') end
            for seat=1,2 do
                local p=combat.hero(seat).unit:get_point()
                ctx.record('DUOROLE_MOVE_END',('player=%d spell=%s key=%s x0=%.2f y0=%.2f x=%.2f y=%.2f')
                    :format(seat,starter[selections[round][seat]],moving_hits[seat],from[seat]:get_x(),from[seat]:get_y(),p:get_x(),p:get_y()))
            end
            tracking=false
            key(false)
            combat.set_autocast(false)
            await(function() return released[1] and released[2] end,100,'both synchronized movement releases')
        end
        local function rescue_both(spawn)
            local killer=spawn(0,-300,'EN_001',1800)
            for seat=1,2 do
                local h=combat.hero(seat)
                local life=h.life
                local unit_id=h.unit:get_id()
                place(h,0,0);place(combat.hero(3-seat),88,0)
                await(function()
                    local ok,reason=combat.melee(killer,h,1000,650)
                    assert(ok,'native melee failed')
                    return reason~='dodged'
                end,24,'land lethal melee')
                assert(ctx.ghost.unit(seat),'native lethal hit and ghost required')
                await(function() return h.life==life+1 and not ctx.ghost.unit(seat) and combat.alive(h) end,115,'partner rescue')
                assert(h.unit:get_id()==unit_id and h.unit:get_owner():get_id()==seat and
                    math.abs(h.unit:get_hp()-.5*h.unit:get_attr('最大生命'))<.05)
                snapshot('revived'..seat,2,2)
                capture('revived_p'..seat);wait(6)
            end
        end
        local function check_general_preview(round)
            local expected={CH_001={'队伍 2 级 · 通用卡数值以逐影珠为例','10 → 11 点','50 → 54.8 厘米','1 → 1.09 发/秒'},
                CH_002={'队伍 2 级 · 通用卡数值以炽灯域为例','51 → 56.1 点','296.59 → 323.35 厘米','1.8 → 1.96 发/秒'}}
            y3.player.with_local(function(p)
                local role=selections[round][p:get_id()]
                local view=ctx.choice_view.inspect()
                assert(view.subtitle==expected[role][1],'general preview spell '..role)
                for i,id in ipairs({'UG_006','UG_007','UG_008'}) do
                    local b=view.buttons[i]
                    assert(b and b.visible and b.id==id and b.values==expected[role][i+1], 'general preview '..role..' '..id)
                    ctx.record('DUOROLE_CARD_PREVIEW',('player=%d role=%s option=%s values=%s'):format(p:get_id(),role,id,b.values:gsub(' ','_')))
                end
            end)
        end
        local function same_role_growth()
            local _,_,_,_,spawn,_,level_up=require('mifa_cardinal_check').field_targets_and_cards(ctx,wait,await,owners,'duoroles')
            level_up(2,function(id) return id==1 and 'UG_006' or 'UG_007' end,function()
                check_general_preview(1)
                capture_cards('same_growth_cards')
            end)
            snapshot('same_growth',1,1)
            local targets={}
            local origin=ctx.point(0,0)
            for seat=1,2 do
                local h=combat.hero(seat)
                local sign=seat==1 and -1 or 1
                place(h,365*sign,170*sign)
                local pos=h.unit:get_point()
                local x,y=pos:get_x()-origin:get_x(),pos:get_y()-origin:get_y()
                local inside=spawn(x+80,y+50,'EN_001',1200)
                local edge=spawn(x+310,y,'EN_001',1200)
                local ip,ep=inside.unit:get_point(),edge.unit:get_point()
                targets[seat]={inside=inside,edge=edge}
                ctx.record('DUOROLE_SPLIT_BEGIN',('player=%d x=%.2f y=%.2f inside=%d ix=%.2f iy=%.2f edge=%d ex=%.2f ey=%.2f inner_hp=%.2f edge_hp=%.2f')
                    :format(seat,pos:get_x(),pos:get_y(),inside.id,ip:get_x(),ip:get_y(),edge.id,ep:get_x(),ep:get_y(),
                        inside.unit:get_hp(),edge.unit:get_hp()))
            end
            combat.set_autocast(true)
            await(function() return targets[1].inside.unit:get_hp()<1200 and targets[2].inside.unit:get_hp()<1200 end,28,'both natural solar pulses')
            combat.set_autocast(false)
            for seat,t in ipairs(targets) do
                ctx.record('DUOROLE_SPLIT_END',('player=%d inside=%d inner_hp=%.2f edge=%d edge_hp=%.2f')
                    :format(seat,t.inside.id,t.inside.unit:get_hp(),t.edge.id,t.edge.unit:get_hp()))
            end
            check('same_role_different_growth',math.abs(targets[1].inside.unit:get_hp()-1143.9)<.03 and
                math.abs(targets[1].edge.unit:get_hp()-1200)<.03 and math.abs(targets[2].inside.unit:get_hp()-1149)<.03 and
                math.abs(targets[2].edge.unit:get_hp()-1149)<.03)
            capture('same_growth_hits')
            wait(arg.lua_mifa_capture=='yes' and 45 or 5)
        end
        for round=1,3 do
            camp(round)
            local _,_,_,_,spawn,_,level_up=require('mifa_cardinal_check').field_targets_and_cards(ctx,wait,await,owners,'duoroles')
            if round==2 then
                level_up(2,function(id) return id==1 and 'UG_007' or 'UG_008' end,function() check_general_preview(2) end)
                snapshot('general',round,1)
                level_up(3,function(id) return starter[selections[round][id]] end,function() capture_cards('starter_cards') end)
                snapshot('upgraded',round,2)
                owners('owner_growth_hud',function(id)
                    local name=id==1 and '逐影珠' or '炽灯域'
                    return (ctx.growth_view.inspect().build_text or ''):find(name..' 2级',1,true)~=nil
                end)
            end
            exercise_move(round,spawn)
            if round==1 then same_role_growth() end
            if round==2 then rescue_both(spawn) end
            assert(ctx.training.finish('loss'),'round fixture settlement')
            await(function() return ctx.training.phase()=='result' and ctx.training.state(1).can_return end,250,'settlement')
            wait(6)
            host_button('return',round)
            await(function() return ctx.round()==round+1 and ctx.training.phase()=='prepare' end,100,'next camp')
        end
        check('three_rounds_returned',ctx.round()==4 and ctx.role_selection.get(1)=='CH_002' and ctx.role_selection.get(2)=='CH_001')
    end)
    return function(event,detail)
        if (event=='ROUND_INPUT_SENT' or event=='ROUND_INPUT_SYNC') and detail:match('source=1 ') then
            local token=detail:match('round=(%d+)')..':'..detail:match('action=(%S+)')
            if event=='ROUND_INPUT_SENT' then menu_sent[token]=true
            else menu_accepted[token]=detail:match('accepted=1 ')~=nil end
        elseif event=='ROLE_SELECT' and detail:find('accepted=1',1,true) then
            receipts[tonumber(detail:match('player=(%d+)'))]=detail:match('role=(CH_%d+)')
        elseif event=='INPUT' and detail:find('source=injected',1,true) then
            local id=tonumber(detail:match('player=(%d+)'))
            if detail:find('mask=0 ',1,true) then released[id]=true
            else headings[id]=tonumber(detail:match('heading=(%d+)')) end
        elseif tracking and event=='HIT_RESOLVED' and detail:match(' moving=1 ') and detail:match(' relation=enemy ') then
            local id=tonumber(detail:match(' source=(%d+)'))
            if id and id<=2 and detail:match(' spell=(SP_%d+)')==starter[selections[ctx.round()][id]] then
                moving_hits[id]=detail:match('key=(%S+)')
            end
        end
    end
end
return Check
