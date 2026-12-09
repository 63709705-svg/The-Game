-- Native expedition checks. Chests, item rolls, player contact and movement all use production code.
local Check={}
local Potions=require 'mifa_potions'
local Relics=require 'mifa_relics'
local safe={RL_001=true,RL_002=true,RL_003=true,RL_006=true,RL_017=true,RL_019=true,RL_020=true,RL_022=true,RL_024=true}

function Check.start(ctx)
    local c,g=ctx.combat,ctx.growth
    local suite,count=arg.lua_mifa_chest_check,ctx.expected_players
    return require('mifa_native_scenario').start(ctx,suite:upper(),260,function(wait,await,check,owners)
        local room=require('mifa_native_relic_expedition')(ctx,wait,await,owners,'POTION_TEST',safe)
        local place,park,start,spawn,capture,choose,select_chest=room.place,room.park,room.start,room.spawn,room.capture,room.choose,room.open
        local function find(id)
            for _,p in ipairs(g.potions()) do if p.id==id then return p end end
        end
        local function drop(stage,hit)
            park()
            local e=spawn()
            place(e,1000,-350)
            local previous=y3.math.get_random_seed()
            local wanted=hit and 55 or 56
            local seed
            for trial=20261207,20281207 do
                if Potions.roll(trial,e.round,e.id,e.life)==wanted then seed=trial;break end
            end
            y3.game.set_random_seed(assert(seed))
            ctx.record('POTION_TEST_DEATH',('stage=%s actor=%d life=%d seed=%d face=%d'):format(stage,e.id,e.life,seed,wanted))
            e.unit:kill_by(c.hero(1).unit)
            await(function()return e.xp_orb_id end,25,'normal enemy death')
            y3.game.set_random_seed(previous)
            local id=e.xp_orb_id..'.potion'
            check('drop_'..stage,(find(id)~=nil)==hit)
            if hit then wait(2);return assert(find(id)) end
        end
        local levels=0
        local function clear_levels()
            while g.paused() do
                levels=levels+1
                assert(levels<6,'unexpected number of XP levels')
                local targets={}
                for seat=1,count do
                    local s=g.choice_state(seat)
                    assert(s.kind~='relic')
                    for _,card in ipairs(s.choices) do
                        if card.id~='UG_001' and card.id~='UG_002' and card.id~='UG_003' and card.id~='UG_004' and card.id~='UG_012' and card.category~='new_spell' then
                            targets[seat]=card.id;break
                        end
                    end
                    assert(targets[seat],'no neutral upgrade')
                end
                choose('xp'..levels,targets)
            end
        end
        local baseline={}
        start(1)
        ctx.record('POTION_TEST_CATALOG','cards='..table.concat(Relics.order,','))
        for seat=1,count do baseline[seat]=c.hero(seat).unit:get_attr('最大生命') end
        drop('miss',false)

        local last_id
        local function sample(stage,winner,missing,walk)
            local p=drop(stage,true)
            last_id=p.id
            local before,maxima={},{}
            for seat=1,count do
                local h=c.hero(seat)
                maxima[seat]=h.unit:get_attr('最大生命')
                h.unit:set_hp(maxima[seat]-(missing[seat] or 0))
                before[seat]=h.unit:get_hp()
                ctx.record('POTION_TEST_BEFORE',('stage=%s id=%s seat=%d hp=%.5f max=%.5f share=%d grow=%d'):format(stage,p.id,seat,before[seat],maxima[seat],
                    g.has_relic(seat,'RL_007') and 1 or 0,g.has_relic(seat,'RL_008') and 1 or 0))
            end
            local function replay(seat,phase,why)
                local ok,reason=g.try_pickup_potion(p.id,seat)
                ctx.record('POTION_TEST_REQUEST',('stage=%s phase=%s seat=%d id=%s ok=%d reason=%s'):format(stage,phase,seat,p.id,ok and 1 or 0,reason))
                assert(reason==why and ok==(why=='picked'),stage..' '..phase..' '..tostring(reason))
            end
            if walk then
                local h=c.hero(1)
                h.unit:set_hp(maxima[1])
                place(h,p.x,p.y)
                replay(1,'full_without_growth','no_collector')
                place(h,p.x-200,p.y)
                h.unit:set_hp(before[1])
                capture('field')
                local initial=h.unit:get_point()
                local function key(down)
                    y3.player.with_local(function(pl)if pl:get_id()==1 then ctx.set_local_key('W',down,'injected') end end)
                end
                key(true)
                await(function()return not find(p.id) end,70,'walking contact')
                key(false)
                local final=h.unit:get_point()
                ctx.record('POTION_TEST_WALK',('stage=%s id=%s x0=%.3f y0=%.3f x1=%.3f y1=%.3f x=%.3f y=%.3f'):
                    format(stage,p.id,initial:get_x(),initial:get_y(),final:get_x(),final:get_y(),p.x,p.y))
            else
                if stage=='full' then
                    place(c.hero(1),p.x,p.y)
                else
                    for seat=1,math.min(count,2) do
                        local dx=stage=='nearer' and (seat==2 and 15 or 70) or 45
                        place(c.hero(seat),p.x+dx,p.y)
                        local pos=c.hero(seat).unit:get_point()
                        ctx.record('POTION_TEST_DISTANCE',('stage=%s id=%s seat=%d x=%.5f y=%.5f bx=%.5f by=%.5f'):format(
                            stage,p.id,seat,pos:get_x(),pos:get_y(),p.x,p.y))
                    end
                end
                if count>1 and stage~='full' then replay(3-winner,'contested','another_collector') end
                replay(winner,'accept','picked')
            end
            for seat=1,count do replay(seat,'replay','gone') end
            local gain=math.min(20,maxima[winner]-before[winner])
            for seat=1,count do
                local u=c.hero(seat).unit
                local shared=g.has_relic(winner,'RL_007') and gain/2 or 0
                local healed=seat==winner and gain or math.min(shared,maxima[seat]-before[seat])
                local growth=seat==winner and g.has_relic(winner,'RL_008') and 40 or 0
                ctx.record('POTION_TEST_AFTER',('stage=%s id=%s seat=%d hp=%.5f max=%.5f'):format(stage,p.id,seat,u:get_hp(),u:get_attr('最大生命')))
                check(stage..'_p'..seat,math.abs(u:get_hp()-before[seat]-healed)<.02 and math.abs(u:get_attr('最大生命')-maxima[seat]-growth)<.02)
            end
            if stage=='full' then capture('effects') end
            park();wait(12);clear_levels()
        end
        sample('walk',1,{30,12,12},true)
        if count>1 then
            select_chest('share',count==3 and {'RL_007','RL_007'} or {'RL_007'})
            sample('shared',1,{10,18,0})
        end
        select_chest('grow',{'RL_008'})
        sample('tie',1,{10,18,12})
        if count>1 then sample('nearer',2,{18,10,12}) end
        sample('full',1,{0,20,12})
        select_chest('dodge',{'RL_009'})
        require('mifa_potion_dodge_check').run(ctx,wait,await,check,count)
        if count==1 then
            select_chest('scroll',{'RL_016'})
            select_chest('extra',{},true)
        end
        room.defeat_and_return()
        start(2)
        for seat=1,count do
            local h=c.hero(seat)
            local ok,why=g.try_pickup_potion(last_id,seat)
            ctx.record('POTION_TEST_RESTART',('seat=%d id=%s result=%s hp=%.5f max=%.5f original=%.5f remaining=%d'):format(seat,last_id,why,
                h.unit:get_hp(),h.unit:get_attr('最大生命'),baseline[seat],#g.potions()))
            check('restart_p'..seat,not ok and why=='gone' and #g.potions()==0 and h.unit:get_attr('最大生命')==baseline[seat] and
                not g.has_relic(seat,'RL_007') and not g.has_relic(seat,'RL_008') and not g.has_relic(seat,'RL_009'))
        end
        capture('final')
    end)
end
return Check
