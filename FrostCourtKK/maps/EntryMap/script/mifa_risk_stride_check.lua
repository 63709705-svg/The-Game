-- Real unarmored melee hits and periodic healing drive each health threshold.
-- Each speed measurement covers 20 battle ticks on native units off-road.
local Check={}
local Seed=require 'mifa_relic_offer_seed'


function Check.start(ctx)
    local c,g,v=ctx.combat,ctx.growth,ctx.choice_view
    local suite,count=arg.lua_mifa_chest_check,ctx.expected_players
    local heal_followup
    require('mifa_native_scenario').start(ctx,suite:upper(),210,function(wait,await,check,owners)
        local target
        local function place(actor,x,y)
            actor.unit:stop()
            actor.unit:set_point(ctx.point(x,y),false)
        end
        local function spawn(x,y,hp)
            for _,p in ipairs({{500,-380},{-440,190},{100,-600},{550,480},{650,0},{-600,-450}}) do
                local enemy=ctx.enemies.spawn(p[1],p[2],{kind='EN_001',hp=hp,stationary=true,fixture=true})
                if enemy then place(enemy,x,y);return enemy end
            end
            error('missing native cast target')
        end
        local function capture(label)
            if arg.lua_mifa_capture~='yes' then return end
            y3.player.with_local(function(p)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(suite,ctx.run,p:get_id(),label),1280,720)
            end)
        end
        local function start(round)
            owners('ready_'..round,function()
                local m=ctx.round_view.inspect().meta
                return ctx.round()==round and m and m.status=='ready'
            end)
            owners('role_'..round,function(seat) return ctx.role_selection.chosen(seat) or ctx.round_view.test_native_click('CH_001') end)
            await(ctx.role_selection.ready,100,'camp role')
            wait(6)
            owners('depart_'..round,function(seat) return seat~=1 or ctx.round_view.test_native_click('start') end)
            await(function()return ctx.training.phase()=='battle' end,95,'battle')
            ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false);c.set_autocast(false)
            for _,enemy in ipairs(c.enemies()) do c.remove(enemy,'risk_stride_setup') end
            target=spawn(1550,-600,10000)
        end
        local function return_to_camp()
            c.set_autocast(false)
            place(target,0,-90)
            for seat=1,count do
                local h=c.hero(seat)
                place(h,0,0);assert(c.melee(target,h,1000,220))
            end
            await(function()return ctx.training.phase()=='result' and ctx.training.state(1).can_return end,220,'normal defeat')
            wait(6)
            owners('return',function(seat)return seat~=1 or ctx.round_view.test_native_click('return') end)
            await(function()return ctx.round()==2 and ctx.training.phase()=='prepare' end,120,'return to camp')
        end
        local function chest()
            place(c.hero(1),0,0)
            if count==2 then place(c.hero(2),-500,360) end
            ctx.seek_next_chest()
            await(function()return ctx.chest.target()~=nil end,40,'natural chest')
            local box=ctx.chest.target()
            assert(box.source=='natural')
            local wanted={'RL_003','RL_014'}
            local saved=y3.math.get_random_seed()
            local seed
            for i=1,2048 do
                local trial=20261206+i*7919
                y3.game.set_random_seed(trial)
                if Seed.for_owner(ctx,1,wanted[1])==trial and (count==1 or Seed.for_owner(ctx,2,wanted[2])==trial) then seed=trial;break end
            end
            y3.game.set_random_seed(assert(seed))
            place(c.hero(1),box.x,box.y+75)
            await(function()return ctx.chest.target()~=box end,40,'chest pickup')
            y3.game.set_random_seed(saved)
            wait(6)
            local rewards={}
            for seat=1,count do rewards[seat]=g.choice_state(seat).reward_id end
            owners('panel',function(seat)
                local s,u=g.choice_state(seat),v.inspect()
                if not u.visible or s.kind~='relic' or u.reward_id~=s.reward_id or u.revision~=s.revision then return false end
                local cards={}
                for i,card in ipairs(s.choices) do
                    if not u.buttons[i].visible or u.buttons[i].id~=card.id then return false end
                    cards[i]=card.id
                end
                ctx.record('RISK_PANEL',('seat=%d reward=%s chest=%s cards=%s wanted=%s'):format(seat,s.reward_id,box.id,table.concat(cards,','),wanted[seat]))
                return true
            end)
            wait(5);capture('item');wait(4)
            local frame=0
            owners('take',function(seat)
                local s,u=g.choice_state(seat),v.inspect()
                if s.reward_id~=rewards[seat] or s.submitted then return true end
                frame=frame+1
                if s.revision==u.revision and (frame-1)%10==0 then
                    for i,card in ipairs(s.choices) do if card.id==wanted[seat] then v.test_native_click(i);break end end
                end
                return false
            end)
            assert(not g.paused() and g.has_relic(1,'RL_003'))
        end
        local function coords(h)
            local p=h.unit:get_point()
            return p:get_x(),p:get_y()
        end
        local function lane()
            for seat=1,count do place(c.hero(seat),1000,seat==1 and -350 or -680) end
            place(target,-200,-600)
        end
        local function melee(label,seat,health)
            local h=c.hero(seat)
            local x,y=coords(h)
            place(target,x+80,y)
            local before=h.unit:get_hp()
            local raw=before-health
            local prior=h.unit:get_attr('移动速度')
            local ok,reason,key=c.melee(target,h,raw,112)
            assert(raw>0 and ok and reason=='applied','melee '..label)
            ctx.record('RISK_HIT',('stage=%s seat=%d key=%s enemy=%d before=%.8f after=%.8f max=%.8f raw=%.8f speed0=%.6f speed1=%.6f held=%d road=%.6f'):
                format(label,seat,key,target.id,before,h.unit:get_hp(),h.unit:get_attr('最大生命'),raw,
                    prior,h.unit:get_attr('移动速度'),g.has_relic(seat,'RL_003') and 1 or 0,ctx.road.state(h).bonus))
        end
        local function cross(boundary)
            for seat=1,count do
                local h=c.hero(seat)
                local edge=h.unit:get_attr('最大生命')*boundary/100
                melee('above'..boundary,seat,edge+1)
                melee('exact'..boundary,seat,edge)
                melee('below'..boundary,seat,edge-1)
            end
        end
        local function walk(stage)
            lane();wait(4)
            for seat=1,count do
                local h=c.hero(seat)
                local _,y=coords(h)
                h.unit:move_to_pos(ctx.point(2100,y))
            end
            await(function()
                for seat=1,count do if coords(c.hero(seat))<1040 then return false end end
                return true
            end,28,'native movement '..stage)
            wait(3)
            for n=0,20 do
                for seat=1,count do
                    local h=c.hero(seat)
                    local x,y=coords(h)
                    ctx.record('RISK_WALK',('stage=%s seat=%d n=%d x=%.8f y=%.8f hp=%.8f max=%.8f speed=%.8f held=%d road=%.6f'):
                        format(stage,seat,n,x,y,h.unit:get_hp(),h.unit:get_attr('最大生命'),h.unit:get_attr('移动速度'),
                            g.has_relic(seat,'RL_003') and 1 or 0,ctx.road.state(h).bonus))
                end
                if stage=='down20' and n==10 then capture('walk') end
                if n<20 then wait(1) end
            end
            for seat=1,count do c.hero(seat).unit:stop() end
        end
        start(1);lane();wait(25);walk('baseline')
        chest();lane();wait(25);walk('acquired')
        for _,boundary in ipairs({60,40,20}) do
            cross(boundary)
            walk('down'..boundary)
        end
        for seat=1,count do
            local h=c.hero(seat)
            assert(c.apply_upgrade(h,'UG_002',4) and h.regen==4)
        end
        for _,boundary in ipairs({20,40,60,100}) do
            await(function()
                for seat=1,count do
                    local unit=c.hero(seat).unit
                    local hp,maximum=unit:get_hp(),unit:get_attr('最大生命')
                    if (boundary==100 and hp<maximum) or (boundary~=100 and hp<=maximum*boundary/100) then return false end
                end
                return true
            end,550,'natural healing to '..boundary)
            walk(boundary==100 and 'full' or 'up'..boundary)
        end
        if count==2 then
            local followed={}
            for seat=1,count do melee('same_prep',seat,19) end
            heal_followup=function(seat)
                if followed[seat] then return end
                followed[seat]=true
                melee('same_heal_hit',seat,19)
            end
            await(function() return followed[1] and followed[2] end,24,'same-tick heal and hit')
            heal_followup=nil
            return_to_camp();start(2);lane();wait(25)
            for seat=1,count do melee('restart_low',seat,19) end
            walk('restart')
        end
        capture('final');wait(5)
        check('complete',c.alive(target) and not g.paused())
    end)
    -- Read native speed synchronously from the existing heal receipt, before
    -- the next battle step can refresh a stale health-dependent speed.
    return function(event,detail)
        if event~='HERO_REGEN' then return end
        local seat=tonumber(detail:match('player=(%d+)'))
        local h=c.hero(seat)
        ctx.record('RISK_HEAL',('seat=%d hp=%.8f max=%.8f speed=%.8f held=%d road=%.6f'):
            format(seat,h.unit:get_hp(),h.unit:get_attr('最大生命'),h.unit:get_attr('移动速度'),
                g.has_relic(seat,'RL_003') and 1 or 0,ctx.road.state(h).bonus))
        if heal_followup then heal_followup(seat) end
    end
end
return Check
