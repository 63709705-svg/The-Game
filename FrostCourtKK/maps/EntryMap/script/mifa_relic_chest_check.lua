-- Both rooms use natural field chests. The supervisor accelerates only the wait between waves.
local Check={}
local function find(cards,id)
    for i,c in ipairs(cards) do if c.id==id then return i end end
end
local function ids(cards)
    local out={}
    for _,card in ipairs(cards) do out[#out+1]=card.id end
    return table.concat(out,',')
end
function Check.start(ctx)
    local suite=arg.lua_mifa_chest_check
    local physical=suite=='relicchest'
    local prefix=suite:upper()
    return require('mifa_native_scenario').start(ctx,prefix,320,function(wait,await,check,owners)
        local c,g,v=ctx.combat,ctx.growth,ctx.choice_view
        local function place(h,x,y)
            h.unit:stop()
            h.unit:set_point(ctx.point(x,y),false)
        end
        local function camp(label,button)
            owners(label,function(id)return id==2 or ctx.round_view.test_native_click(button) end)
            wait(5)
        end
        owners('ready',function(id)
            local m=ctx.round_view.inspect().meta
            return m and m.status=='ready' and m.balance==(not physical and id==1 and 300 or 0)
        end)
        owners('roles',function(id)return ctx.role_selection.chosen(id) or ctx.round_view.test_native_click('CH_001') end)
        await(ctx.role_selection.ready,90,'roles')
        if not physical then
            camp('studies','research')
            for i=1,4 do camp('study_'..i,'change_study') end
            camp('buy_banish','buy')
            owners('own_banish',function(id)
                local m=ctx.round_view.inspect().meta
                return m.status=='ready' and m.balance==0 and m.banish_rank==(id==1 and 1 or 0)
            end)
            camp('camp','prepare')
        end
        camp('depart','start')
        await(function()return ctx.training.phase()=='battle' end,100,'depart')
        local one,two=c.hero(1),c.hero(2)
        ctx.enemies.set_spawning(false);ctx.enemies.set_ai(false);c.set_autocast(false)
        for _,actor in ipairs(c.enemies()) do c.remove(actor,'chest_setup') end
        local function box(n)
            place(one,0,0);place(two,-500,450)
            ctx.seek_next_chest()
            await(function()return ctx.chest.state().active~=nil end,50,'field chest '..n)
            local b=ctx.chest.state().active
            assert(b.id=='ob014_'..n and b.hp==16 and b.unit:is_alive())
            return b
        end
        local function capture(stage)
            if arg.lua_mifa_capture~='yes' then return end
            y3.player.with_local(function(p)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(suite,ctx.run,p:get_id(),stage),1280,720)
            end)
            wait(5)
        end
        local function panel(stage)
            owners('panel_'..stage,function(id)
                local s,u=g.choice_state(id),v.inspect()
                if s.kind~='relic' or not u.visible or s.reward_id~=u.reward_id or u.visible_button_count~=#s.choices then return false end
                for i,card in ipairs(s.choices) do
                    if not u.buttons[i].visible or u.buttons[i].id~=card.id then return false end
                end
                ctx.record(prefix..'_PANEL',('stage=%s seat=%d batch=%s reward=%s chest=%s revision=%d cards=%s')
                    :format(stage,id,s.batch_id,s.reward_id,s.chest_id,s.revision,ids(s.choices)))
                return true
            end)
            capture(stage)
        end
        local function pick(label,kind,p1,p2)
            await(function()return g.choice_state(1).kind==kind or g.choice_state(2).kind==kind end,100,'missing '..label)
            wait(5)
            local initial={g.choice_state(1),g.choice_state(2)}
            owners('pick_'..label,function(seat)
                local s=g.choice_state(seat)
                local desired=p1
                if seat==2 then desired=p2 end
                if not s.reward_id or s.submitted then return true end
                if s.kind~=kind or desired==false then return false end
                local i=desired and find(s.choices,desired) or not desired and 1
                return i~=nil and v.test_native_click(i)
            end)
            await(function()
                for seat=1,2 do
                    local old,now=initial[seat],g.choice_state(seat)
                    if old.reward_id and not old.submitted and old.kind==kind and now.reward_id==old.reward_id and not now.submitted then return false end
                end
                return true
            end,100,'unconfirmed '..label)
        end
        local function open(b)
            place(one,b.x,b.y+80);place(two,b.x,b.y-80)
            await(function()return not ctx.chest.state().active end,15,'opening '..b.id)
            wait(5)
        end
        if physical then
            local function fire(b,stage,enter)
                place(one,b.x+280,b.y);place(two,b.x+400,b.y+240)
                local mob=assert(ctx.enemies.spawn(b.x-320,b.y,{kind='EN_005',fixture=true}))
                ctx.enemies.set_ai(true)
                await(function()local _,shots=ctx.enemies.ranged_counts();return shots==1 end,100,'live enemy shot')
                await(function()
                    local lane=ctx.enemies.visible_lanes()[1]
                    if not lane then return false end
                    local dx,dy=b.x-lane.x,b.y-lane.y
                    local dist=math.sqrt(dx*dx+dy*dy)
                    return dist>72 and dist<=96
                end,48,'enemy shot reached previous segment')
                local next_tick=ctx.tick()+1
                if enter then place(one,b.x,b.y+80);place(two,b.x,b.y-80) end
                ctx.record('CHEST_CONTACT_SETUP',('stage=%s chest=%s expected_tick=%d entrants=%d hp=%d source=%d')
                    :format(stage,b.id,next_tick,enter and 2 or 0,b.hp,mob.id))
                local hp=b.hp
                await(function()return b.hp~=hp end,4,'enemy projectile missed chest')
                check(stage..'_timing',ctx.tick()==next_tick and b.hp==hp-8)
                ctx.enemies.set_ai(false);c.remove(mob,'chest_shooter_done')
            end
            local first=box(1)
            capture('spawn')
            fire(first,'nonlethal',true)
            check('one_open',not ctx.chest.state().active and g.choice_state(1).chest_id==first.id)
            panel('reward')
            local ok,reason=g.on_chest_open{round=ctx.round(),tick=ctx.tick(),id=first.id,opener=1}
            check('duplicate_open',not ok and reason=='duplicate_chest','reason='..tostring(reason))
            pick('first_reward','relic','RL_004','RL_005')
            await(function()return not g.paused() end,80,'reward drained')
            local second=box(2)
            fire(second,'weaken',false)
            check('survived',ctx.chest.state().active==second and second.hp==8)
            capture('damaged')
            fire(second,'lethal',true)
            check('destroyed_without_reward',not ctx.chest.state().active and not g.paused() and second.hp==0)
            wait(10)
            check('no_second_settlement',not g.paused() and not first.unit:is_exist() and not second.unit:is_exist())
            return
        end
        local first=box(1)
        open(first);panel('open')
        owners('banish_mode',function(id)return id==2 or v.test_native_click('banish') end)
        owners('banish_card',function(id)
            if id==2 then return true end
            return v.inspect().action_mode=='banish' and v.test_native_click(assert(find(g.choice_state(1).choices,'RL_004')))
        end)
        await(function()return #g.choice_state(1).choices==2 end,90,'box banish')
        panel('after_banish')
        pick('first','relic','RL_005','RL_004')
        await(function()return not g.paused() end,80,'first box resolved')
        local second=box(2)
        open(second);panel('next')
        check('second_lists',ids(g.choice_state(1).choices)=='RL_014' and ids(g.choice_state(2).choices)=='RL_005,RL_014')
        pick('second','relic','RL_014','RL_005')
        await(function()return not g.paused() end,80,'second box resolved')
        -- Drop enough real XP at the collector's feet to reach the next level in one flight.
        local function last_flight()
            local s=g.state()
            local point=one.unit:get_point()
            local x,y=point:get_x(),point:get_y()
            local n=math.ceil((s.threshold-s.xp)/6)
            for i=1,n do
                local mob
                for _,p in ipairs({{350,0},{450,-350},{-400,300}}) do
                    mob=ctx.enemies.spawn(p[1],p[2],{kind='EN_005',hp=10,fixture=true,stationary=true})
                    if mob then break end
                end
                assert(mob,'XP mob')
                place(mob,x+85,y)
                mob.unit:kill_by(one.unit)
            end
            await(function()
                local flying=g.orbs()
                if #flying~=n then return false end
                for _,orb in ipairs(flying) do if orb.flight_remaining~=1 then return false end end
                return true
            end,90,'XP flight final step')
        end
        local third=box(3)
        local spores=ctx.chest_spores
        await(function()return spores.state().phase=='active' end,35,'nightspores on third wave')
        while #spores.state().targets>1 do
            local targets=spores.state().targets
            local n,p=#targets,targets[1]
            place(one,p.x,p.y)
            await(function()return #spores.state().targets<n end,8,'spore pickup')
        end
        local final=assert(spores.state().targets[1])
        place(one,0,0);place(two,-500,450)
        last_flight()
        local function health_sample()
            local sample={}
            for seat=1,2 do
                local unit=c.hero(seat).unit
                unit:set_hp(unit:get_attr('最大生命')*.5)
                sample[seat]=unit:get_hp()
            end
            return sample
        end
        local function effects(stage,old,heal1,heal2,armor1,armor2)
            local Build=require 'mifa_spell_build'
            for seat=1,2 do
                local hero=c.hero(seat)
                local increase=hero.unit:get_hp()-old[seat]
                local expected=({heal1,heal2})[seat] and hero.unit:get_attr('最大生命')*.1 or 0
                local armor=Build.effective_bonus(hero.build,'UG_003')
                check(stage..'_effects_'..seat,math.abs(increase-expected)<.02 and armor==({armor1,armor2})[seat],
                    ('armor=%d heal=%.2f'):format(armor,increase))
            end
        end
        local hp=health_sample()
        place(one,final.x,final.y);place(two,third.x,third.y)
        ctx.record('CHEST_QUEUE_SETUP',('stage=third chest=%s expected_tick=%d'):format(third.id,ctx.tick()+1))
        await(function()return g.state().level==2 end,30,'third box XP')
        effects('third',hp,true,false,2,12)
        pick('level_two','level','UG_006','UG_006')
        pick('spore_award','event')
        await(function()return g.choice_state(2).kind=='relic' end,80,'remaining recipient')
        check('personal_empty',not g.choice_state(1).reward_id and ids(g.choice_state(2).choices)=='RL_014')
        pick('third','relic',false,'RL_014')
        await(function()return not g.paused() end,80,'third box resolved')
        local fourth=box(4)
        local upgrades=0
        while c.spell_stats(two,'SP_003').spell_level<6 do
            assert(c.apply_upgrade(two,'SP_003'));upgrades=upgrades+1
        end
        ctx.record('CHEST_QUEUE_FIXTURE',('stage=starter_level seat=2 grants=%d rank=6'):format(upgrades))
        last_flight()
        hp=health_sample()
        place(one,fourth.x,fourth.y)
        ctx.record('CHEST_QUEUE_SETUP',('stage=fourth chest=%s expected_tick=%d'):format(fourth.id,ctx.tick()+1))
        await(function()return g.state().level==3 end,30,'fourth box XP')
        effects('fourth',hp,true,true,3,13)
        pick('level_three','level','SP_007','SP_003')
        pick('learned_spell','spell_upgrade','SP_007_SIZE',false)
        pick('attunement','attune',false,'EL_1')
        await(function()return not g.paused() end,100,'empty box did not drain')
        check('resumed',g.state().level==3 and c.spell_stats(two,'SP_003').spell_level==7
            and c.spell_stats(one,'SP_007').spell_level==1 and #g.queue(1)==0 and #g.queue(2)==0)
        for seat=1,2 do
            check('inventory_'..seat,g.has_relic(seat,'RL_004')==(seat==2) and g.has_relic(seat,'RL_005') and g.has_relic(seat,'RL_014'))
        end
    end)
end
return Check
