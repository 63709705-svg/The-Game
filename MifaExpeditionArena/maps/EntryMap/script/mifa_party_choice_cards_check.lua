-- Exercise the normal expedition reward model and each owner's native choice controls.
local Check={}

local function escaped(value)
    return tostring(value or ''):gsub('%%','%%25'):gsub('%s','%%20')
end

function Check.run(ctx,wait,await,check,owners,capture)
    local growth,combat,view=ctx.growth,ctx.combat,ctx.choice_view
    combat.set_autocast(false)
    ctx.enemies.set_spawning(false)
    ctx.enemies.set_ai(false)
    local collector=combat.hero(1)
    local center=collector.unit:get_point()
    local function enemy()
        for _,p in ipairs({{630,-360},{-440,190},{550,-380},{720,130},{-720,-220}}) do
            local e=ctx.enemies.spawn(p[1],p[2],{kind='EN_001',hp=4,fixture=true,stationary=true})
            if e then return e end
        end
        error('no open native spawn')
    end
    local finisher=enemy()
    local function earn_level(level)
        for _=1,24 do
            local before=growth.state().total
            local e=enemy()
            e.unit:set_point(center,false)
            e.unit:kill_by(collector.unit)
            await(function() return growth.state().total>before end,40,'native shard arrival')
            if growth.state().level==level then break end
        end
        await(function() return growth.state().level==level and growth.paused() and view.inspect().visible end,20,'native level cards')
    end
    earn_level(2)
    local tick=ctx.tick()
    local picks,first={1,2,3,2},{}
    for id=1,4 do
        local s=growth.choice_state(id)
        local card=s.choices[picks[id]]
        assert(s.kind=='level' and #s.choices==3 and card)
        first[id]={reward=s.reward_id,batch=s.batch_id,card=card.id,name=card.name}
    end
    for id=2,4 do assert(first[id].batch==first[1].batch and first[id].reward~=first[id-1].reward) end
    local function record_cards(id,label,s,ui)
        local names={}
        for index,button in ipairs(ui.buttons) do
            local c=s.choices[index]
            if not c or c.id~=button.id or not button.visible or button.name=='' or button.caption==''
                or button.description=='' or button.values=='' or not (button.image_visible or button.glyph_visible)
                or index>1 and button.x<=ui.buttons[index-1].x then return false end
            names[index]=button.id
        end
        ctx.record('ART_PARTY_CARDS',('label=%s viewer=%d batch=%s reward=%s tick=%d submitted=%d visible=%d hidden_buttons=%d ids=%s title=%s subtitle=%s members=%s')
            :format(label,id,s.batch_id,s.reward_id,ctx.tick(),ui.submitted and 1 or 0,ui.visible_button_count,ui.hidden_panel_visible_buttons,
                table.concat(names,','),escaped(ui.title),escaped(ui.subtitle),escaped(ui.members)))
        for i,b in ipairs(ui.buttons) do
            ctx.record('ART_PARTY_CARD',('label=%s viewer=%d slot=%d id=%s name=%s caption=%s value=%s description=%s icon=%s image=%d glyph=%d screen_x=%.2f screen_y=%.2f width=%d height=%d')
                :format(label,id,i,b.id,escaped(b.name),escaped(b.caption),escaped(b.values),escaped(b.description),tostring(b.image_id),
                    b.image_visible and 1 or 0,b.glyph_visible and 1 or 0,b.screen_x,b.screen_y,ui.width,ui.height))
        end
        return true
    end
    local function snapshot(label,number)
        owners('cards_'..label,function(id)
            local s,ui=growth.choice_state(id),view.inspect()
            local done=id<=number
            if not ui.visible or not growth.paused() or ctx.tick()~=tick or ui.batch_id~=s.batch_id or ui.reward_id~=s.reward_id
                or s.reward_id~=first[id].reward or s.submitted~=done or ui.submitted~=done or (done and s.selected~=first[id].card)
                or ui.visible_button_count~=(done and 0 or 3) or ui.hidden_panel_visible_buttons~=0 or #s.members~=4 then return false end
            for _,member in ipairs(s.members) do
                local selected=member.seat<=number
                if member.submitted~=selected or member.seat~=id and member.selected~=nil then return false end
                local display=('P%d%s %s'):format(member.seat,id==member.seat and '（你）' or '',selected and '已确认' or '选择中')
                if not ui.members or not ui.members:find(display,1,true) then return false end
            end
            if done and not ui.subtitle:find(first[id].name,1,true) then return false end
            return record_cards(id,label,s,ui)
        end)
        wait(3)
        capture(label)
        wait(16)
    end
    local function choose(id)
        owners('native_card_p'..id,function(viewer)
            return viewer~=id or view.test_native_click(picks[id])
        end)
    end
    snapshot('cards_open',0)
    choose(1)
    snapshot('only_p1_submitted',1)
    choose(2)
    choose(3)
    snapshot('waiting_for_p4',3)
    check('team_frozen_until_last',ctx.tick()==tick and growth.paused())
    choose(4)
    await(function() return not growth.paused() and ctx.tick()>tick end,50,'last owner resumes the battle')
    owners('all_four_resumed',function(id)
        local ui=view.inspect()
        return not ui.visible and ui.hidden_panel_visible_buttons==0 and #growth.queue(id)==0 and not growth.choice_state(id).active
    end)
    capture('all_resumed')
    wait(20)
    earn_level(3)
    check('second_pause_live',ctx.tick()>tick and growth.paused())
    wait(3)
    capture('second_choice')
    wait(18)
    for id=1,4 do combat.hero(id).unit:kill_by(finisher.unit) end
    await(function() return ctx.training.phase()=='result' end,200,'terminal transition cancels open cards')
    owners('choice_removed_on_defeat',function(id)
        local ui,round=view.inspect(),ctx.training.state(id)
        return round.result and round.result.reason=='all_down' and round.save_status=='saved' and not ui.visible
            and ui.hidden_panel_visible_buttons==0 and not ui.confirmation_visible and not growth.choice_state(id).active
    end)
    capture('clean_result')
    wait(16)
    owners('return_to_camp',function(id) return id~=1 or ctx.round_view.test_native_click('return') end)
    await(function() return ctx.round()==2 and ctx.training.phase()=='prepare' end,100,'next camp')
    local function clean(id)
        local ui,mix=view.inspect(),ctx.feedback.inspect()
        local state=growth.state()
        return not ui.visible and not ui.confirmation_visible and ui.hidden_panel_visible_buttons==0 and #growth.queue(id)==0
            and not growth.choice_state(id).active and not growth.paused() and state.level==1 and state.total==0 and mix.loops==0 and mix.demands==0
    end
    owners('camp_cleared_all_seats',clean)
    capture('clean_camp')
    wait(20)
    owners('start_again',function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
    await(function() return ctx.round()==2 and ctx.training.phase()=='battle' and ctx.tick()>3 end,80,'restart battle')
    owners('new_battle_cleared_all_seats',clean)
    capture('clean_restart')
    wait(20)
end
return Check
