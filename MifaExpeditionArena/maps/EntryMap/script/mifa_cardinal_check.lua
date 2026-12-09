-- Two-seat range using the same owned spells, imprints and cast scheduler as the expansion.
local Check = {}

-- Both seats keep one free spell slot while earning the level-22 field choices.
function Check.earn_batch_cards(level_up)
    local path={'UG_006','SP_006','UG_006','SP_003','SP_003','SP_006','UG_006','SP_018',
        'SP_018','SP_006','UG_006','SP_003','SP_003','SP_003','UG_006','SP_018',
        'SP_006','SP_018','UG_008','SP_006'}
    for i,id in ipairs(path) do level_up(i+1,function()return id end) end
end

function Check.earn_trail_cards(level_up)
    local path={'UG_006','SP_007','UG_006','SP_003','SP_003','SP_007','UG_006','SP_018',
        'SP_018','SP_007','UG_006','SP_003','SP_003','SP_003','UG_006','SP_018',
        'SP_018','SP_018','UG_008','SP_007'}
    for i,id in ipairs(path) do level_up(i+1,function()return id end) end
end

function Check.earn_mesh_cards(level_up)
    local path={'UG_006','SP_013','UG_006','SP_013','SP_003','SP_006','UG_006','SP_006',
        'SP_006','SP_006','UG_006','SP_013','SP_013','SP_003','UG_006','SP_006',
        'SP_013','SP_006','UG_008','SP_013'}
    for i,id in ipairs(path) do level_up(i+1,function()return id end) end
end

function Check.earn_guard_cards(level_up)
    local path={'UG_006','SP_007','UG_006','SP_003','SP_006','SP_006','UG_006','SP_006',
        'SP_006','SP_007','UG_006','SP_003','SP_003','SP_003','UG_006','SP_006',
        'SP_007','SP_006','UG_008','SP_007'}
    for i,id in ipairs(path) do level_up(i+1,function()return id end) end
end

function Check.earn_final_cards(level_up)
    local path={'UG_006','SP_006','UG_006','SP_003','SP_006','SP_006','UG_006','SP_006',
        'SP_007','SP_007','UG_006','SP_003','SP_003','SP_003','UG_006','SP_006',
        'SP_007','SP_006','UG_008','SP_007'}
    for i,id in ipairs(path) do level_up(i+1,function()return id end) end
end

