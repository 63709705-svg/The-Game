-- Normal expeditions, natural chest, real enemy XP, native owner submissions.
local Check={}
local Build=require 'mifa_spell_build'
local Common=require 'mifa_common_upgrades'
local Seed=require 'mifa_relic_offer_seed'
local function offers(s)
    local out={}
    for i,c in ipairs(s.choices) do
        out[i]=('%s:%d:%d:%s:%s'):format(c.id,c.tier or 0,c.omen_guaranteed and 1 or 0,tostring(c.roll or '-'),tostring(c.delta or 0))
    end
    return table.concat(out,',')
end
local function quality_seed(duo)
    local saved=y3.math.get_random_seed()
    for i=1,16000 do
        local seed=20261206+i*7919
        y3.game.set_random_seed(seed)
        local first=GameAPI.get_random_int(0,999)
        if first>=970 then
            for n=1,5 do GameAPI.get_random_int(0,n%2==1 and 5 or 999) end
            local other=GameAPI.get_random_int(0,999)
            if not duo or other>=970 then
                y3.game.set_random_seed(saved)
                return seed,first,other
            end
        end
    end
    y3.game.set_random_seed(saved)
    error('no reproducible natural high rarity draw')
end
function Check.start(ctx)
    local count,c,g,v=ctx.expected_players,ctx.combat,ctx.growth,ctx.choice_view
    ctx.record('OMEN_CATALOG','cards='..table.concat(require('mifa_relics').order,','))
    local duo=count==2
    local suite=arg.lua_mifa_chest_check
    local replies={}
    require('mifa_native_scenario').start(ctx,suite:upper(),280,function(wait,await,check,owners)
        local function capture(label)
            if arg.lua_mifa_capture~='yes' then return end
            wait(12)
            y3.player.with_local(function(p)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(suite,ctx.run,p:get_id(),label),1280,720)
            end)
            wait(5)
        end
        local function place(seat,x,y)
            local u=c.hero(seat).unit
            u:stop();u:set_point(ctx.point(x,y),false)
        end
        owners('ready',function()local m=ctx.round_view.inspect().meta;return m and m.status=='ready' end)
        owners('roles',function(seat)return ctx.role_selection.chosen(seat) or ctx.round_view.test_native_click('CH_001') end)
        await(ctx.role_selection.ready,100,'camp roles')
        wait(6)
        if duo then
            local function camp(name,action)
                owners(name,function(seat)return seat~=1 or ctx.round_view.test_native_click(action) end)
                wait(5)
            end
            camp('research','research')
            for i=1,3 do camp('study_'..i,'change_study') end
            camp('buy_rank','buy')
            owners('bought',function(seat)local m=ctx.round_view.inspect().meta;return m.reroll_rank==(seat==1 and 1 or 0) and m.balance==0 end)
            camp('prepare','prepare')
        end
        owners('depart',function(seat)return seat~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,90,'enter expedition')
        ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false);c.set_autocast(false)
        for _,enemy in ipairs(c.enemies()) do c.remove(enemy,'omen_field') end
        for seat=1,count do
            local ok,card=c.apply_upgrade(c.hero(seat),'UG_013',4)
            assert(ok and card.delta==8 and Build.effective_bonus(c.hero(seat).build,'UG_013')==10)
            ctx.record('OMEN_LUCK_SETUP',('seat=%d role=CH_001 trait=2 card=UG_013 tier=4 delta=8 raw=10'):format(seat))
        end
        local seed,first,other=quality_seed(duo)
        ctx.record('OMEN_QUALITY_SEED',('seed=%d first=%d other=%d'):format(seed,first,other))
        local function level_up(target)
            local s=g.state()
            assert(s.level+1==target and not g.paused())
            place(1,-850,-650)
            if duo then place(2,-1050,650) end
            local xp_factor=100+Build.effective_bonus(c.hero(1).build,'UG_012')
            local needed=math.ceil(((s.threshold-s.xp)*100-s.xp_remainder)/(6*xp_factor))
            for i=1,needed do
                local a
                for _,p in ipairs({{350,120},{500,-380},{-440,190},{100,-600},{550,480}}) do
                    a=ctx.enemies.spawn(p[1],p[2],{kind='EN_005',hp=10,stationary=true,fixture=true})
                    if a then break end
                end
                assert(a,'real enemy for XP')
                a.unit:set_point(ctx.point(0,0),false)
                a.unit:kill_by(c.hero(1).unit)
            end
            await(function()return #g.orbs()==needed end,25,'all normal enemy drops')
            wait(2)
            local prior=y3.math.get_random_seed()
            for i,orb in ipairs(g.orbs()) do
                place(1,orb.x,orb.y)
                if i==needed and (target==4 or target==8) then
                    y3.game.set_random_seed(seed)
                    ctx.record('OMEN_SEEDED_PICKUP',('level=%d seed=%d shard=%s'):format(target,seed,orb.id))
                end
                local ok,reason=g.try_pickup(orb.id,1)
                assert(ok and reason=='picked','physical shard not settled '..tostring(reason))
            end
            y3.game.set_random_seed(prior)
            assert(g.paused() and g.state().level==target)
        end
        local function visible(seat,s)
            local u=v.inspect()
            if not u.visible or u.submitted or u.reward_id~=s.reward_id or u.revision~=s.revision or u.visible_button_count~=#s.choices then return end
            for i,card in ipairs(s.choices) do
                if not u.buttons[i].visible or u.buttons[i].id~=card.id then return end
                if card.tier and card.category~='spell_upgrade' and not u.buttons[i].caption:find(Common.names[card.tier],1,true) then return end
            end
            return u
        end
        local function panel(label)
            owners('show_'..label,function(seat)
                local s=g.choice_state(seat)
                if not s.reward_id or s.submitted then return true end
                local u=visible(seat,s)
                if not u then return false end
                local b=c.hero(seat).build
                local guarantee=s.omen_option~=nil and s.omen_option~='none'
                local subtitle=u.subtitle or ''
                if guarantee and not subtitle:find('圣遗保底',1,true) then return false end
                ctx.record('OMEN_PANEL',('stage=%s seat=%d level=%d kind=%s batch=%s reward=%s rev=%d raw=%g luck=%g count=%d due=%d marked=%s subtitle=%s cards=%s'):
                    format(label,seat,s.level,s.kind,s.batch_id,s.reward_id,s.revision,Build.raw_bonus(b,'UG_013'),Build.effective_bonus(b,'UG_013'),
                        s.omen_count or 0,s.omen_due and 1 or 0,s.omen_option or 'none',subtitle:gsub('%s','_'),offers(s)))
                return true
            end)
        end
        local function choose(seat,s)
            if s.kind=='relic' then return seat==1 and 'RL_020' or 'RL_014' end
            if s.kind~='level' then return s.choices[1].id end
            if s.omen_option then return s.omen_option end
            if s.level==5 or s.level==13 then
                for _,card in ipairs(s.choices) do if card.category=='new_spell' then return card.id end end
            end
            if s.level==4 or s.level==8 then return s.choices[1].id end
            for _,card in ipairs(s.choices) do if card.category=='spell_level' then return card.id end end
            for _,card in ipairs(s.choices) do if card.id~='UG_013' and card.id~='UG_012' then return card.id end end
            return s.choices[1].id
        end
        local function pick(label,who)
            local original,wanted,before,peer_before={},{},{},{}
            local function stock(seat,id)
                local b=c.hero(seat).build
                if Common.cards[id] then return Common.bonus(b,id) end
                if id:match('^SP_') then return Build.spell_level(b,id) end
                if id:match('^RL_') then return g.has_relic(seat,id) and 1 or 0 end
                return b[id] or 0
            end
            for seat=1,count do
                local s=g.choice_state(seat)
                if (not who or seat==who) and s.reward_id and not s.submitted then
                    original[seat]=s;wanted[seat]=choose(seat,s)
                    before[seat]=stock(seat,wanted[seat])
                    if duo then peer_before[seat]=stock(3-seat,wanted[seat]) end
                end
            end
            wait(5)
            local frame=0
            owners('pick_'..label,function(seat)
                local previous=original[seat]
                if not previous then return true end
                if replies[previous.reward_id] then return replies[previous.reward_id]==wanted[seat] end
                local s=g.choice_state(seat)
                if s.reward_id~=previous.reward_id or s.submitted then return false end
                local u=visible(seat,s)
                frame=frame+1
                if u and (frame-1)%10==0 then
                    for i,card in ipairs(s.choices) do
                        if card.id==wanted[seat] then v.test_native_click(i);break end
                    end
                end
                return false
            end)
            for seat=1,count do
                local s,id=original[seat],wanted[seat]
                if s and s.kind=='level' then
                    ctx.record('OMEN_GAIN',('stage=%s seat=%d reward=%s option=%s before=%g after=%g peer_before=%g peer_after=%g'):
                        format(label,seat,s.reward_id,id,before[seat],stock(seat,id),peer_before[seat] or -1,duo and stock(3-seat,id) or -1))
                end
            end
            return original,wanted
        end
        local function chest()
            place(1,0,0)
            if duo then place(2,-500,450) end
            ctx.seek_next_chest()
            await(function()return ctx.chest.target()~=nil end,45,'natural chest')
            local box=ctx.chest.target()
            assert(box.id=='ob014_1' and box.source=='natural')
            local saved=y3.math.get_random_seed()
            local chosen
            for i=1,1024 do
                local trial=20261206+i*7919
                y3.game.set_random_seed(trial)
                if Seed.for_owner(ctx,1,'RL_020')==trial and (not duo or Seed.for_owner(ctx,2,'RL_014')==trial) then chosen=trial;break end
            end
            y3.game.set_random_seed(assert(chosen))
            ctx.record('OMEN_CHEST_SEED',('chest=%s seed=%d'):format(box.id,chosen))
            place(1,box.x,box.y+75)
            await(function()return ctx.chest.target()~=box end,24,'chest contact')
            y3.game.set_random_seed(saved)
            panel('chest');capture('item');pick('chest')
            assert(not g.paused() and g.has_relic(1,'RL_020'))
        end
        local function reroll()
            local old,teammate=g.choice_state(1),g.choice_state(2)
            local replay={round=old.round,batch_id=old.batch_id,reward_id=old.reward_id,revision=old.revision,option=old.choices[1].id,origin='ui'}
            wait(6)
            owners('redraw_native',function(seat)return seat==2 or v.test_native_click('reroll') end)
            await(function()return g.choice_state(1).revision==old.revision+1 end,40,'native redraw not accepted')
            owners('stale_submission',function(seat)
                if seat==1 then
                    ctx.record('OMEN_OLD_INPUT',('reward=%s option=%s revision=%d'):format(replay.reward_id,replay.option,replay.revision))
                    y3.sync.send('mifa_choice',replay)
                end
                return true
            end)
            await(function()return replies.stale_offer end,30,'old revision not rejected')
            panel('redraw');capture('redraw')
            local peer=g.choice_state(2)
            check('peer_original',peer.reward_id==teammate.reward_id and peer.revision==teammate.revision and offers(peer)==offers(teammate))
            pick('redraw_owner',1)
            owners('repeat_owner',function(seat)return seat==2 or v.test_repeat() end)
            await(function()return replies.already_submitted end,30,'same submission not acknowledged')
            pick('redraw_peer',2)
        end
        for level=2,14 do
            level_up(level)
            local label='level'..level
            panel(label)
            if level==4 then capture('positive_luck')
            elseif level==8 then capture('four')
            elseif level==9 then capture('five')
            elseif level==10 then capture('six')
            elseif level==14 then capture('ten') end
            if duo and level==9 then reroll() else pick(label) end
            local child=0
            while g.paused() do
                child=child+1
                assert(child<=4,'unresolved child reward')
                local sub=label..'_child'..child
                panel(sub);pick(sub)
            end
            if level==4 then chest() end
        end
        check('complete',g.state().level==14 and g.has_relic(1,'RL_020') and (not duo or not g.has_relic(2,'RL_020')))
    end)
    return function(event,detail)
        if event=='CHOICE_INPUT_SYNC' then
            local reason=detail:match('reason=(%S+)')
            if reason=='applied' then replies[detail:match('reward=(%S+)')]=detail:match('option=(%S+)')
            elseif reason=='already_submitted' or reason=='stale_offer' then replies[reason]=true end
        end
    end
end
return Check
