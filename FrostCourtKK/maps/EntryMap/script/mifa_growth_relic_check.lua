-- Ordinary expedition pickups and shared objectives, with native owner selection on every card.
local Relics=require 'mifa_relics'
local Echo=require 'mifa_echo_heal_check'
local Peril=require 'mifa_peril_xp_check'
local neutral={RL_001=true,RL_002=true,RL_003=true,RL_006=true,RL_010=true,RL_022=true}
local excluded={UG_001=true,UG_002=true,UG_004=true,UG_011=true,UG_012=true}
local Check={}

function Check.start(ctx)
    local suite=arg.lua_mifa_chest_check
    local count,g=ctx.expected_players,ctx.growth
    return require('mifa_native_scenario').start(ctx,suite:upper(),400,function(wait,await,check,owners)
        local room=require('mifa_native_relic_expedition')(ctx,wait,await,owners,'GROWTH_RELIC_TEST',neutral)
        local batch=0
        function room.drain(stage)
            g.activate_pending()
            while g.paused() do
                batch=batch+1
                assert(batch<=30,'unexpected reward queue length')
                local picks={}
                for seat=1,count do
                    local s=g.choice_state(seat)
                    assert(s.kind~='relic','unexpected physical chest during '..stage)
                    for _,card in ipairs(s.choices) do
                        if not excluded[card.id] then picks[seat]=card.id;break end
                    end
                    assert(picks[seat],'no neutral reward in '..stage)
                end
                room.choose(stage..'_'..batch,picks)
                g.activate_pending()
            end
        end
        room.start(1)
        ctx.record('GROWTH_RELIC_TEST_CATALOG','cards='..table.concat(Relics.order,','))
        Echo.run(ctx,room,wait,await,check,count,function()room.capture('echo',true) end)
        if count==1 then
            room.open('mend',{'RL_018'})
        else
            room.open('peril',{'RL_013'})
            room.open('mend',{'RL_018'})
        end
        Peril.run(ctx,wait,await,check,count,room,function()room.capture('peril',true) end)
        if count==1 then
            room.open('scroll',{'RL_016'})
            room.open('extra',{},true)
        end
        room.defeat_and_return()
        room.start(2)
        Echo.restart(ctx,check,count)
        local s=g.state()
        for seat=1,count do
            local h=ctx.combat.hero(seat)
            local echo,peril=g.has_relic(seat,'RL_012'),g.has_relic(seat,'RL_013')
            ctx.record('GROWTH_RELIC_TEST_RESTART',('seat=%d echo=%d peril=%d objectives=%d total=%d remainder_bp=%d'):format(
                seat,echo and 1 or 0,peril and 1 or 0,h.build.relic_objectives or 0,s.total,s.xp_remainder_bp))
            check('restart_p'..seat,not echo and not peril and (h.build.relic_objectives or 0)==0 and s.total==0 and s.xp_remainder_bp==0)
        end
        room.capture('final')
    end)
end
return Check