function Check.field_targets_and_cards(ctx,wait,await,owners,prefix)
    local combat,enemies=ctx.combat,ctx.enemies
    local hero=assert(combat.hero(1))
    enemies.set_ai(false)
    enemies.set_spawning(false)
    combat.set_autocast(false)
    for _,enemy in ipairs(combat.enemies()) do combat.remove(enemy,'cardinal_range_setup') end
    for id=1,4 do
        local h=combat.hero(id)
        if h then
            h.unit:stop()
            h.unit:set_point(id==1 and ctx.point(0,0) or ctx.point(-610,240+id*72),false)
        end
    end
    local origin=hero.unit:get_point()
    local ox,oy=origin:get_x(),origin:get_y()
    local function pick_cards(case_name,kind,select,on_open)
        await(function()return ctx.growth.choice_state(1).kind==kind end,100,'missing '..case_name)
        wait(5)
        if on_open then on_open() end
        local capture=prefix=='cardinal' and (case_name=='expansion_level_3' or case_name=='expansion_level_5' or kind=='event')
            or prefix=='piercing' and (case_name=='expansion_level_6' or case_name=='expansion_level_7')
            or prefix=='lampfield' and (case_name=='expansion_level_9' or case_name=='expansion_level_10')
            or prefix=='stepmark' and (case_name=='expansion_level_11' or case_name=='expansion_level_13' or kind=='event')
            or prefix=='beam' and (case_name=='expansion_level_14' or case_name=='expansion_level_15')
            or prefix=='orbit' and (case_name=='expansion_level_17' or case_name=='expansion_level_18')
            or prefix=='wings' and (case_name=='expansion_level_19' or case_name=='expansion_level_21')
            or (prefix=='falling' or prefix=='returnblade' or prefix=='familiar')
                and (case_name=='expansion_level_22' or case_name=='expansion_level_23')
            or (prefix=='scepter' or prefix=='slam' or prefix=='barrage' or prefix=='scythe' or prefix=='swipe' or prefix=='vine'
                or prefix=='dice' or prefix=='tremor' or prefix=='buzzsaw')
                and (case_name=='expansion_level_22' or case_name=='expansion_level_23')
            or (prefix=='hexbomb' or prefix=='phantom' or prefix=='rockyroad')
                and (case_name=='expansion_level_22' or case_name=='expansion_level_23' or kind=='event')
            or (prefix=='seeking' or prefix=='forkbeam' or prefix=='beamaura') and (case_name=='expansion_level_14' or kind=='event')
        if arg.lua_mifa_capture=='yes' and capture then
            y3.player.with_local(function(player)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(prefix,ctx.run,player:get_id(),case_name),1280,720)
            end)
            wait(3)
        end
        local special=require('mifa_spell_pick_check')
        local learners=special.learners(ctx,select)
        owners(case_name,function(id)
            local s,ui=ctx.growth.choice_state(id),ctx.choice_view.inspect()
            for i,card in ipairs(s.choices) do
                local button=ui.buttons[i]
                local icon=require('mifa_spell_icons')[card.id]
                if card.id==select(id) and button and button.id==card.id and button.visible
                    and (not icon or (button.image_visible and button.image_id==icon)) then
                    return ctx.choice_view.test_native_click(i)
                end
            end
            return false
        end)
        special.complete(ctx,owners,wait,await,case_name,learners)
        await(function()return not ctx.growth.paused() end,90,'paused after '..case_name)
    end
    local function spawn(x,y,kind,hp)
        for _,p in ipairs({{x,y},{500,-380},{-440,190},{100,-600},{550,480},{-650,290}}) do
            local a=enemies.spawn(p[1],p[2],{kind=kind or 'EN_001',hp=hp or 800,fixture=true,stationary=true})
            if a then a.unit:set_point(ctx.point(x,y),false); return a end
        end
        error('cardinal native target creation failed')
    end
    local function level_up(level,select,on_open)
        local state=ctx.growth.state()
        assert(state.level==level-1)
        for _=1,math.ceil((state.threshold-state.xp)/6) do
            spawn(ox,oy,'EN_005',10).unit:kill_by(hero.unit)
        end
        pick_cards('expansion_level_'..level,'level',select,on_open)
    end
    return hero,origin,ox,oy,spawn,pick_cards,level_up
end

function Check.break_active_seals(ctx,hero,await)
    await(function()return ctx.seal.state().phase=='active' end,450,'missing three seals')
    for _,mark in ipairs(ctx.seal.state().targets) do
        hero.unit:set_point(ctx.point(mark.x-65,mark.y),false)
        while ctx.combat.targetable(mark.actor) do
            local shot=assert(ctx.combat.cast(hero,mark.actor))
            await(function()return shot.resolved end,18,'ordinary projectile did not break seal')
        end
    end
end

