-- Enter through native buttons, stage only the long XP grind to each spell threshold.
local Check={}
local Build=require 'mifa_spell_build'
local ORB,VORTEX='SP_003','SP_013'
function Check.start(ctx)
    local combat,growth,view=ctx.combat,ctx.growth,ctx.choice_view
    local count=ctx.expected_players
    return require('mifa_native_scenario').start(ctx,'ELEMENT',300,function(wait,await,check,owners)
        local function place(actor,x,y)
            actor.unit:stop();actor.unit:set_point(ctx.point(x,y),false)
        end
        local function spawn(x,y,hp,kind)
            for _,p in ipairs({{500,-380},{-440,190},{100,-600},{550,480},{650,0},{-600,-450}}) do
                local a=ctx.enemies.spawn(p[1],p[2],{fixture=true,stationary=true,kind=kind or 'EN_001',hp=hp})
                if a then place(a,x,y);return a end
            end
            error('no_native_enemy_for_element_fixture')
        end
        local function capture(name)
            if arg.lua_mifa_capture=='yes' then
                y3.player.with_local(function(p)
                    if p:get_id()==1 then GameAPI.screenshot_func_for_lua('MifaArenaCaptures','elements_'..ctx.run..'_'..name,1600,900) end
                end)
            end
        end
        local function start(round)
            owners('prepare_'..round,function()
                return #ctx.roster()==count and ctx.round()==round and ctx.round_view.inspect().visible
            end)
            wait(5)
            owners('start_'..round,function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
            await(function() return ctx.training.phase()=='battle' end,75,'missing battle')
            ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false);combat.set_autocast(false)
            for id=1,count do
                local b=combat.spell_stats(combat.hero(id),ORB)
                assert(b.spell_level==1 and #b.elements==0 and not b.reaction)
                if id>1 then place(combat.hero(id),-780,100+80*id) end
            end
            check('clean_build_'..round,ctx.element_view.inspect().targets==0 and not growth.paused())
        end
        local function finish(round)
            local mob=spawn(0,-90,999)
            for id=1,count do
                local hero=combat.hero(id)
                if combat.alive(hero) then
                    place(hero,0,0);assert(combat.melee(mob,hero,1000,220))
                end
            end
            await(function() return ctx.training.phase()=='result' and ctx.training.state(1).can_return end,220,'missing result')
            local vis=ctx.element_view.inspect()
            check('terminal_clears_'..round,vis.targets==0 and vis.tails==0 and #combat.projectiles()==0 and #ctx.area.instances()==0)
            wait(6)
            owners('return_'..round,function(id) return id~=1 or ctx.round_view.test_native_click('return') end)
            await(function() return ctx.round()==round+1 and ctx.training.phase()=='prepare' end,100,'missing return')
        end
        local function pick(label,kind,option,image,only)
            await(function() return growth.choice_state(1).kind==kind end,100,'missing '..label)
            wait(4)
            owners('offer_'..label,function(id)
                if only and id~=only then return not view.inspect().visible end
                local s,ui=growth.choice_state(id),view.inspect()
                if ui.kind~=kind or ui.visible_button_count~=#s.choices or ui.hidden_panel_visible_buttons~=0 then return false end
                local ids={}
                for i,c in ipairs(s.choices) do
                    ids[i]=c.id
                    if kind=='attune' and (not ui.buttons[i].image_visible or
                        ui.buttons[i].image_id~=require('mifa_spell_icons')[c.id]) then return false end
                end
                ctx.record('ELEMENT_MENU',('stage=%s seat=%d reward=%s spell=%s node=%d options=%s')
                    :format(label,id,s.reward_id,s.spell_id or '-',s.node or 0,table.concat(ids,',')))
                return true
            end)
            if image then capture(image);wait(4) end
            local special=require('mifa_spell_pick_check')
            local learners=special.learners(ctx,function(id)
                if not only or id==only then return type(option)=='function' and option(id) or option end
            end)
            owners('choose_'..label,function(id)
                if only and id~=only then return true end
                local desired=type(option)=='function' and option(id) or option
                for i,c in ipairs(growth.choice_state(id).choices) do
                    if c.id==desired then return view.test_native_click(i) end
                end
                return false
            end)
            special.complete(ctx,owners,wait,await,label,learners)
        end
        local function resume()
            await(function() return not growth.paused() end,90,'still waiting')
            wait(1)
        end
        local function stage(h,spell,level)
            while Build.spell_level(h.build,spell)<level do assert(Build.apply(h.build,spell)) end
        end
        local function shoot(h,target)
            local shot=assert(combat.cast(h,target))
            await(function() return shot.resolved end,40,'shot did not resolve '..shot.key)
            return shot
        end
        local function drop(h,x,y,kind) spawn(x,y,10,kind).unit:kill_by(h.unit) end
        local function next_level(h)
            local p,st=h.unit:get_point(),growth.state()
            for _=1,math.ceil((st.threshold-st.xp)/6) do drop(h,p:get_x(),p:get_y(),'EN_005') end
        end
        local function first(id) return id%2==1 and 'EL_1' or 'EL_4' end
        local function other(id) return id%2==1 and 'EL_4' or 'EL_1' end
        start(1)
        local h=combat.hero(1)
        place(h,0,0)
        local plain=spawn(360,0,1000)
        local original=shoot(h,plain)
        check('baseline_direct_only',plain.unit:get_hp()==990 and #combat.elements.state(plain).burns==0
            and #combat.elements.state(plain).slows==0,'shot='..original.key)
        capture('plain');wait(3)
        combat.remove(plain,'baseline_done')
        drop(h,0,0,'EN_001');drop(h,0,0,'EN_005')
        pick('level2','level','UG_008');resume()
        for id=1,count do stage(combat.hero(id),ORB,6) end
        await(function() return ctx.seal.state().phase=='active' end,420,'no seals')
        local seals=ctx.seal.state().targets
        for i=1,3 do
            local mark=seals[i]
            place(h,mark.x-84,mark.y)
            local target=mark.actor
            shoot(h,target)
            if i<3 then shoot(h,target) end
        end
        local last=seals[3]
        local x,y=last.x-84,last.y
        place(h,0,0)
        for _=1,3 do drop(h,x,y,'EN_005') end
        await(function() return #growth.orbs()==3 and ctx.tick()%2==1 end,15,'shard alignment')
        place(h,x,y)
        await(function()
            local drops=growth.orbs()
            return #drops==3 and drops[1].flight_remaining==1 and drops[3].flight_remaining==1
        end,9,'shard arrival alignment')
        local lethal=assert(combat.cast(h,last.actor))
        wait(1)
        check('level_and_event_same_tick',lethal.resolved and growth.state().level==3 and
            ctx.seal.state().phase=='success' and ctx.seal.state().ended==ctx.tick(),'shot='..lethal.key)
        pick('level3','level',ORB)
        pick('seal','event','AU_008')
        pick('node7','attune',first,'attune')
        resume()
        for id=1,count do
            local b=combat.spell_stats(combat.hero(id),ORB)
            assert(#b.elements==1 and b.elements[1]==first(id) and not growth.on_spell_level(id,ORB,6,7))
        end
        check('node7_once',not growth.paused())
        place(h,0,0)
        local burned=spawn(330,50,1300)
        shoot(h,burned);wait(3)
        local fire=ctx.element_view.inspect(burned)
        check('burn_feedback',fire.burn and not fire.frost,'target='..burned.id)
        owners('onscreen_burn',function(id) return id~=1 or ctx.element_view.inspect(burned).caption=='灼烧' end)
        capture('fire');wait(4)
        place(burned,-850,690)
        -- A second owned spell takes the other first affinity, with its own personal reward.
        stage(h,VORTEX,7)
        assert(growth.on_spell_level(1,VORTEX,6,7));growth.activate_pending()
        pick('vortex7','attune','EL_4',nil,1);resume()
        local chilled=spawn(380,55,1400)
        local vortex=assert(combat.cast_spell(h,VORTEX,chilled))
        await(function() return #combat.elements.state(chilled).slows==1 end,22,'vortex slow')
        wait(2)
        local ice=ctx.element_view.inspect(chilled)
        check('slow_feedback',ice.frost and not ice.burn,'target='..chilled.id..' area='..vortex.id)
        owners('onscreen_frost',function(id) return id~=1 or ctx.element_view.inspect(chilled).caption=='减速' end)
        capture('frost');wait(3)
        next_level(h);pick('level4','level','UG_007');resume()
        for id=1,count do stage(combat.hero(id),ORB,13) end
        -- Keep an old, in-flight cast and a live burn across the whole level-five/14 queue.
        combat.remove(chilled,'single_frost_done')
        place(burned,330,50)
        shoot(h,burned)
        local distant=spawn(0,-990,1400)
        local old=assert(combat.cast(h,distant))
        next_level(h)
        await(function() return growth.choice_state(1).kind=='level' end,15,'missing level five')
        local held=ctx.tick()
        local hp=burned.unit:get_hp()
        local before=combat.elements.state(burned).burns[1]
        assert(before and not old.resolved)
        wait(15)
        check('active_state_frozen',ctx.tick()==held and burned.unit:get_hp()==hp and
            combat.elements.state(burned).burns[1].pulse==before.pulse and ctx.element_view.inspect(burned).paused,
            ('target=%d hp=%.2f pulse=%d shot=%s'):format(burned.id,hp,before.pulse,old.key))
        pick('level5','level',ORB)
        pick('node14','attune',other,'second');resume()
        for id=1,count do
            local b=combat.spell_stats(combat.hero(id),ORB)
            assert(b.elements[1]==first(id) and b.elements[2]==other(id) and b.reaction=='RX_04'
                and not growth.on_spell_level(id,ORB,13,14))
        end
        await(function() return old.resolved end,30,'old cast after second attunement')
        local d=combat.elements.state(distant)
        check('old_orb_keeps_first_element',old.hit_actor==distant and #d.burns==1 and #d.slows==0
            and not d.last_knock,'target='..distant.id..' shot='..old.key)
        combat.remove(distant,'snapshot_checked')
        combat.remove(burned,'pause_checked')
        local target=spawn(290,0,1500)
        local shot=shoot(h,target)
        wait(2)
        local both=combat.elements.state(target)
        local mark=ctx.element_view.inspect(target)
        check('frostash_shape_and_knock',#both.burns==1 and #both.slows==1 and both.last_knock and
            both.last_knock.distance>0 and mark.burn and mark.frost,
            ('target=%d shot=%s distance=%.2f'):format(target.id,shot.key,both.last_knock and both.last_knock.distance or 0))
        owners('onscreen_combo',function(id)
            return id~=1 or ctx.element_view.inspect(target).caption:find('霜烬',1,true)~=nil
        end)
        capture('frostash');wait(3)
        check('active_at_terminal',ctx.element_view.inspect().targets>0)
        finish(1)
        start(2)
        require('mifa_element_mechanics_check').run(ctx,wait,await,check)
        finish(2)
    end)
end
return Check
