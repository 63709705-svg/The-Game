-- All draws use native Y3 randomness. The two-owner fixture also fixes the two natural chest offers.
local Suite={}
local RELIC='RL_018'
local function seed_for(face)
    for i=1,4096 do
        local seed=20261206+i*7919
        y3.game.set_random_seed(seed)
        if GameAPI.get_random_int(1,100)==face then return seed end
    end
    error('unavailable Y3 roll '..face)
end

function Suite.start(ctx)
    local suite=arg.lua_mifa_chest_check
    local count=ctx.expected_players
    local duo=count==2
    return require('mifa_native_scenario').start(ctx,suite:upper(),240,function(wait,await,check,owners)
        local g,v,c=ctx.growth,ctx.choice_view,ctx.combat
        local function capture(stage)
            if arg.lua_mifa_capture~='yes' then return end
            -- The native screenshot reads a presented frame after the simulation and HUD update.
            wait(12)
            y3.player.with_local(function(p)
                if stage~='item' then
                    local state=g.state()
                    local hud=ctx.growth_view.inspect()
                    assert(hud.label_visible and hud.xp_text==('经验 %d / %d'):format(state.xp,state.threshold),'stale XP HUD '..stage)
                    ctx.record('SHARD_HEAL_FRAME',('stage=%s viewer=%d hp=%.4f xp=%d threshold=%d'):format(
                        stage,p:get_id(),c.hero(p:get_id()).unit:get_hp(),state.xp,state.threshold))
                end
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(suite,ctx.run,p:get_id(),stage),1280,720)
            end)
            wait(8)
        end
        local function place(seat,x,y)
            local u=c.hero(seat).unit
            u:stop();u:set_point(ctx.point(x,y),false)
        end
        owners('ready',function()local m=ctx.round_view.inspect().meta;return m and m.status=='ready' end)
        owners('roles',function(seat)return ctx.role_selection.chosen(seat) or ctx.round_view.test_native_click('CH_001') end)
        await(ctx.role_selection.ready,100,'camp roles');wait(6)
        owners('depart',function(seat)return seat~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,90,'enter expedition')
        ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false);c.set_autocast(false)
        for _,enemy in ipairs(c.enemies()) do c.remove(enemy,'shard_heal_field') end
        local saved=y3.math.get_random_seed()
        local seeds={[15]=seed_for(15),[16]=seed_for(16)}
        y3.game.set_random_seed(saved)
        ctx.record('SHARD_HEAL_CATALOG','cards='..table.concat(require('mifa_relics').order,','))
        ctx.record('SHARD_HEAL_SEEDS',('hit=%d miss=%d expected_hit=15 expected_miss=16'):format(seeds[15],seeds[16]))
        local box_count=0
        local function acquire(target)
            while not g.has_relic(target,RELIC) do
                box_count=box_count+1
                assert(box_count<=count)
                place(1,0,0)
                if duo then place(2,-500,450) end
                ctx.seek_next_chest()
                await(function()return ctx.chest.target()~=nil end,45,'natural box')
                local b=ctx.chest.target()
                assert(b.source=='natural' and b.id=='ob014_'..box_count)
                local previous=y3.math.get_random_seed()
                local chest_seed=require('mifa_relic_offer_seed').for_owner(ctx,target,RELIC)
                y3.game.set_random_seed(chest_seed)
                ctx.record('SHARD_HEAL_CHEST_SEED',('chest=%s target=%d seed=%d'):format(b.id,target,chest_seed))
                place(1,b.x,b.y+75)
                await(function()return not ctx.chest.target() end,20,'collect box')
                y3.game.set_random_seed(previous)
                wait(6)
                local picks,rewards={},{}
                for seat=1,count do
                    local s=g.choice_state(seat)
                    rewards[seat]=s.reward_id
                    for _,card in ipairs(s.choices) do
                        if card.id==RELIC and seat==target then picks[seat]=RELIC;break end
                        if not picks[seat] and card.id~=RELIC and card.id~='RL_016' then picks[seat]=card.id end
                    end
                    assert(picks[seat],'missing legal ordinary fallback')
                end
                assert(picks[target]==RELIC,'seed did not produce its ordinary native offer')
                owners('view_'..box_count,function(seat)
                    local s,u=g.choice_state(seat),v.inspect()
                    if not u.visible or u.reward_id~=s.reward_id or u.visible_button_count~=#s.choices then return false end
                    local ids={}
                    for i,card in ipairs(s.choices) do
                        if not u.buttons[i].visible or u.buttons[i].id~=card.id then return false end
                        ids[i]=card.id
                    end
                    ctx.record('SHARD_HEAL_PANEL',('player=%d chest=%s reward=%s options=%s pick=%s')
                        :format(seat,b.id,s.reward_id,table.concat(ids,','),picks[seat]))
                    return true
                end)
                if picks[target]==RELIC and target==1 then capture('item') end
                local frame=0
                owners('pick_'..box_count,function(seat)
                    frame=frame+1
                    local s,u=g.choice_state(seat),v.inspect()
                    if s.reward_id~=rewards[seat] then return true end
                    if s.submitted then return s.selected==picks[seat] end
                    if u.revision==s.revision and (frame-1)%10==0 then
                        for i,card in ipairs(s.choices) do if card.id==picks[seat] then v.test_native_click(i);break end end
                    end
                    return false
                end)
                await(function()return not g.paused() end,60,'box confirmed')
            end
        end
        local function find(id)
            for _,orb in ipairs(g.orbs()) do if orb.id==id then return orb end end
        end
        local function pickup(stage,winner,face,missing,equal,screenshot)
            -- The previous pickup's notice lasts 1.5 seconds and the XP popup lasts one second.
            if arg.lua_mifa_capture=='yes' then wait(50) end
            local killer=duo and 3-winner or 1
            for seat=1,count do place(seat,-900,seat*200) end
            local source
            for _,p in ipairs({{0,0},{500,-380},{-440,190},{100,-600}}) do
                source=ctx.enemies.spawn(p[1],p[2],{kind='EN_001',fixture=true,stationary=true,hp=10})
                if source then break end
            end
            assert(source,'test enemy')
            source.unit:set_point(ctx.point(0,0),false)
            source.unit:kill_by(c.hero(killer).unit)
            await(function()return source.xp_orb_id and find(source.xp_orb_id) end,15,'real shard')
            local orb=assert(find(source.xp_orb_id))
            wait(2)
            local before,total={},g.state().total
            for seat=1,count do
                local unit=c.hero(seat).unit
                local maximum=unit:get_attr('最大生命')
                unit:set_hp(maximum-(seat==winner and missing or 12))
                before[seat]=unit:get_hp()
                local distance=equal and 140 or seat==winner and 90 or 190
                place(seat,orb.x+(seat==1 and -distance or distance),orb.y)
                ctx.record('SHARD_HEAL_START',('stage=%s shard=%s seat=%d winner=%d killer=%d source=%d distance=%d held=%d before=%.4f max=%.4f xp=%d')
                    :format(stage,orb.id,seat,winner,killer,source.id,distance,g.has_relic(seat,RELIC) and 1 or 0,before[seat],maximum,total))
            end
            local function rejected(seat,phase,reason)
                local ok,why=g.try_pickup(orb.id,seat)
                ctx.record('SHARD_HEAL_REPLAY',('stage=%s phase=%s seat=%d shard=%s accepted=%d reason=%s')
                    :format(stage,phase,seat,orb.id,ok and 1 or 0,tostring(why)))
                assert(not ok and why==reason)
            end
            if duo then rejected(3-winner,'contested','another_collector') end
            local ok,why=g.try_pickup(orb.id,winner)
            assert(ok and why=='attracting')
            for seat=1,count do rejected(seat,'flying','in_flight') end
            await(function()local o=find(orb.id);return o and o.collector==winner and o.flight_remaining==1 end,10,'real attraction flight')
            local previous=y3.math.get_random_seed()
            y3.game.set_random_seed(seeds[face])
            ctx.record('SHARD_HEAL_EXPECT',('stage=%s shard=%s player=%d seed=%d face=%d'):format(stage,orb.id,winner,seeds[face],face))
            await(function()return not find(orb.id) end,3,'shard arrival')
            for seat=1,count do rejected(seat,'settled','gone') end
            for seat=1,count do
                local unit=c.hero(seat).unit
                local actual=unit:get_hp()
                local gain=seat==winner and g.has_relic(seat,RELIC) and face<=15 and math.min(1,unit:get_attr('最大生命')-before[seat]) or 0
                ctx.record('SHARD_HEAL_RESULT',('stage=%s shard=%s seat=%d before=%.4f after=%.4f gain=%.4f xp_before=%d xp_after=%d')
                    :format(stage,orb.id,seat,before[seat],actual,actual-before[seat],total,g.state().total))
                assert(math.abs(actual-before[seat]-gain)<.02 and g.state().total==total+orb.amount,'health or XP '..stage)
            end
            y3.game.set_random_seed(previous)
            check('settled_'..stage,true)
            if screenshot then capture(stage) end
        end
        if duo then
            acquire(1)
            check('first_owner',g.has_relic(1,RELIC) and not g.has_relic(2,RELIC))
            pickup('nonowner',2,15,6,false)
            acquire(2)
            check('both_owners',g.has_relic(1,RELIC) and g.has_relic(2,RELIC))
            pickup('tie',1,15,8,true,true)
            pickup('nearer',2,15,8,false,true)
            pickup('miss',1,16,8,true)
        else
            pickup('nonowner',1,15,6,false)
            acquire(1)
            pickup('hit',1,15,8,false,true)
            pickup('miss',1,16,8,false)
            pickup('cap',1,15,.5,false,true)
            pickup('full',1,15,0,false,true)
        end
        check('clear',#g.orbs()==0 and not g.paused())
    end)
end
return Suite
