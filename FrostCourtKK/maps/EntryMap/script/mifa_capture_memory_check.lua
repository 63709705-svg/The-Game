-- UAC-supervised same-camp screenshot controls. This module has no ordinary gameplay entry.
local Check={}
local WIDTH,HEIGHT=1280,720
local function clock() return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp())))) end

function Check.start(ctx)
    require('mifa_native_scenario').start(ctx,'RESOURCE',650,function(wait,await,check)
        await(function() return ctx.training.state(1).can_start end,240,'prepare isolated camp')
        assert(#ctx.roster()==1 and ctx.expected_players==1 and arg.lua_mifa_capture=='yes')
        assert(arg.lua_mifa_meta_profile=='T'..ctx.run)
        local hero=assert(ctx.hero(1))
        local id,hp=hero:get_id(),hero:get_hp()
        local function camp()
            assert(ctx.round()==1 and ctx.training.phase()=='prepare' and ctx.training.state(1).can_start)
            local profile=ctx.account.snapshot(1).profile
            assert(profile.balance==0 and profile.revision==0 and ctx.hero(1)==hero and hero:get_id()==id and hero:get_hp()==hp)
            assert(#ctx.combat.enemies()==0 and #ctx.combat.projectiles()==0 and #ctx.growth.orbs()==0)
        end
        local function delay(seconds)
            local start=clock()
            repeat wait(1) until clock()-start>=seconds*1000000000
        end
        local function hold(stage,block,arm)
            camp()
            collectgarbage('collect')
            local identity=('stage=%s cycle=0 phase=prepare block=%d sink=%s'):format(stage,block,arm)
            local t=clock()
            ctx.record('MEMDIAG_POINT',identity..(' lua_kib=%.3f counter_ns=%d'):format(collectgarbage('count'),t))
            delay(4)
            camp()
            ctx.record('MEMDIAG_POINT_END',identity..' counter_ns='..clock())
        end
        camp()
        y3.game.set_game_speed(1)
        delay(10)
        ctx.record('RESOURCE_SCREEN_BEGIN',('width=%d height=%d blocks=8 pairs=4 warm_captures=0 counter_ns=%d'):format(WIDTH,HEIGHT,clock()))
        for pair,first in ipairs({'capture','idle','capture','idle'}) do
            local interval=pair<=2 and 2 or 10
            for slot=1,2 do
                local arm=slot==1 and first or (first=='idle' and 'capture' or 'idle')
                local n=2*pair+slot-2
                hold('screen_before',n,arm)
                for shot=1,3 do
                    if shot>1 then delay(interval) end
                    local file=('screenmem_%s_b%02d_%d'):format(ctx.run,n,shot)
                    local start=clock()
                    if arm=='capture' then
                        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',file,WIDTH,HEIGHT)
                    end
                    ctx.record('RESOURCE_SCREEN_REQUEST',('block=%d pair=%d sink=%s n=%d interval=%d width=%d height=%d file=%s before_ns=%d after_ns=%d')
                        :format(n,pair,arm,shot,interval,WIDTH,HEIGHT,file..'.png',start,clock()))
                end
                hold('screen_early',n,arm)
                delay(16)
                hold('screen_settled',n,arm)
            end
        end
        -- The last block captures its three frames; compare the same camp once
        -- 60+ wall seconds elapse after the final real request.
        delay(40)
        hold('screen_idle_tail',9,'idle')
        check('screen_camp_unchanged',true,('hero=%d hp=%.2f files=12 round=%d'):format(id,hp,ctx.round()))
    end)
end
return Check

