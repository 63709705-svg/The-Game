-- RL_006 uses ordinary chests, paid account research, enemy drops and native card inputs.
local Check={}
local Build=require 'mifa_spell_build'
local Seed=require 'mifa_relic_offer_seed'

function Check.start(ctx)
    local c,g,v=ctx.combat,ctx.growth,ctx.choice_view
    local suite,count=arg.lua_mifa_chest_check,ctx.expected_players
    local duo=count==2
    local replies={}
    ctx.record('LUCK_STORE_CATALOG','cards='..table.concat(require('mifa_relics').order,','))
    require('mifa_native_scenario').start(ctx,suite:upper(),270,function(wait,await,check,owners)
        local function capture(label)
            if arg.lua_mifa_capture=='yes' then
                y3.player.with_local(function(p)
                    GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(suite,ctx.run,p:get_id(),label),1280,720)
                end)
            end
        end
        local function place(actor,x,y)
            actor.unit:stop();actor.unit:set_point(ctx.point(x,y),false)
        end
        local function spawn()
            for _,p in ipairs({{350,120},{500,-380},{-440,190},{100,-600},{550,480}}) do
                local enemy=ctx.enemies.spawn(p[1],p[2],{kind='EN_005',hp=10,stationary=true,fixture=true})
                if enemy then return enemy end
            end
            error('no legal enemy spawn')
        end
        local function snapshot(label)
            for seat=1,count do
                local h=c.hero(seat)
                ctx.record('LUCK_STORE_STATE',('stage=%s seat=%d level=%d held=%d omen=%d saved=%d raw=%g luck=%g allowance=%d'):
                    format(label,seat,g.state().level,g.has_relic(seat,'RL_006') and 1 or 0,g.has_relic(seat,'RL_020') and 1 or 0,
                           c.spell_stats(h).saved_luck,Build.raw_bonus(h.build,'UG_013'),Build.effective_bonus(h.build,'UG_013'),h.build.reroll_allowance or 0))
            end
        end
        local function camp(name,action,all_seats)
            owners(name,function(seat)return (not all_seats and seat~=1) or ctx.round_view.test_native_click(action) end)
            wait(5)
        end
        local function start(round)
            owners('camp_'..round,function()
                local m=ctx.round_view.inspect().meta
                return ctx.round()==round and m and m.status=='ready'
            end)
            owners('roles_'..round,function(seat)return ctx.role_selection.chosen(seat) or ctx.round_view.test_native_click('CH_001') end)
            await(ctx.role_selection.ready,100,'camp role');wait(6)
            if round==1 then
                camp('research','research',true)
                for i=1,3 do camp('study'..i,'change_study',true) end
                camp('buy','buy',true)
                owners('rank',function()
                    local m=ctx.round_view.inspect().meta
                    return m.reroll_rank==1 and m.balance==0
                end)
                camp('prepare','prepare',true)
            end
            camp('depart_'..round,'start')
            await(function()return ctx.training.phase()=='battle' end,95,'ordinary expedition')
            ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false);c.set_autocast(false)
            for _,enemy in ipairs(c.enemies()) do c.remove(enemy,'luck_store_setup') end
        end
        local function level_up(target)
            local s=g.state()
            assert(s.level+1==target and not g.paused())
            place(c.hero(1),-850,-650)
            if duo then place(c.hero(2),-1050,650) end
            local pct=100+Build.effective_bonus(c.hero(1).build,'UG_012')
            local n=math.ceil(((s.threshold-s.xp)*100-s.xp_remainder)/(6*pct))
            for i=1,n do
                local enemy=spawn()
                place(enemy,0,0);enemy.unit:kill_by(c.hero(1).unit)
            end
            await(function()return #g.orbs()==n end,28,'ordinary enemy XP');wait(2)
            for _,orb in ipairs(g.orbs()) do
                place(c.hero(1),orb.x,orb.y)
                local ok,why=g.try_pickup(orb.id,1)
                assert(ok and why=='picked','physical shard '..tostring(why))
            end
            assert(g.paused() and g.state().level==target)
        end
        local function visible(seat,s)
            local u=v.inspect()
            if not u.visible or u.submitted or u.reward_id~=s.reward_id or u.revision~=s.revision or u.visible_button_count~=#s.choices then return end
            for i,card in ipairs(s.choices) do if not u.buttons[i].visible or u.buttons[i].id~=card.id then return end end
            return u
        end
        local function select_id(s)
            if s.kind=='level' then
                if s.level==5 then
                    for _,card in ipairs(s.choices) do if card.category=='new_spell' then return card.id end end
                end
                for _,card in ipairs(s.choices) do
                    if card.category~='new_spell' and card.id~='UG_013' and card.id~='UG_012' then return card.id end
                end
            end
            for _,card in ipairs(s.choices) do if card.id~='UG_013' and card.id~='UG_012' then return card.id end end
            error('could not hold baseline XP and luck constant')
        end
        local function panel(label,who)
            owners('panel_'..label,function(seat)
                local s=g.choice_state(seat)
                if (who and who~=seat) or not s.reward_id or s.submitted then return true end
                if not visible(seat,s) then return false end
                local ids={}
                for i,card in ipairs(s.choices) do ids[i]=card.id end
                ctx.record('LUCK_STORE_PANEL',('stage=%s seat=%d kind=%s reward=%s rev=%d rerolls=%d cards=%s'):
                    format(label,seat,s.kind,s.reward_id,s.revision,s.rerolls or -1,table.concat(ids,',')))
                return true
            end)
        end
        local function pick(label,wanted,who)
            local requests={}
            for seat=1,count do
                local s=g.choice_state(seat)
                if (not who or who==seat) and s.reward_id and not s.submitted then
                    requests[seat]={round=s.round,batch_id=s.batch_id,reward_id=s.reward_id,revision=s.revision,
                        option=wanted and wanted[seat] or select_id(s),origin='ui'}
                end
            end
            wait(4)
            local frame=0
            owners('take_'..label,function(seat)
                local req=requests[seat]
                if not req or replies[req.reward_id..'/applied'] then return true end
                local s=g.choice_state(seat)
                if s.reward_id~=req.reward_id or not visible(seat,s) then return false end
                frame=frame+1
                if (frame-1)%10==0 then
                    for i,card in ipairs(s.choices) do if card.id==req.option then v.test_native_click(i);break end end
                end
                return false
            end)
            return requests
        end
        local function chest(label,wanted)
            place(c.hero(1),0,0)
            if duo then place(c.hero(2),-500,450) end
            ctx.seek_next_chest()
            await(function()return ctx.chest.target()~=nil end,45,'natural chest')
            local box=ctx.chest.target()
            assert(box.source=='natural')
            local saved=y3.math.get_random_seed()
            local seed
            for i=1,2048 do
                local trial=20261206+i*7919
                y3.game.set_random_seed(trial)
                if Seed.for_owner(ctx,1,wanted[1])==trial and (not duo or Seed.for_owner(ctx,2,wanted[2])==trial) then seed=trial;break end
            end
            y3.game.set_random_seed(assert(seed))
            ctx.record('LUCK_STORE_CHEST',('stage=%s chest=%s seed=%d'):format(label,box.id,seed))
            place(c.hero(1),box.x,box.y+75)
            await(function()return ctx.chest.target()~=box end,40,'open natural chest')
            y3.game.set_random_seed(saved)
            panel(label)
            if label=='item' then capture('item');wait(5) end
            pick(label,wanted);snapshot(label)
            assert(not g.paused())
        end
        local function replay(req,label,reason)
            owners('send_'..label,function(seat)
                if seat==1 then
                    ctx.record('LUCK_STORE_REPLAY',('stage=%s reward=%s rev=%d option=%s'):format(label,req.reward_id,req.revision,req.option))
                    y3.sync.send('mifa_choice',req)
                end
                return true
            end)
            await(function()return replies[req.reward_id..'/'..reason] end,40,'expected sync '..reason)
            snapshot(label)
        end
        local function ordinary(level,label,redraw,repeat_input)
            level_up(level)
            panel(label)
            if not duo and level==14 then
                -- All three available spells already occupy this hand. A refused
                -- redraw leaves its original revision and the account charge intact.
                local original=g.choice_state(1)
                wait(5)
                owners('no_alternative',function()return v.test_native_click('reroll') end)
                await(function()return replies[original.reward_id..'/no_alternative'] end,40,'unchanged spell hand')
                local after=g.choice_state(1)
                check('unspent_spell_hand',after.revision==original.revision and after.rerolls==original.rerolls)
                snapshot('unspent')
            end
            if redraw then
                local s=g.choice_state(1)
                local old={round=s.round,batch_id=s.batch_id,reward_id=s.reward_id,revision=s.revision,option=s.choices[1].id,origin='ui'}
                wait(5)
                owners('redraw',function(seat)return seat~=1 or v.test_native_click('reroll') end)
                await(function()return g.choice_state(1).revision==s.revision+1 end,40,'paid redraw')
                replay(old,'stale','stale_offer');panel('redrawn')
            end
            local req=pick(label,nil,repeat_input and 1 or nil)
            if repeat_input then
                snapshot('accepted_once')
                replay(req[1],'duplicate','already_submitted')
                if duo then pick('waiting_peer',nil,2) end
            end
            snapshot(label)
            local children=0
            while g.paused() do
                children=children+1
                assert(children<=4,'unresolved child')
                local id=label..'_child'..children
                panel(id);pick(id);snapshot(id)
            end
        end
        start(1);snapshot('initial')
        ordinary(2,'pre_item')
        chest('item',{'RL_006','RL_014'})
        for level=3,(duo and 7 or 17) do
            local reroll_level=duo and 4 or 16
            ordinary(level,'level'..level,level==reroll_level,level==3)
            if level==(duo and 3 or 12) then capture('stack');wait(4) end
            if level==(duo and 5 or 7) then chest('omen',{'RL_020','RL_004'}) end
        end
        if duo then
            local enemy=spawn();place(enemy,0,-90)
            for seat=1,count do
                local h=c.hero(seat)
                place(h,0,0)
                for _=1,20 do
                    if not c.alive(h) then break end
                    assert(c.melee(enemy,h,1000,220))
                end
                assert(not c.alive(h),'did not reach normal defeat')
            end
            await(function()return ctx.training.phase()=='result' and ctx.training.state(1).can_return end,220,'normal defeat')
            wait(6);camp('return','return');start(2);snapshot('restart')
            ordinary(2,'restart_level')
        end
        capture('final');wait(4);check('complete',not g.paused())
    end)
    return function(event,detail)
        if event=='CHOICE_INPUT_SYNC' or event=='CHOICE_REROLL_SYNC' then
            local id,why=detail:match('reward=(%S+)'),detail:match('reason=(%S+)')
            replies[id..'/'..why]=true
        end
    end
end
return Check
