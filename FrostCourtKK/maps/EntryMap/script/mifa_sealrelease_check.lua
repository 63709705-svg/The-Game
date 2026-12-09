local Check={save_backend=require('mifa_piercing_check').save_backend}

function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'SEALRELEASE',85,function(wait,await,check,owners)
        local combat,enemies,growth=ctx.combat,ctx.enemies,ctx.growth
        local function capture(stage)
            if arg.lua_mifa_capture~='yes' then return end
            y3.player.with_local(function(p)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',
                    ('sealrelease_%s_p%d_%s'):format(ctx.run,p:get_id(),stage),1280,720)
            end)
            wait(4)
        end
        owners('prepare',function() return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(5)
        owners('start',function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function() return ctx.training.phase()=='battle' end,80,'battle did not start')
        combat.set_autocast(false)
        enemies.set_spawning(false)
        enemies.set_ai(false)
        for _,actor in ipairs(enemies.targets()) do combat.remove(actor,'release_setup') end
        local h1,h2=combat.hero(1),combat.hero(2)
        ctx.seek_seal_release()
        await(function() return ctx.seal.state().phase=='active' end,8,'seal activation')
        local marks=ctx.seal.state().targets
        local function place(h,x,y)
            h.unit:stop()
            h.unit:set_point(ctx.point(x,y),false)
        end
        local function hit(h,a)
            local shot=assert(combat.cast(h,a))
            await(function() return shot.resolved end,18,'spell contact')
            assert(shot.hit_actor==a)
        end
        for slot,m in ipairs(marks) do
            local a=assert(m.actor)
            place(h1,m.x-84,m.y)
            place(h2,m.x+84,m.y)
            hit(h1,a)
            hit(h1,a)
            if slot==1 then
                local first,second=assert(combat.cast(h2,a)),assert(combat.cast(h1,a))
                await(function() return second.cancel_reason~=nil end,18,'second cast rejected')
                check('contested_once',first.hit_actor==a and a.deaths==1 and second.cancel_reason=='target_dead',
                    ('seal=%d first=%s second=%s'):format(a.id,first.key,second.key))
            else
                hit(h1,a)
            end
            local mobs=enemies.targets()
            assert(#mobs==1,'expected one living released enemy')
            local mob=mobs[1]
            local pos=mob.unit:get_point()
            local x,y=pos:get_x(),pos:get_y()
            check('released_'..slot,mob.kind=='EN_001' and mob.unit:get_hp()==30 and a.deaths==1
                and not a.xp_orb_id and h1.unit:can_walk_to(h1.unit:get_point(),pos)
                and (x-m.x)^2+(y-m.y)^2<=481^2,
                ('seal=%d target=%d x=%.2f y=%.2f'):format(a.id,mob.id,x,y))
            if slot==1 then capture('release') end
            if slot==3 then
                await(function() return growth.choice_state(1).kind=='event' end,35,'event awards')
                capture('reward')
                owners('award',function(id)
                    local state=growth.choice_state(id)
                    return state.kind=='event' and ctx.choice_view.test_native_click(1)
                end)
                await(function() return not growth.paused() end,60,'awards did not finish')
            end
            -- Stay on opposite sides while the orb is in flight, out of its first contact.
            place(h2,x+380,y+180)
            place(h1,x-82,y)
            for _=1,3 do hit(h1,mob) end
            check('drop_'..slot,mob.deaths==1 and mob.xp_orb_id~=nil)
            place(h1,x,y)
            await(function() return growth.state().total>=4*slot end,90,'released enemy XP')
        end
        check('totals',ctx.seal.state().phase=='success' and growth.state().total==12 and #enemies.targets()==0)
    end)
end
return Check
