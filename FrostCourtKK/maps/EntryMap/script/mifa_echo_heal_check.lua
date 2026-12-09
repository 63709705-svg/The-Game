local Check={}
local Potions=require 'mifa_potions'
local Relics=require 'mifa_relics'

function Check.run(ctx,room,wait,await,check,count,capture)
    local c,g=ctx.combat,ctx.growth
    local h1=c.hero(1)
    local function sample(stage,picker,missing)
        room.park()
        local enemy=room.spawn()
        room.place(enemy,1000,-350)
        local saved=y3.math.get_random_seed()
        local seed=20261207
        while Potions.roll(seed,enemy.round,enemy.id,enemy.life)>50 do seed=seed+1 end
        y3.game.set_random_seed(seed)
        enemy.unit:kill_by(h1.unit)
        await(function()return enemy.xp_orb_id end,25,'echo potion physical drop')
        y3.game.set_random_seed(saved)
        local id=enemy.xp_orb_id..'.potion'
        local bottle
        for _,p in ipairs(g.potions()) do if p.id==id then bottle=p;break end end
        assert(bottle,id)
        wait(2)
        local before={}
        for seat=1,count do
            local h=c.hero(seat)
            h.unit:set_hp(h.unit:get_attr('最大生命')-missing[seat])
            c.health_changed(h)
            before[seat]=h.unit:get_hp()
            ctx.record('ECHO_BEFORE',('stage=%s bottle=%s picker=%d seat=%d hp=%.6f max=%.6f objectives=%d echo=%d share=%d bonus=%d')
                :format(stage,id,picker,seat,before[seat],h.unit:get_attr('最大生命'),h.build.relic_objectives or 0,
                    g.has_relic(seat,'RL_012') and 1 or 0,g.has_relic(seat,'RL_007') and 1 or 0,Relics.healing_bonus(h.build)))
        end
        room.place(c.hero(picker),bottle.x,bottle.y)
        assert(g.try_pickup_potion(id,picker))
        local gain=c.hero(picker).unit:get_hp()-before[picker]
        for seat=1,count do
            local h=c.hero(seat)
            local after=h.unit:get_hp()
            local ok,reason=g.try_pickup_potion(id,seat)
            ctx.record('ECHO_AFTER',('stage=%s bottle=%s seat=%d hp=%.6f actual=%.6f replay=%s')
                :format(stage,id,seat,after,after-before[seat],reason))
            local expected=seat==picker and math.min(missing[picker],20*(1+Relics.healing_bonus(h.build)/100))
                or math.min(missing[seat],g.has_relic(picker,'RL_007') and gain/2 or 0)
            check('echo_'..stage..'_p'..seat,not ok and reason=='gone' and math.abs(after-before[seat]-expected)<.001)
        end
        if stage=='two' and capture then capture() end
        room.park()
    end
    local function objective(id,n)
        room.park()
        ctx.seek_echo_objective(id)
        if id=='EV_002' then
            await(function()return ctx.seal.state().phase=='active' end,12,'echo seal opens')
            for _,m in ipairs(ctx.seal.state().targets) do
                local target=m.actor
                room.place(h1,m.x-84,m.y)
                for _=1,10 do
                    if not c.alive(target) then break end
                    local shot=assert(c.cast(h1,target))
                    await(function()return shot.resolved end,20,'echo seal spell')
                end
            end
            assert(ctx.seal.state().phase=='success','echo seal success')
        else
            local spores=ctx.chest_spores
            await(function()return spores.state().phase=='active' end,12,'echo spores open')
            for _=1,4*count+1 do
                local state=spores.state()
                if state.phase=='success' then break end
                local marks=state.targets
                for seat=1,math.min(count,#marks) do room.place(c.hero(seat),marks[seat].x,marks[seat].y) end
                wait(1)
            end
            assert(spores.state().phase=='success','echo spores success')
        end
        local receipt={event=id,round=ctx.round(),tick=ctx.tick()}
        for seat=1,count do assert(c.hero(seat).build.relic_objectives==n) end
        g.on_event_success(receipt)
        for seat=1,count do check('echo_objective_'..n..'_p'..seat,c.hero(seat).build.relic_objectives==n) end
        ctx.record('ECHO_OBJECTIVE',('id=%s objectives=%d source=world replay=unchanged'):format(id,n))
        room.park()
        room.drain('echo_event'..n)
    end
    room.open('pre',count==1 and {'RL_013'} or {'RL_007','RL_012'})
    sample('base',1,{60,45,2})
    objective('EV_002',1)
    sample('before',1,{60,45,2})
    if count>1 then sample('early_owner',2,{60,45,2}) end
    room.open('echo',count==1 and {'RL_012'} or {'RL_012','RL_007'})
    sample('retro',1,{60,45,2})
    objective('EV_001',2)
    sample('two',1,{60,45,2})
    sample('cap',1,{10,45,0})
    room.park()
end

function Check.restart(ctx,check,count)
    for seat=1,count do
        local b=ctx.combat.hero(seat).build
        check('echo_reset_p'..seat,not ctx.growth.has_relic(seat,'RL_012') and
            (b.relic_objectives or 0)==0 and Relics.healing_bonus(b)==0)
    end
end
return Check
