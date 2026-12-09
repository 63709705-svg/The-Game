-- Trace the map's preplaced actor with its original attack or a test-local attack ban.
local Probe={}
local function clock() return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp())))) end
local function uid(unit) return unit and unit:get_id() or 0 end
local function skill_id(ability) return ability and ability.id or 0 end
local function key(obj) return obj and obj:get_key() or 0 end
local function metric(position) return position:get_x(),position:get_y() end

function Probe.start(ctx)
    require('mifa_native_scenario').start(ctx,'LIFETIME',150,function(wait,await,check,owners)
        local arm=arg.lua_mifa_placed_attack
        assert(arm=='normal' or arm=='disabled')
        await(function()
            local view=ctx.round_view.inspect()
            return ctx.training.state(1).can_start and view.meta and view.meta.buttons.start
        end,260,'camp view not ready')
        local player=y3.player.get_by_id(1)
        local owner=y3.player.get_by_id(31)
        local placed=assert(y3.unit.get_by_res_id(1))
        local player_unit=assert(ctx.hero(1))
        local camp_point=player_unit:get_point()
        assert(player_unit:has_state('禁止普攻'),'the camera carrier must never autoattack')
        local home=placed:get_point()
        local hx,hy=metric(home)
        local skill=assert(placed:get_common_attack())
        local phase='setup'
        local hooks,targets={},{}
        local function rec(event,detail)
            ctx.record('PLACED_'..event,('arm=%s phase=%s counter_ns=%s %s'):format(arm,phase,tostring(clock()),detail or ''))
        end
        local source=placed.handle:api_get_id()
        local originally_forbidden=placed:has_state('禁止普攻')
        rec('IDENTITY',('source=%d key=%s owner=%d name=%s x=%.3f y=%.3f common=%s common_instance=%s original_ban=%d active_hero=%d')
            :format(source,tostring(placed:get_key()),placed:get_owner():get_id(),placed:get_name():gsub('%s','_'),hx,hy,tostring(key(skill)),tostring(skill_id(skill)),originally_forbidden and 1 or 0,uid(player_unit)))
        assert(source==1 and key(placed)==134218426 and key(skill)==134239426 and uid(player_unit)~=source
            and placed:get_owner():get_id()==1 and math.abs(hx+3398.42)<8 and math.abs(hy-2403.24)<8,'map unit identity or location mismatch')
        if arm=='disabled' and not originally_forbidden then placed:add_state('禁止普攻') end
        local camp
        y3.player.with_local(function(p)
            local info=ctx.round_view.inspect().meta.buttons.start
            local button=assert(y3.ui.get_by_handle(p,info.handle))
            camp=assert(button:get_parent())
            assert(camp:get_parent().handle==y3.ui.get_ui(p,'GameHUD').handle,'unexpected camp panel scope')
            camp:set_visible(false)
        end)
        local function pose()
            local x,y=metric(placed:get_point())
            local focus=y3.point.get_by_handle(GameAPI.get_local_player_camera_focus())
            local fx,fy=metric(assert(focus))
            local screen=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(placed:get_point().handle))
            local w,h=y3.ui.get_window_width(),y3.ui.get_window_height()
            local u,v=-9,-9
            if screen and w>0 and h>0 then u,v=screen:get_x()/w,screen:get_y()/h end
            local shown=u>0 and u<1 and v>0 and v<1
            local detail=('source=%d x=%.3f y=%.3f focus_x=%.3f focus_y=%.3f attack_banned=%d camp_panel=%d u=%.4f v=%.4f in_view=%d hero_banned=%d')
                :format(source,x,y,fx,fy,placed:has_state('禁止普攻') and 1 or 0,camp:is_visible() and 1 or 0,u,v,shown and 1 or 0,player_unit:has_state('禁止普攻') and 1 or 0)
            return shown and (fx-hx)^2+(fy-hy)^2<170^2,detail
        end
        local function remember(trigger) hooks[#hooks+1]=trigger end
        local function separation(a,b)
            if not a or not b or not a:is_exist() or not b:is_exist() then return 'distance_cm=na' end
            local x,y=metric(a:get_point())
            local tx,ty=metric(b:get_point())
            return ('source_x=%.3f source_y=%.3f target_x=%.3f target_y=%.3f distance_cm=%.3f')
                :format(x,y,tx,ty,math.sqrt((x-tx)^2+(y-ty)^2))
        end
        local function mark_cast(kind,data)
            rec(kind,('source=%d ability=%s ability_instance=%s target=%d'):format(uid(data.unit),tostring(key(data.ability)),tostring(skill_id(data.ability)),uid(data.ability_target_unit))..' '..separation(data.unit,data.ability_target_unit))
        end
        remember(skill:event('施法-开始',function(_,data) mark_cast('CAST_START',data) end))
        remember(skill:event('施法-出手',function(_,data) mark_cast('CAST_FIRE',data) end))
        local function projectile_event(kind,data)
            local shot=data.projectile
            if not shot then return end
            local origin=shot:get_owner()
            local rel=shot:get_ability()
            local parent=rel and rel:get_owner()
            -- Keep the configured projectile even if its owner is not yet readable at creation.
            if uid(origin)==source or uid(parent)==source or key(shot)==134256348 then
                rec(kind,('source=%d ability_owner=%d projectile=%d projectile_key=%s ability=%s ability_instance=%s')
                    :format(uid(origin),uid(parent),shot:get_id(),tostring(key(shot)),tostring(key(rel)),tostring(skill_id(rel))))
            end
        end
        remember(y3.game:event('投射物-创建',function(_,data) projectile_event('PROJECTILE',data) end))
        local function elapsed(seconds)
            local start=clock()
            repeat wait(1) until clock()-start>=seconds*1000000000
        end
        local function stage(tag,duration,begin,finish)
            phase=tag
            rec('BEGIN',('seconds=%.1f'):format(duration))
            if begin then begin() end
            elapsed(duration)
            local _,detail=pose()
            rec('POSE',detail)
            if finish then finish() end
            rec('END','')
        end
        local positions={near={{330,0},{0,475}},far={{2050,140},{2120,-310}}}
        local specs={{kind='EN_001',model=203042,hp=30,name='灰壳爬兽'},
                     {kind='EN_005',model=101479,hp=40,name='蚀液喷兽'}}
        local templates=require('mifa_enemy_templates')
        local function spawn(range)
            assert(#targets==0)
            for i,s in ipairs(specs) do
                local xy=positions[range][i]
                local point=ctx.point(hx+xy[1],hy+xy[2])
                local unit,template,path=templates.create(owner,s.model,point,false)
                assert(unit and unit:is_alive() and key(unit)==template and unit:get_model()==s.model)
                -- Both arms use stationary real targets. The placed unit receives no attack order.
                unit:add_state('禁止普攻');unit:add_state('禁止施法');unit:add_state('禁止移动')
                unit:set_alert_range(0);unit:set_reward_exp(0);unit:set_attr('最大生命',s.hp);unit:set_hp(s.hp)
                unit:set_name(s.name);unit:set_blood_bar_type(65537);unit:set_name_show_type('单位名')
                if s.kind=='EN_001' then y3.game.set_object_color(unit,102,118,138,44) end
                local obj={unit=unit,id=uid(unit),kind=s.kind,hp=s.hp,hooks={}}
                targets[#targets+1]=obj
                local x,y=metric(unit:get_point())
                rec('TARGET',('target=%d kind=%s model=%d template=%s model_path=%s hp=%.2f x=%.3f y=%.3f')
                    :format(obj.id,obj.kind,s.model,tostring(template),tostring(path),unit:get_hp(),x,y)..' '..separation(placed,unit))
                local function hurt(kind,data)
                    local attacker,victim,ability=data.source_unit,data.target_unit,data.ability
                    rec(kind,('watched=%d source=%d source_key=%s target=%d ability=%s ability_instance=%s damage=%s normal=%s')
                        :format(obj.id,uid(attacker),tostring(key(attacker)),uid(victim),tostring(key(ability)),tostring(skill_id(ability)),tostring(data.damage),kind=='HIT' and tostring(data.is_normal_hit) or 'na')..' '..separation(attacker,victim)
                            ..' hp_now='..tostring(victim and victim:is_exist() and victim:get_hp() or 0))
                end
                obj.hooks[1]=unit:event('单位-受到伤害后',function(_,data) hurt('HIT',data) end)
                obj.hooks[2]=unit:event('单位-死亡',function(_,data) hurt('DEATH',data) end)
            end
        end
        local function clear()
            for _,obj in ipairs(targets) do
                local u=obj.unit
                local alive=u:is_exist() and u:is_alive()
                local x,y=-99999,-99999
                if u:is_exist() then x,y=metric(u:get_point()) end
                rec('TARGET_END',('target=%d exists=%d alive=%d hp=%.3f x=%.3f y=%.3f')
                    :format(obj.id,u:is_exist() and 1 or 0,alive and 1 or 0,u:is_exist() and u:get_hp() or 0,x,y))
                for _,trigger in ipairs(obj.hooks) do trigger:remove() end
                if u:is_exist() then u:remove() end
            end
            targets={}
        end
        stage('camp_idle',7)
        stage('camera_only',8,function()
            -- The regular camera follows the hero and restores that follow every 50 ms.
            -- Keep the expedition idle and use its unarmed hero only as the camera carrier.
            player_unit:set_point(ctx.point(hx-64,hy-48),false)
            await(function() return pose() end,80,'the placed actor never entered the gameplay camera')
            local _,detail=pose()
            rec('IN_VIEW',detail)
        end)
        stage('out_of_range',8,function() spawn('far') end,clear)
        stage('before_attack',5)
        for i=1,3 do
            stage('near_'..i,8,function() spawn('near') end,clear)
            if i<3 then stage('rest_'..i,3.5) end
        end
        stage('final_quiet',7)
        for _,trg in ipairs(hooks) do trg:remove() end
        if arm=='disabled' and not originally_forbidden then placed:remove_state('禁止普攻') end
        assert(placed:has_state('禁止普攻')==originally_forbidden)
        player_unit:set_point(camp_point,false)
        y3.player.with_local(function(p)
            camp:set_visible(true)
            y3.camera.set_camera_follow_unit(p,player_unit,0,0,0)
        end)
        check('placed_actor_source_and_targets_recorded',ctx.training.phase()=='prepare' and #targets==0,
            'models=2 far_waves=1 near_waves=3')
        if arm=='normal' and originally_forbidden then
            -- Complete the shared expedition start and ordinary spell/XP path after the measured windows.
            owners('placed_start_real_expedition',function() return ctx.round_view.test_native_click('start') end)
            await(function()return ctx.training.phase()=='battle' and ctx.tick()>0 end,160,'expedition start failed')
            ctx.enemies.set_spawning(false)
            ctx.enemies.set_ai(false)
            ctx.combat.set_autocast(false)
            local hero=assert(ctx.combat.hero(1))
            local enemy
            for _,site in ipairs(ctx.layout.enemy_spawn_points) do
                enemy=ctx.enemies.spawn(site.x,site.y,{kind='EN_001',hp=2,stationary=true})
                if enemy then break end
            end
            assert(enemy,'no normal spawn site')
            local p=hero.unit:get_point()
            enemy.unit:set_point(ctx.point(p:get_x()+110,p:get_y()),false)
            local before=ctx.growth.state().total
            assert(ctx.combat.cast(hero,enemy))
            await(function() return enemy.death_recorded and enemy.xp_orb_id end,150,'hero spell failed to drop a shard')
            await(function() return ctx.growth.state().total==before+4 end,150,'shard not collected')
            check('placed_player_spell_and_pickup',enemy.last_source==1 and enemy.deaths==1 and enemy.hits==1
                and hero.unit:get_id()~=source and placed:has_state('禁止普攻'),
                ('hero_native=%d target_native=%d spell_key=%s hits=%d deaths=%d orb=%s xp_before=%d xp_after=%d')
                    :format(hero.unit:get_id(),enemy.unit:get_id(),tostring(enemy.last_key),enemy.hits,enemy.deaths,
                        tostring(enemy.xp_orb_id),before,ctx.growth.state().total))
        end
    end)
end
return Probe