function Check.run(ctx,wait,await,check,owners)
    local combat=ctx.combat
    local cardinal=assert(combat.cardinal,'cardinal content required')
    local c=require('mifa_spell_build').cardinal
    local hero,origin,ox,oy,spawn,pick_cards,level_up=Check.field_targets_and_cards(ctx,wait,await,owners,'cardinal')
    if ctx.expanded_spells then
        ctx.record('CARDINAL_CONTENT_BEGIN','spell=SP_006 imprint=AU_014')
        level_up(2,function()return 'UG_007' end)
        level_up(3,function()return c.spell end)
        owners('expansion_build_hud',function()
            local text=ctx.growth_view.inspect().build_text or ''
            return text:find('2/4',1,true)~=nil and text:find('四向契石 1级',1,true)~=nil
        end)
    else
        assert(combat.apply_upgrade(hero,c.spell))
    end
    assert(combat.spell_stats(hero,c.spell).spell_level==1)
    local targets={spawn(ox+240,oy),spawn(ox,oy+240),spawn(ox-240,oy),spawn(ox,oy-240)}
    local diagonal, behind=spawn(ox+210,oy+210),spawn(ox+430,oy)
    local function target_hits(count)
        for _,target in ipairs(targets) do
            if target.hits~=count or math.abs(target.unit:get_hp()-(800-count*c.damage))>.02 then return false end
        end
        return diagonal.hits==0 and behind.hits==0
    end
    local base=assert(combat.cast_spell(hero,c.spell))
    check('cardinal_four_directions',#base==4 and base[1].dx==1 and base[2].dy==1 and base[3].dx==-1 and base[4].dy==-1
        and base[1].effect and base[4].effect and cardinal.pending()==0,('source=%d group=%d rays=%d'):format(hero.id,base[1].burst,#base))
    await(function()return target_hits(1)end,16,'base four-target damage or exclusions')
    for i,shot in ipairs(base) do assert(shot.resolved and not shot.effect and shot.hit_actor==targets[i]) end
    check('cardinal_first_contacts',true,('targets=%d,%d,%d,%d damage=%.3f behind=%d diagonal=%d')
        :format(targets[1].id,targets[2].id,targets[3].id,targets[4].id,c.damage,behind.hits,diagonal.hits))
    if ctx.expanded_spells then
        Check.break_active_seals(ctx,hero,await)
        pick_cards('expansion_imprint','event',function(id)return id==1 and c.imprint or 'AU_007' end)
        hero.unit:set_point(origin,false)
    else
        assert(combat.apply_upgrade(hero,c.imprint))
    end
    assert(combat.spell_stats(hero,c.spell).burst_count==2 and not combat.apply_upgrade(hero,c.imprint))
    local first=assert(combat.cast_spell(hero,c.spell))
    local start=ctx.tick()
    assert(cardinal.pending()==1)
    await(function()return cardinal.pending()==0 end,c.gap+2,'missing second four-way volley')
    local second={}
    for _,shot in ipairs(combat.projectiles()) do
        if shot.spell==c.spell and shot.burst==first[1].burst and shot.ordinal==2 then second[#second+1]=shot end
    end
    check('cardinal_repeat_gap',#second==4 and ctx.tick()==start+c.gap,
        ('group=%d delay=%d rays=%d'):format(first[1].burst,ctx.tick()-start,#second))
    await(function()return target_hits(3)end,18,'imprinted repeat four-target damage')
    check('cardinal_repeat_receipts',true,('main_hits=3,3,3,3 behind=%d diagonal=%d'):format(behind.hits,diagonal.hits))
    local outsider=assert(combat.hero(2) or hero)
    if outsider~=hero then
        local original=outsider.build
        if not ctx.expanded_spells then
            outsider.build=require('mifa_spell_build').new(nil,true)
            assert(combat.apply_upgrade(outsider,c.spell))
        end
        local own=assert(combat.cast_spell(outsider,c.spell))
        outsider.build=original
        check('cardinal_imprint_is_per_seat',cardinal.pending()==0,('seat=%d rays=%d'):format(outsider.id,#own))
    end
    for _,a in ipairs(combat.enemies()) do combat.remove(a,'cardinal_range_cleanup') end
    local empty=assert(combat.cast_spell(hero,c.spell))
    await(function()return cardinal.pending()==0 and #combat.projectiles()==0 end,40,'missed shots outlived the range')
    for _,shot in ipairs(empty) do assert(not shot.effect and shot.cancel_reason=='range') end
    check('cardinal_range_cleanup',true,('range_cm=%d pending=0 projectiles=0'):format(c.range))
    if ctx.expanded_spells then
        level_up(4,function()return 'UG_007' end)
        level_up(5,function(id)return id==1 and c.spell or 'SP_003' end)
        local upgraded=combat.spell_stats(hero,c.spell)
        assert(upgraded.spell_level==2 and combat.spell_stats(outsider,c.spell).spell_level==1)
        local target=spawn(ox+220,oy)
        local rays=assert(combat.cast_spell(hero,c.spell))
        await(function()return target.hits==2 end,22,'level two hit and repeat')
        local hp=target.unit:get_hp()
        check('expansion_rank2_hits',rays[1].hit_actor==target and math.abs(upgraded.damage-129.8)<.01
            and math.abs(hp-(800-2*upgraded.damage))<.02,
            ('player=1 spell=SP_006 level=2 shot=%.3f initial=800 final=%.3f hits=%d'):format(upgraded.damage,hp,target.hits))
        combat.remove(target,'cardinal_range_cleanup')
        await(function()return cardinal.pending()==0 and #combat.projectiles()==0 end,40,'level two shots retained')
    end
end
function Check.engine_route(ctx,wait,await,check)
    local combat, growth = ctx.combat, ctx.growth
    local cardinal, source = combat.cardinal, combat.hero(1)
    local settings = require('mifa_spell_build').cardinal
    local before_stats={}
    for id=1,4 do
        local h=combat.hero(id)
        if h then before_stats[id]={h.unit:get_attr('最大生命'),h.unit:get_attr('移动速度'),h.unit:get_hp()} end
    end

    local pause_shots=assert(combat.cast_spell(source,settings.spell))
    local paused_at=ctx.tick()
    local x,y=pause_shots[1].x,pause_shots[1].y
    ctx.set_test_pause(true)
    wait(10)
    local held=ctx.tick()==paused_at and cardinal.pending()==1 and pause_shots[1].x==x and pause_shots[1].y==y
        and not combat.cast_spell(source,settings.spell)
    ctx.set_test_pause(false)
    check('cardinal_paused_world',held,('tick_at_pause=%d frozen_driver_ticks=10 pending=1'):format(paused_at))
    await(function() return cardinal.pending()==0 and #combat.projectiles()==0 end,40,'resumed rays did not clear')

    local p=source.unit:get_point()
    local x0,y0=p:get_x(),p:get_y()
    local mob
    for _,v in ipairs({{110,0},{500,-380},{-440,190},{100,-600},{550,480}}) do
        mob=ctx.enemies.spawn(v[1],v[2],{kind='EN_001',hp=30,fixture=true,stationary=true})
        if mob then break end
    end
    assert(mob,'missing ordinary native enemy')
    mob.unit:set_point(ctx.point(x0+110,y0),false)
    local before=growth.state().total
    local lethal=assert(combat.cast_spell(source,settings.spell))[1]
    await(function() return mob.death_recorded and mob.xp_orb_id end,20,'normal death/drop did not fire')
    assert(lethal.hit_actor==mob and mob.last_key==lethal.key and mob.deaths==1)
    local orb=mob.xp_orb_id
    await(function() return growth.state().total==before+4 end,35,'ordinary flying shard was not collected')
    for _,item in ipairs(growth.orbs()) do assert(item.id~=orb,'collected shard remained live') end
    check('cardinal_kill_drop_pickup',true,('source=1 target=%d key=%s orb=%s xp_before=%d xp_after=%d')
        :format(mob.id,lethal.key,orb,before,growth.state().total))
    await(function() return cardinal.pending()==0 and #combat.projectiles()==0 end,40,'lethal cast retained projectiles')

    local from=ctx.tick()
    combat.set_autocast(true)
    ctx.record('CARDINAL_AUTO_BEGIN',('source=1 from=%d frequency=%.2f'):format(from,settings.frequency))
    await(function() return ctx.tick()>=from+200 end,208,'automatic trial clock stopped')
    ctx.record('CARDINAL_AUTO_END',('source=1 from=%d to=%d'):format(from,ctx.tick()))
    local closing=assert(combat.cast_spell(source,settings.spell))
    assert(cardinal.pending()>0 and closing[1].effect)
    combat.finish_round()
    check('cardinal_terminal_cleanup',cardinal.pending()==0 and #combat.projectiles()==0 and not closing[1].effect
        and not combat.cast_spell(source,settings.spell),'pending=0 projectiles=0')
    for id,s in pairs(before_stats) do
        local u=combat.hero(id).unit
        assert(u:get_attr('最大生命')==s[1] and u:get_attr('移动速度')==s[2] and u:get_hp()==s[3],'hero stats changed')
    end
    check('cardinal_hero_attributes',true,'health_max_health_move_speed_unchanged=1')
end


function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'CARDINAL',90,function(wait,await,check,owners)
        local count=ctx.expected_players
        owners('prepare_visible',function()
            return #ctx.roster()==count and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible
        end)
        wait(6)
        owners('native_roster_and_start',function(id)
            if #ctx.roster()~=count or ctx.training.phase()~='prepare' then return false end
            return id~=1 or ctx.round_view.test_native_click('start')
        end)
        await(function()return ctx.training.phase()=='battle' end,60,'training battle did not open')
        Check.run(ctx,wait,await,check,owners)
        Check.engine_route(ctx,wait,await,check)
        ctx.record('CARDINAL_FIXTURE_DONE',('round=%d source=1'):format(ctx.round()))
        owners('range_finished',function()return ctx.combat.cardinal.pending()==0 end)
    end)
end
return Check
