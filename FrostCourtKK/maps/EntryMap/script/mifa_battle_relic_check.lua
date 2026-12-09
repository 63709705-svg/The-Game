-- Ordinary expedition, complete release pool, native Y3 buttons, attack and rescue.
local Relics=require 'mifa_relics'
local Shock=require 'mifa_shock_stride_check'
local Check={}
-- These four cards leave the measured attack damage and movement speed unchanged in this room.
local neutral={RL_006=true,RL_007=true,RL_008=true,RL_014=true}

function Check.start(ctx)
    local count=ctx.expected_players
    local suite=arg.lua_mifa_chest_check
    return require('mifa_native_scenario').start(ctx,suite:upper(),300,function(wait,await,check,owners)
        local room=require('mifa_native_relic_expedition')(ctx,wait,await,owners,'BATTLE_RELIC_TEST',neutral)
        room.start(1)
        ctx.record('BATTLE_RELIC_TEST_CATALOG','cards='..table.concat(Relics.order,','))
        room.open('shock',{'RL_010'})
        Shock.run(ctx,wait,await,check,count,function()room.capture('shock',true) end)
        if count>1 then
            room.open('aid',count==3 and {'RL_011','RL_011'} or {'RL_011'})
            require('mifa_rescue_power_check').run(ctx,wait,await,check,count,function()room.capture('aid',true) end)
        else
            room.open('scroll',{'RL_016'})
            room.open('extra',{},true)
            room.capture('aid')
        end
        room.defeat_and_return()
        room.start(2)
        Shock.restart(ctx,check,count)
        for seat=1,count do
            local h=ctx.combat.hero(seat)
            local stacks=h.build.rescue_power_stacks or 0
            local shock=ctx.growth.has_relic(seat,'RL_010')
            local aid=ctx.growth.has_relic(seat,'RL_011')
            ctx.record('BATTLE_RELIC_TEST_RESTART',('seat=%d shock=%d aid=%d stacks=%d rescues=%d')
                :format(seat,shock and 1 or 0,aid and 1 or 0,stacks,ctx.rescue.state().remaining))
            check('restart_relics_p'..seat,not shock and not aid and stacks==0 and ctx.rescue.state().remaining==2)
        end
        room.capture('final')
    end)
end
return Check
