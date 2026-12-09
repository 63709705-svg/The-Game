-- Two connected Y3 owners inspect the same synchronized shard and their own rendered gem.
local Check={}
function Check.start(ctx)
    local growth,combat,enemies=ctx.growth,ctx.combat,ctx.enemies
    local awards={}
    local function find(id)
        for _,orb in ipairs(growth.orbs()) do if orb.id==id then return orb end end
    end
    local function place(unit,x,y)
        unit:stop()
        unit:set_point(ctx.point(x,y),false)
    end
    local function spawn(kind,x,y)
        for _,xy in ipairs({{x,y},{700,0},{-600,200},{300,650}}) do
            local actor=enemies.spawn(xy[1],xy[2],{kind=kind,fixture=true,stationary=true,hp=10})
            if actor then place(actor.unit,x,y);return actor end
        end
        error('no_fixture_spawn')
    end
    local function frame(stage,orb,unit,capture)
        local state=find(orb.id)
        local receipt=awards[orb.id]
        local pos=unit and unit:get_point()
        y3.player.with_local(function(owner)
            local seat=owner:get_id()
            local visible,sx,sy=ctx.growth_view.inspect_orb(orb.id)
            ctx.record('SHARDPAIR_FRAME',('stage=%s seat=%d id=%s collector=%d x=%.3f y=%.3f target_x=%.3f target_y=%.3f visible=%d screen_x=%.3f screen_y=%.3f width=%.1f height=%.1f wall_ns=%s total=%d')
                :format(stage,seat,orb.id,state and state.collector or receipt and receipt.player or 0,
                    state and state.x or receipt and receipt.x or orb.x,state and state.y or receipt and receipt.y or orb.y,
                    pos and pos:get_x() or 0,pos and pos:get_y() or 0,visible and 1 or 0,sx,sy,
                    y3.ui.get_window_width(),y3.ui.get_window_height(),tostring(python.debug_ns_timestamp()),growth.state().total))
            if capture and arg.lua_mifa_capture=='yes' then
                local file=('shardpair_%s_p%d_%s'):format(ctx.run,seat,stage)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',file,1280,720)
            end
        end)
    end
    local function reached(orb,seat)
        local state=find(orb.id)
        return state and state.collector==seat
    end
    require('mifa_native_scenario').start(ctx,'SHARDPAIR',135,function(wait,await,check,owners)
        local function drop(kind,x,y,killer)
            local enemy=spawn(kind,x,y)
            enemy.unit:kill_by(killer)
            await(function() return enemy.xp_orb_id and find(enemy.xp_orb_id) end,8,'drop_missing')
            return find(enemy.xp_orb_id)
        end
        owners('two_real_owners',function() return #ctx.roster()==2 and ctx.round_view.inspect().visible end)
        owners('start',function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function() return ctx.training.phase()=='battle' end,100,'no_battle')
        enemies.set_spawning(false);enemies.set_ai(false);combat.set_autocast(false)
        for _,e in ipairs(combat.enemies()) do combat.remove(e,'shard_setup') end
        local a,b=assert(combat.hero(1)),assert(combat.hero(2))
        check('native_seats',a.player:get_id()==1 and b.player:get_id()==2 and a.unit~=b.unit)
        place(a.unit,-370,-100);place(b.unit,-370,100)
        local shard=drop('EN_001',200,0,a.unit)
        place(a.unit,shard.x-241,shard.y);place(b.unit,shard.x+241,shard.y)
        wait(16)
        if arg.lua_mifa_capture=='yes' then
            -- Both clients encode a PNG at each stage. Leave enough wall time between requests.
            y3.game.set_game_speed(.04)
            ctx.record('SHARDPAIR_CAPTURE_RATE','wall_scale=0.04 simulation_hz=20')
            wait(3)
        end
        frame('ground',shard,a.unit,true)
        check('outside_ground',not find(shard.id).collector and growth.state().total==0)
        -- Both seats used to leave this shard on the ground at precisely this distance.
        place(a.unit,shard.x-210,shard.y);place(b.unit,shard.x+210,shard.y)
        await(function() return reached(shard,1) end,5,'equal_distance_tie')
        frame('lock',shard,a.unit)
        local before=a.unit:get_point()
        a.unit:move_to_pos(ctx.point(before:get_x(),before:get_y()+440))
        place(b.unit,shard.x+8,shard.y)
        wait(1)
        frame('step1',shard,a.unit)
        wait(1)
        frame('flight1',shard,a.unit,true)
        local first=assert(find(shard.id))
        wait(1)
        frame('step3',shard,a.unit)
        wait(1)
        frame('flight2',shard,a.unit,true)
        local second=assert(find(shard.id))
        check('locked_in_flight',first.collector==1 and second.collector==1 and first.x~=second.x
            and growth.state().total==0 and not growth.try_pickup(shard.id,2))
        wait(1)
        frame('step5',shard,a.unit)
        await(function() return awards[shard.id] end,6,'missing_arrival')
        a.unit:stop()
        frame('arrival',shard,a.unit,true)
        if arg.lua_mifa_capture=='yes' then wait(2);y3.game.set_game_speed(1) end
        local arrival=awards[shard.id]
        check('moving_arrival_once',arrival.player==1 and math.abs(arrival.y-before:get_y())>1
            and #growth.orbs()==0 and growth.state().total==4 and not growth.try_pickup(shard.id,1))
        if arg.lua_mifa_capture=='yes' then
            require('mifa_shard_popup_capture').run(ctx,wait,shard.x-50,shard.y-60)
            if arg.lua_mifa_pickup_layers=='yes' then
                require('mifa_shard_popup_layers').run(ctx,wait,shard.x-50,shard.y-60)
            end
        end

        place(a.unit,-450,-100);place(b.unit,-450,100)
        local pending=drop('EN_001',200,0,a.unit)
        local trigger=drop('EN_005',900,0,a.unit)
        place(a.unit,pending.x-148,pending.y)
        await(function() return reached(pending,1) end,8,'no_flight_before_choice')
        place(b.unit,trigger.x,trigger.y)
        await(growth.paused,5,'no_choice')
        local frozen=assert(find(pending.id))
        local time=ctx.tick()
        frame('paused',pending,a.unit)
        wait(14)
        local held=assert(find(pending.id))
        check('choice_holds_flight',awards[trigger.id] and frozen.x==held.x and frozen.y==held.y
            and ctx.tick()==time and growth.state().total==10)
        owners('both_choose',function() return ctx.choice_view.test_native_click(1) end)
        await(function() return not growth.paused() end,45,'choice_not_closed')
        frame('resume',pending,a.unit)
        await(function() return awards[pending.id] end,10,'pending_lost')
        check('resume_one_credit',growth.state().total==14 and not growth.try_pickup(pending.id,1))

        place(a.unit,-440,-80);place(b.unit,-440,150)
        local ghost_shard=drop('EN_001',200,0,b.unit)
        local attacker=spawn('EN_001',-300,-80)
        a.unit:kill_by(attacker.unit)
        await(function() return a.ghost_unit~=nil end,12,'no_native_ghost')
        local ghost=a.ghost_unit
        place(ghost,ghost_shard.x-210,ghost_shard.y)
        await(function() return reached(ghost_shard,1) end,6,'ghost_no_lock')
        ghost:move_to_pos(ctx.point(ghost_shard.x-210,ghost_shard.y+360))
        await(function() return awards[ghost_shard.id] end,10,'ghost_no_credit')
        check('ghost_tracks_avatar',awards[ghost_shard.id].player==1 and a.ghost_unit==ghost
            and math.abs(awards[ghost_shard.id].y-ghost_shard.y)>1 and growth.state().total==18)

        place(ghost,-420,0);place(b.unit,-420,200)
        local relay=drop('EN_001',300,0,b.unit)
        place(ghost,relay.x-140,relay.y)
        await(function() return reached(relay,1) end,8,'no_initial_owner')
        wait(1)
        local mid=assert(find(relay.id))
        place(b.unit,mid.x+100,mid.y)
        assert(combat.leave_seat(1,'shard_fixture_leave'))
        await(function() return reached(relay,2) end,6,'no_reassignment')
        frame('relayed',relay,b.unit)
        await(function() return awards[relay.id] end,9,'reassignment_lost')
        check('reassign_at_current_position',awards[relay.id].player==2 and growth.state().total==22
            and not growth.try_pickup(relay.id,1))
        place(b.unit,-420,180)
        local orphan=drop('EN_001',300,0,b.unit)
        place(b.unit,orphan.x-150,orphan.y)
        await(function() return reached(orphan,2) end,8,'no_flight_to_clear')
        b.unit:kill_by(attacker.unit)
        await(function() return ctx.training.phase()=='result' end,160,'result_not_saved')
        wait(5)
        frame('cleanup',orphan,nil)
        check('result_clears_flight',not awards[orphan.id] and #growth.orbs()==0 and growth.state().total==22
            and ctx.growth_view.inspect().orb_count==0 and not growth.try_pickup(orphan.id,2))
        owners('return_to_camp',function(id)
            return id~=ctx.training.state(id).host or ctx.round_view.test_native_click('return')
        end)
        await(function() return ctx.training.phase()=='prepare' end,80,'no_return')
        check('new_round_empty',growth.state().total==0 and #growth.orbs()==0 and ctx.growth_view.inspect().orb_count==0
            and not growth.try_pickup(orphan.id,2))
    end)
    return function(event,detail)
        if event=='XP_PICKUP' then
            local fields={}
            for k,v in detail:gmatch('([%w_]+)=([^%s]+)') do fields[k]=v end
            assert(not awards[fields.id],'double_credit_'..fields.id)
            awards[fields.id]={player=tonumber(fields.player),x=tonumber(fields.x),y=tonumber(fields.y)}
        end
    end
end
return Check
