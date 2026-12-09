-- Use the expedition's owner buttons for every attunement and relic. Only the
-- grind up to each spell threshold and natural chest spawn time are advanced.
local Check={}
local Build=require 'mifa_spell_build'
local Seed=require 'mifa_relic_offer_seed'
local ORB,VORTEX,FIRE,ICE='SP_003','SP_013','EL_1','EL_4'

function Check.start(ctx)
    local c,g,v,count=ctx.combat,ctx.growth,ctx.choice_view,ctx.expected_players
    local suite=arg.lua_mifa_chest_check
    local replies={}
    require('mifa_native_scenario').start(ctx,suite:upper(),260,function(wait,await,check,owners)
        local function place(actor,x,y)
            actor.unit:stop()
            actor.unit:set_point(ctx.point(x,y),false)
        end
        local function spawn(x,y,hp)
            for _,p in ipairs({{500,-380},{-440,190},{100,-600},{550,480},{650,0},{-600,-450}}) do
                local a=ctx.enemies.spawn(p[1],p[2],{kind='EN_001',hp=hp,stationary=true,fixture=true})
                if a then place(a,x,y);return a end
            end
            error('no native target')
        end
        local function capture(name)
            if arg.lua_mifa_capture=='yes' then
                y3.player.with_local(function(p)
                    GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(suite,ctx.run,p:get_id(),name),1280,720)
                end)
            end
        end
        local function stats(stage)
            for seat=1,count do
                local h=c.hero(seat)
                local b=c.spell_stats(h,ORB)
                local orb=h.build.attunements and h.build.attunements[ORB] or {}
                local vortex=h.build.attunements and h.build.attunements[VORTEX] or {}
                ctx.record('TUNE_BUILD',('stage=%s seat=%d held=%d count=%d bonus=%d level=%d orb=%s vortex=%s'):
                    format(stage,seat,g.has_relic(seat,'RL_001') and 1 or 0,b.attunement_count,b.element_damage_bonus_pct,
                        b.spell_level,#orb>0 and table.concat(orb,',') or 'none',#vortex>0 and table.concat(vortex,',') or 'none'))
            end
        end
        local function start(round)
            owners('ready_'..round,function()
                local m=ctx.round_view.inspect().meta
                return ctx.round()==round and m and m.status=='ready'
            end)
            owners('role_'..round,function(seat)return ctx.role_selection.chosen(seat) or ctx.round_view.test_native_click('CH_001') end)
            await(ctx.role_selection.ready,100,'roles')
            wait(6)
            owners('depart_'..round,function(seat)return seat~=1 or ctx.round_view.test_native_click('start') end)
            await(function()return ctx.training.phase()=='battle' end,100,'start new battle')
            ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false);c.set_autocast(false)
            for _,e in ipairs(c.enemies()) do c.remove(e,'attune_setup') end
            stats('start')
        end
        local function finish()
            local e=spawn(0,-90,1000)
            for seat=1,count do
                local h=c.hero(seat)
                place(h,0,0)
                assert(c.melee(e,h,1000,220))
            end
            await(function()return ctx.training.phase()=='result' and ctx.training.state(1).can_return end,220,'ordinary defeat result')
            wait(6)
            owners('return_camp',function(seat)return seat~=1 or ctx.round_view.test_native_click('return') end)
            await(function()return ctx.round()==2 and ctx.training.phase()=='prepare' end,120,'return to second camp')
        end
        local function level(spell,n)
            for seat=1,count do
                local h=c.hero(seat)
                while Build.spell_level(h.build,spell)<n do assert(c.apply_upgrade(h,spell)) end
            end
        end
        local function choose(label,kind,desired,image)
            await(function()return g.choice_state(1).kind==kind end,50,'expected '..label)
            wait(5)
            local requests={}
            for seat=1,count do
                local s=g.choice_state(seat)
                requests[seat]={round=s.round,batch_id=s.batch_id,reward_id=s.reward_id,
                    option=desired[seat] or desired[1],revision=s.revision,origin='ui'}
            end
            owners('panel_'..label,function(seat)
                local s,u=g.choice_state(seat),v.inspect()
                if not u.visible or u.reward_id~=s.reward_id or u.revision~=s.revision or u.kind~=kind then return false end
                local cards={}
                for i,card in ipairs(s.choices) do
                    if not u.buttons[i].visible or u.buttons[i].id~=card.id then return false end
                    cards[i]=card.id
                end
                ctx.record('TUNE_PANEL',('stage=%s seat=%d reward=%s kind=%s spell=%s node=%d options=%s wanted=%s'):
                    format(label,seat,s.reward_id,kind,s.spell_id or 'none',s.node or 0,table.concat(cards,','),requests[seat].option))
                return true
            end)
            if image then capture(image);wait(5) end
            local frame=0
            owners('pick_'..label,function(seat)
                local req=requests[seat]
                local s,u=g.choice_state(seat),v.inspect()
                if s.reward_id~=req.reward_id or s.submitted then return true end
                frame=frame+1
                if u.reward_id==req.reward_id and (frame-1)%10==0 then
                    for i,card in ipairs(s.choices) do if card.id==req.option then v.test_native_click(i);break end end
                end
                return false
            end)
            await(function()return not g.paused() end,60,'choose '..label)
            return requests
        end
        local function attune(label,spell,node,element)
            level(spell,node)
            for seat=1,count do assert(g.on_spell_level(seat,spell,node-1,node)) end
            g.activate_pending()
            return choose(label,'attune',{element})
        end
        local function replay(requests,reason)
            owners('resend_'..reason,function(seat)
                y3.sync.send('mifa_choice',requests[seat])
                return true
            end)
            await(function()
                for seat=1,count do
                    if not replies[reason..requests[seat].reward_id] then return false end
                end
                return true
            end,50,'replay receipt '..reason)
            stats(reason)
        end
        local function chest(round)
            place(c.hero(1),0,0)
            for seat=2,count do place(c.hero(seat),-500,seat*180) end
            ctx.seek_next_chest()
            await(function()return ctx.chest.target()~=nil end,40,'natural chest')
            local box=ctx.chest.target()
            assert(box.source=='natural')
            local desired={'RL_001','RL_014'}
            local saved=y3.math.get_random_seed()
            local seed
            for i=1,2048 do
                local trial=20261206+i*7919
                y3.game.set_random_seed(trial)
                local valid=true
                for seat=1,count do
                    if Seed.for_owner(ctx,seat,desired[seat])~=trial then valid=false;break end
                end
                if valid then seed=trial;break end
            end
            y3.game.set_random_seed(assert(seed))
            place(c.hero(1),box.x,box.y+75)
            await(function()return ctx.chest.target()~=box end,32,'chest opens')
            y3.game.set_random_seed(saved)
            choose('chest'..round,'relic',desired,round==1 and 'item' or nil)
            stats('took')
        end
        local function measure(stage,burn)
            local native={}
            for seat=1,count do place(c.hero(seat),-160,seat==1 and 0 or -430) end
            wait(3)
            for seat=1,count do
                local h=c.hero(seat)
                local e=spawn(0,seat==1 and 0 or -430,1200)
                native[seat]={owner=h,target=e,initial=e.unit:get_hp(),base=e.unit:get_attr('移动速度')}
            end
            for _,n in ipairs(native) do n.shot=assert(c.cast_spell(n.owner,ORB,n.target)) end
            await(function()
                for _,n in ipairs(native) do if not n.shot.resolved then return false end end
                return true
            end,35,'real orb contact '..stage)
            for seat,n in ipairs(native) do
                local e,shot=n.target,n.shot
                assert(shot.hit_actor==e)
                local state=c.elements.state(e)
                local s=state.burns[1]
                assert((s~=nil)==burn)
                n.next=s and s.next_tick
                n.hp=e.unit:get_hp()
                ctx.record('TUNE_HIT',('stage=%s seat=%d enemy=%d key=%s level=%d elements=%s bonus=%d before=%.9f after=%.9f state=%d slow=%g base=%.6f speed=%.6f knock=%.6f'):
                    format(stage,seat,e.id,shot.key,shot.snapshot.spell_level,table.concat(shot.snapshot.elements,',')~='' and table.concat(shot.snapshot.elements,',') or 'none',
                        shot.snapshot.element_damage_bonus_pct,n.initial,n.hp,s and s.id or 0,state.slow_percent,n.base,e.unit:get_attr('移动速度'),
                        state.last_knock and state.last_knock.distance or 0))
            end
            if burn then
                for pulse=1,3 do
                    for seat,n in ipairs(native) do
                        local due=n.next+10*(pulse-1)
                        await(function()return ctx.tick()>=due end,18,'burn clock')
                        assert(ctx.tick()==due)
                        local hp=n.target.unit:get_hp()
                        ctx.record('TUNE_BURN_HP',('stage=%s seat=%d enemy=%d hit=%s pulse=%d before=%.9f after=%.9f'):
                            format(stage,seat,n.target.id,n.shot.key,pulse,n.hp,hp))
                        n.hp=hp
                    end
                    if stage=='two' and pulse==1 then capture('burn') end
                end
            end
            for _,n in ipairs(native) do c.remove(n.target,'attune_measurement_done') end
        end
        start(1)
        level(ORB,7)
        measure('plain',false)
        attune('orb_first',ORB,7,FIRE)
        stats('before_relic')
        measure('baseline',true)
        chest(1)
        measure('one',true)
        local old=attune('vortex_first',VORTEX,7,ICE)
        stats('two')
        if count==2 then replay(old,'already_submitted') end
        measure('two',true)
        if count==2 then
            attune('orb_second',ORB,14,ICE)
            stats('combo')
            measure('combo',true)
            finish()
            start(2)
            chest(2)
            replay(old,'wrong_round')
            level(ORB,7)
            measure('reset_zero',false)
            attune('reset_first',ORB,7,FIRE)
            stats('reset_one')
            measure('reset_one',true)
        end
        capture('final');wait(6)
        check('complete',not g.paused() and #c.enemies()==0)
    end)
    return function(event,detail)
        if event=='CHOICE_INPUT_SYNC' then
            local reason=detail:match('reason=(%S+)')
            if reason=='already_submitted' or reason=='wrong_round' then replies[reason..detail:match('reward=(%S+)')]=true end
        end
    end
end
return Check
