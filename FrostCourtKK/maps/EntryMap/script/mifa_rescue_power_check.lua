-- Measure the same native starter projectile before and after two real rescues.
local Suite={}
local Build=require 'mifa_spell_build'

function Suite.run(ctx,wait,await,check,count,capture)
    if count==1 then return end
    local c,rescue=ctx.combat,ctx.rescue
    local patient=c.hero(count)
    local function place(h,x,y)
        h.unit:stop()
        h.unit:set_point(ctx.point(x,y),false)
    end
    local function park()
        for seat=1,count do place(c.hero(seat),1000,-350-450*(seat-1)) end
    end
    local function enemy(x,y)
        for _,pos in ipairs({{500,-380},{-440,190},{100,-600},{550,480},{-650,290}}) do
            local actor=ctx.enemies.spawn(pos[1],pos[2],{kind='EN_001',hp=1000,stationary=true,fixture=true})
            if actor then place(actor,x,y);return actor end
        end
        error('no rescue test attacker')
    end
    local saved=y3.math.get_random_seed()
    local seeds={}
    for _,face in ipairs({1,100}) do
        for i=1,8192 do
            local seed=20261207+i*7919
            y3.game.set_random_seed(seed)
            if GameAPI.get_random_int(1,100)==face then seeds[face]=seed;break end
        end
        assert(seeds[face],'native critical roll')
    end
    y3.game.set_random_seed(saved)
    local baseline={}
    local function strikes(stage)
        park()
        for seat=1,count do
            local h=c.hero(seat)
            local stacks=(seat==1 and stage or count==3 and seat==2 and stage==2 and 1 or 0)
            local stats=c.spell_stats(h,'SP_003')
            check(('aid_stacks_%d_%d'):format(stage,seat),(h.build.rescue_power_stacks or 0)==stacks)
            if stage==0 then baseline[seat]=stats.damage end
            local p=h.unit:get_point()
            local foe=enemy(p:get_x()+80,p:get_y())
            for _,face in ipairs({100,1}) do
                local before,hits=foe.unit:get_hp(),foe.hits
                local shot=assert(c.cast_spell(h,'SP_003',foe))
                local previous=y3.math.get_random_seed()
                y3.game.set_random_seed(seeds[face])
                await(function()return foe.hits>hits end,20,'rescue projectile')
                y3.game.set_random_seed(previous)
                local after=foe.unit:get_hp()
                -- Fixtures keep the starter unranked with no other local damage upgrades.
                local normal=baseline[seat]*(1+stacks*.1)
                local expected=normal*(face==1 and (1.5+stacks*.3) or 1)
                ctx.record('AID_TEST_HIT',('stage=%d seat=%d foe=%d key=%s spell=SP_003 stacks=%d face=%d seed=%d before=%.6f after=%.6f base=%.6f')
                    :format(stage,seat,foe.id,shot.key,stacks,face,seeds[face],before,after,baseline[seat]))
                check(('aid_hit_%d_%d_%d'):format(stage,seat,face),math.abs(before-after-expected)<.03)
            end
            c.remove(foe,'aid_damage_measured')
        end
    end
    check('aid_initial_quota',rescue.state().remaining==2)
    for seat=1,count do
        local h=c.hero(seat)
        check('aid_owned_'..seat,ctx.growth.has_relic(seat,'RL_011')==(seat<count))
        assert(c.apply_upgrade(h,'UG_009',1))
        assert(Build.effective_bonus(h.build,'UG_009')>0 and Build.effective_bonus(h.build,'UG_009')<100)
    end
    strikes(0)
    for stage=1,2 do
        park()
        local life=patient.life
        local receipt=('r%d.rescue.p%d.l%d'):format(patient.round,patient.id,life)
        local function replay(phase)
            local ok,why=rescue.settle_power(receipt)
            ctx.record('AID_TEST_REPLAY',('stage=%d phase=%s receipt=%s accepted=%d reason=%s')
                :format(stage,phase,receipt,ok and 1 or 0,why))
            check('aid_replay_'..stage..'_'..phase,not ok and why=='no_pending_rescue')
        end
        local position=patient.unit:get_point()
        local foe=enemy(position:get_x()+30,position:get_y())
        local before=y3.math.get_random_seed()
        y3.game.set_random_seed(seeds[100])
        assert(c.melee(foe,patient,5000,160))
        y3.game.set_random_seed(before)
        await(function()return patient.ghost_unit end,20,'downed target ghost')
        c.remove(foe,'aid_target_downed')
        local mark=patient.ghost_unit:get_point()
        local function approach(seat,offset)
            place(c.hero(seat),mark:get_x()+offset,mark:get_y())
        end
        if stage==1 then
            approach(1,40)
            await(function()return rescue.state().targets[count].progress>=8 end,24,'partial rescue')
            approach(1,450)
            await(function()return rescue.state().targets[count].progress==0 end,12,'rescue interrupted')
            replay('interrupted')
        end
        approach(1,40)
        if count==3 then
            approach(2,90)
            if stage==1 then
                await(function()return rescue.state().targets[count].progress>=25 end,40,'cohelper present')
                approach(2,550)
            end
        end
        if stage==2 and capture then
            await(function()return rescue.state().targets[count].progress>=24 end,40,'rescue screenshot')
            capture()
        end
        await(function()return patient.life==life+1 and c.alive(patient) end,110,'rescue completed')
        check('aid_remaining_'..stage,rescue.state().remaining==2-stage)
        replay('already_paid')
        strikes(stage)
        await(function()return not patient.unit:has_state('无敌') end,45,'rescue shield expired')
    end
    park()
end
return Suite
