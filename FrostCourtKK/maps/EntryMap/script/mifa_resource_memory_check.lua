-- Compare short-lived native resources in a stationary single-player camp.
local Check={}
local Feedback=require 'mifa_feedback'
local Templates=require 'mifa_enemy_templates'
local unit_type=Templates.base
local keys={
    audio={134299892,134299893,134299895,134299900,134299894,134299896},
    particles={134267932,101492,102547,102702,102533,102532},
    units={203042,203042,101479},
    labels={'halo','gem'},
    reference={0},
}
local budget={
    burst={audio={480,1},particles={640,3},units={80,10},labels={240,10}},
    paced={audio={90,8},particles={120,18},units={12,120}},
}
local pair_order={
    {'audio',true},{'particles',false},{'units',true},
    {'units',false},{'particles',true},{'audio',false},
    {'audio',true},{'units',false},{'particles',false},
}
-- Each treatment occupies each position twice, and each ordered pair appears
-- equally often within groups. All three treatments schedule identical work.
local template_order={
    {'swap','direct','idle'}, {'direct','idle','swap'}, {'idle','swap','direct'},
    {'idle','direct','swap'}, {'direct','swap','idle'}, {'swap','idle','direct'},
}
local function clock()
    return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp()))))
end

function Check.start(ctx)
    if arg.lua_mifa_enemy_life_combat=='yes' then return require('mifa_enemy_life_check').start(ctx) end
    if arg.lua_mifa_lifetime_cold_restart=='yes' then return require('mifa_lifetime_cold_restart_check').start(ctx) end
    if arg.lua_mifa_lifetime_cadence=='yes' then return require('mifa_lifetime_cadence_check').start(ctx) end
    if arg.lua_mifa_lifetime_transitions=='yes' then return require('mifa_lifetime_transitions_check').start(ctx) end
    if arg.lua_mifa_lifetime_substrates=='yes' then return require('mifa_lifetime_substrates_check').start(ctx) end
    if arg.lua_mifa_unit_listener_check=='yes' then return require('mifa_unit_listener_check').start(ctx) end
    if arg.lua_mifa_move_memory=='yes' then return require('mifa_move_memory_check').start(ctx) end
    if arg.lua_mifa_placed_attack then return require('mifa_placed_attack_check').start(ctx) end
    if arg.lua_mifa_unit_appearance_check=='yes' then return require('mifa_unit_appearance_check').start(ctx) end
    if arg.lua_mifa_freeze_batch=='yes' then return require('mifa_freeze_batch_check').start(ctx) end
    if arg.lua_mifa_unit_lifetimes=='yes' then return require('mifa_unit_lifetime_check').start(ctx) end
    if arg.lua_mifa_unit_pool_probe=='yes' then return require('mifa_unit_pool_check').start(ctx) end
    if arg.lua_mifa_screenshot_mem=='yes' then return require('mifa_capture_memory_check').start(ctx) end
    require('mifa_native_scenario').start(ctx,'RESOURCE',700,function(wait,await,check)
        await(function() return ctx.training.state(1).can_start end,240,'initial camp account')
        assert(#ctx.roster()==1 and ctx.expected_players==1 and arg.lua_mifa_meta_profile=='T'..ctx.run)
        local owner=y3.player.get_by_id(1)
        local enemy_owner=y3.player.get_by_id(31)
        local hero=assert(ctx.hero(1))
        local hero_id,hp=hero:get_id(),hero:get_hp()
        local origin=hero:get_point()
        local points={}
        for i=1,12 do
            local angle=i*math.pi/6
            points[i]=ctx.point(origin:get_x()+math.cos(angle)*260,origin:get_y()+math.sin(angle)*260)
        end
        local function camp()
            local state=ctx.training.state(1)
            local account=ctx.account.snapshot(1)
            assert(state.phase=='prepare' and state.can_start and state.expedition and ctx.round()==1)
            assert(account.status=='ready' and account.profile.balance==0 and account.profile.revision==0)
            assert(ctx.hero(1)==hero and hero:is_exist() and hero:get_hp()==hp and hero:get_id()==hero_id)
            assert(#ctx.combat.heroes()==1 and #ctx.combat.enemies()==0 and #ctx.combat.projectiles()==0
                and #ctx.growth.orbs()==0 and not ctx.growth.paused())
        end
        camp()
        y3.game.set_game_speed(1)
        local templates=arg.lua_mifa_unit_model_probe=='yes'
        local vision=arg.lua_mifa_vision_heap_probe=='yes' and require('mifa_unit_vision_heap_check').new(ctx,hero)
        local shard_probe=arg.lua_mifa_shard_label_probe=='yes'
        local shard_factory=shard_probe and require('mifa_growth_view').shard_labels
        local panel=shard_probe and y3.ui.get_ui(owner,'GameHUD')
        local function make_unit(model,point,direct,vision_arm,ordinal)
            local template=vision_arm and vision.template(model,vision_arm) or direct and Templates.for_model(model) or unit_type
            local enter=vision_arm and clock()
            local u=assert(y3.unit.create_unit(enemy_owner,template,point,0))
            if vision_arm then vision.read(u,model,point,vision_arm,ordinal,enter,clock()) end
            local setup=vision_arm and clock()
            assert(u:is_exist(),'native unit creation failed')
            u:add_state('禁止普攻')
            u:add_state('禁止施法')
            u:add_state('禁止移动')
            if not direct then u:replace_model(model) end
            if templates then
                assert(u:get_key()==template and u:get_model()==model,'unit template or model mismatch')
            end
            if vision_arm and ordinal>0 then
                ctx.record('HEAP_VISION_READY',('ordinal=%d setup_enter_ns=%d counter_ns=%d'):format(ordinal,setup,clock()))
            end
            return u
        end
        if templates then
            -- Pay template creation, material warm-up and first animation cost
            -- for both models/paths before opening any private-memory window.
            for _,model in ipairs({203042,101479}) do
                for _,direct in ipairs({false,true}) do
                    local u=make_unit(model,points[1],direct)
                    u:play_animation('idle1',1,0,-1,true,true)
                    wait(10)
                    local handle=u.handle
                    u:remove()
                    await(function() return not GameAPI.unit_is_exist(handle) end,140,'warm-up unit did not retire')
                end
            end
        end
        if vision then
            ctx.record('HEAP_VISION_MODE','scope=block2 region_correlation=1')
            for _,model in ipairs({203042,101479}) do
                for _,arm in ipairs({'stock','zero'}) do
                    local u=make_unit(model,points[1],true,arm,0)
                    u:play_animation('idle1',1,0,-1,true,true)
                    wait(10)
                    local handle=u.handle
                    u:remove()
                    await(function() return not GameAPI.unit_is_exist(handle) end,140,'vision warm-up did not retire')
                end
            end
        end
        if shard_probe then
            local warm=shard_factory(true)
            for i=1,4 do
                local halo,gem=warm.acquire(owner,panel)
                halo:set_absolute_pos(290,250)
                gem:set_absolute_pos(290,251)
                wait(5)
                warm.release(halo,gem)
            end
            warm.clear()
            wait(20)
        end
        local blocks=vision and 3 or templates and 18 or shard_probe and 8 or 20
        ctx.record('RESOURCE_BEGIN',('blocks=%d pairs=%d unit_model_probe=%d shard_label_probe=%d hero=%d hp=%.2f balance=0 revision=0 tick_hz=20 counter_ns=%d')
            :format(blocks,templates and 0 or shard_probe and 4 or 9,templates and 1 or 0,shard_probe and 1 or 0,hero_id,hp,clock()))

        local function block(number,pair,rep,family,enabled,template_arm)
            local mode=template_arm and 'burst' or family=='reference' and 'idle' or rep==3 and 'paced' or 'burst'
            local sink=template_arm or (enabled and family or 'idle')
            local work_ticks=mode=='paced' and 800 or 160
            local plan=family=='reference' and {0,10} or budget[mode][family]
            local requested,ttl=plan[1],plan[2]
            local identity=('cycle=0 phase=prepare block=%d sink=%s family=%s pair=%d rep=%d mode=%s')
                :format(number,sink,family,pair,rep,mode)
            local params=('work_ticks=%d ttl_ticks=%d requested=%d keys=%s unit_type=%d')
                :format(work_ticks,ttl,requested,table.concat(keys[family],','),family=='units' and unit_type or 0)
            local made,updated,released,attempts,planned_updates,planned_peak,peak=0,0,0,0,0,0,0
            local active,retiring={},{}
            local audio3d,audio2d,observed_dead=0,0,0
            local labels=family=='labels' and shard_factory(template_arm=='reuse')
            local created_handles,hidden={},0
            local function gc(side)
                local start,before=clock(),collectgarbage('count')
                collectgarbage('collect')
                local after,stop=collectgarbage('count'),clock()
                ctx.record('RESOURCE_GC',('%s side=%s start_ns=%d end_ns=%d before_kib=%.3f after_kib=%.3f')
                    :format(identity,side,start,stop,before,after))
            end
            local function point(stage,details)
                camp()
                local base='stage='..stage..' '..identity
                local start=clock()
                ctx.record('MEMDIAG_POINT',('%s %s %s lua_kib=%.3f counter_ns=%d'):format(base,params,details,collectgarbage('count'),start))
                repeat wait(1) until clock()-start>=4000000000
                camp()
                ctx.record('MEMDIAG_POINT_END',base..' counter_ns='..clock())
            end
            local function birth(frame,i)
                local ks=keys[family]
                local key=ks[(i-1)%#ks+1]
                local p=points[(i-1)%#points+1]
                local node={expires=frame+ttl,next_point=points[i%#points+1]}
                active[#active+1]=node
                attempts=attempts+1
                if not enabled then return end
                if family=='audio' then
                    local sound,path=Feedback.play_native(owner,key,p,18,false)
                    node.object=assert(sound,'native audio creation failed')
                    if path=='3d' then audio3d=audio3d+1 else audio2d=audio2d+1 end
                elseif family=='particles' then
                    node.object=assert(y3.particle.create{type=key,target=p,scale=.28,height=60,time=-1,immediate=true})
                    assert(node.object:get_handle(),'missing native effect handle')
                elseif labels then
                    local halo,gem,fresh=labels.acquire(owner,panel)
                    node.object,node.gem=halo,gem
                    assert(halo:is_visible() and gem:is_visible(),'shard pair not visible')
                    node.x,node.y=260+i%24*20,240+i%4*20
                    halo:set_absolute_pos(node.x,node.y)
                    gem:set_absolute_pos(node.x,node.y+1)
                    if fresh then
                        created_handles[#created_handles+1]=halo.handle
                        created_handles[#created_handles+1]=gem.handle
                    end
                else
                    local arm=vision and number==2 and vision.arm(i)
                    node.object=make_unit(key,p,template_arm=='direct',arm,i)
                    if arm then
                        node.vision_ordinal=i
                    end
                end
                made=made+1
            end
            local function release(node)
                if not node.object then return end
                if labels then
                    if labels.release(node.object,node.gem) then
                        assert(not node.object:is_visible() and not node.gem:is_visible(),'released shard pair still visible')
                        hidden=hidden+1
                    end
                    node.gem=nil
                elseif family=='audio' then Feedback.stop_native(owner,node.object)
                else
                    local handle=family=='units' and node.object.handle or node.object:get_handle()
                    local removing=node.vision_ordinal and clock()
                    node.object:remove()
                    if removing then
                        ctx.record('HEAP_VISION_REMOVE',('ordinal=%d enter_ns=%d leave_ns=%d'):format(node.vision_ordinal,removing,clock()))
                    end
                    retiring[#retiring+1]=handle
                end
                node.object=nil
                released=released+1
            end
            local function retire()
                for i=#retiring,1,-1 do
                    local h=retiring[i]
                    local exists
                    if family=='units' then exists=GameAPI.unit_is_exist(h)
                    else exists=GameAPI.sfx_is_exist(h) end
                    if not exists then table.remove(retiring,i);observed_dead=observed_dead+1 end
                end
            end
            local function drive()
                for frame=1,work_ticks+ttl do
                    for j=#active,1,-1 do
                        local node=active[j]
                        if frame>=node.expires then
                            release(node)
                            table.remove(active,j)
                        elseif family=='particles' or (family=='units' or labels) and frame==node.expires-ttl+1 then
                            planned_updates=planned_updates+1
                            if enabled then
                                if family=='particles' then node.object:set_point(node.next_point)
                                elseif labels then
                                    node.object:set_absolute_pos(node.x+1,node.y+1)
                                    node.gem:set_absolute_pos(node.x+1,node.y+2)
                                else
                                    local animating=node.vision_ordinal and clock()
                                    node.object:play_animation('idle1',1,0,-1,true,true)
                                    if animating then
                                        ctx.record('HEAP_VISION_ANIMATION',('ordinal=%d enter_ns=%d leave_ns=%d'):format(node.vision_ordinal,animating,clock()))
                                    end
                                end
                                updated=updated+1
                            end
                        end
                    end
                    if frame<=work_ticks then
                        local limit=frame*requested//work_ticks
                        for i=attempts+1,limit do birth(frame,i) end
                    end
                    planned_peak=math.max(planned_peak,#active)
                    if enabled then peak=math.max(peak,#active) end
                    retire()
                    wait(1)
                end
                if labels then
                    labels.clear()
                    await(function()
                        for _,handle in ipairs(created_handles) do
                            if GameAPI.ui_comp_is_exist(handle) then return false end
                        end
                        return true
                    end,140,'shard control survived clear')
                end
                await(function() retire();return #retiring==0 end,140,'native resources still present after release')
            end

            gc('before')
            point('resource_before','created=0 updated=0 released=0 scoped_after=0')
            local start=clock()
            ctx.record('RESOURCE_LOAD_BEGIN',identity..' '..params..' counter_ns='..start)
            local ok,err=xpcall(drive,debug.traceback)
            if not ok then
                for _,node in ipairs(active) do pcall(release,node) end
                if labels then labels.clear() end
                error(err)
            end
            local stop=clock()
            assert(attempts==requested and #active+#retiring==0 and made==released)
            assert(made==(enabled and requested or 0) and updated==(enabled and planned_updates or 0))
            assert(family=='audio' or labels or observed_dead==made)
            local details=('attempts=%d schedule_updates=%d scheduled_peak=%d created=%d updated=%d released=%d peak=%d scoped_after=%d alive_after=%d observed_dead=%d audio_3d=%d audio_2d=%d elapsed_ns=%d')
                :format(attempts,planned_updates,planned_peak,made,updated,released,peak,#active+#retiring,
                    enabled and family=='audio' and -1 or 0,observed_dead,audio3d,audio2d,stop-start)
            if labels then
                details=details..(' native_widgets_created=%d native_widgets_gone=%d pairs_hidden=%d peak_free_limit=32')
                    :format(#created_handles,#created_handles,hidden)
                created_handles=nil
            elseif template_arm then
                details=details..(' model_matches=%d replacements=%d crawler_type=%d spitter_type=%d')
                    :format(made,template_arm=='swap' and made or 0,
                        template_arm=='direct' and Templates.for_model(203042) or unit_type,
                        template_arm=='direct' and Templates.for_model(101479) or unit_type)
            end
            ctx.record('RESOURCE_BLOCK',identity..' '..params..' '..details..' counter_ns='..stop)
            gc('after')
            point('resource_after',details)
        end

        if vision then
            block(1,1,1,'units',true,'swap')
            block(2,1,2,'units',true,'direct')
            block(3,1,3,'units',false,'idle')
            check('vision_heap_interleaved',vision.complete(),'expected 40 stock and 40 zero-range units')
        elseif templates then
            for group,arms in ipairs(template_order) do
                for position,arm in ipairs(arms) do
                    block((group-1)*3+position,group,position,'units',arm~='idle',arm)
                end
            end
        elseif shard_probe then
            for group,first in ipairs({'create','reuse','reuse','create'}) do
                local second=first=='create' and 'reuse' or 'create'
                block(group*2-1,group,1,'labels',true,first)
                block(group*2,group,2,'labels',true,second)
            end
        else
            block(1,0,0,'reference',false)
            for pair,ordering in ipairs(pair_order) do
                local family,first_enabled=table.unpack(ordering)
                local rep=(pair-1)//3+1
                block(pair*2,pair,rep,family,first_enabled)
                block(pair*2+1,pair,rep,family,not first_enabled)
            end
            block(20,0,0,'reference',false)
        end
        camp()
        check('isolated_camp_unchanged',true,('hero=%d hp=%.2f balance=0 revision=0 blocks=%d counter_ns=%d'):format(hero_id,hp,blocks,clock()))
    end)
end

return Check
