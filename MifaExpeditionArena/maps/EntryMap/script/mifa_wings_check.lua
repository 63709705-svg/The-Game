-- Four short native casts isolate target selection, redirection, loss of the last target and cleanup.
local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_004'
local function pos(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end

local function capture(ctx,wait,stage,wing)
    if arg.lua_mifa_capture~='yes' then return end
    local freeze=wing and not wing.ended
    if freeze then ctx.set_test_pause(true);wait(3) end
    y3.player.with_local(function(player)
        local v=ctx.wings_view.inspect(1,wing and wing.id)
        local shown=v and v.visible
        local detail=('stage=%s viewer=%d shown=%d width=%.2f height=%.2f'):format(stage,player:get_id(),
            shown and 1 or 0,y3.ui.get_window_width(),y3.ui.get_window_height())
        if shown then
            detail=detail..(' cast=%d age=%d target=%d angle=%.3f world_x=%.3f world_y=%.3f x=%.2f y=%.2f tx=%.2f ty=%.2f mx=%.2f my=%.2f'):
                format(wing.id,wing.age,wing.target.id,wing.angle,wing.x,wing.y,v.x,v.y,v.tx,v.ty,v.mx,v.my)
        end
        ctx.record('WINGSCHECK_SCREEN',detail)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('wings_%s_p%d_%s'):format(ctx.run,player:get_id(),stage),1280,720)
    end)
    if freeze then wait(2);ctx.set_test_pause(false) end
end

function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'WINGSCHECK',180,function(wait,await,check,owners)
        assert(ctx.expected_players==2 and ctx.expedition and ctx.pace_profile=='tuned' and ctx.expanded_spells)
        local combat=ctx.combat
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6)
        owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'expedition did not start')
        local hero,_,ox,oy,spawn,_,level_up=require('mifa_cardinal_check').field_targets_and_cards(ctx,wait,await,owners,'wings')
        local peer=assert(combat.hero(2))
        local function clear()
            for _,a in ipairs(combat.enemies()) do combat.remove(a,'wings_range_reset') end
        end
        local function target(phase,role,x,y)
            local a=spawn(ox+x,oy+y,'EN_001',8000)
            local ax,ay=pos(a)
            ctx.record('WINGSCHECK_TARGET',('phase=%s role=%s target=%d x=%.3f y=%.3f hp=%.2f'):
                format(phase,role,a.id,ax,ay,a.unit:get_hp()))
            return a
        end
        local function earn_rank(rank,level,peer_card)
            level_up(level,function(id)return id==1 and SPELL or peer_card end)
            wait(3)
            local s=combat.spell_stats(hero,SPELL)
            assert(s.spell_level==rank and combat.spell_stats(peer,SPELL).spell_level==0)
            owners('hud_'..rank,function(id)
                local text=ctx.growth_view.inspect().build_text or ''
                if id==1 then return text:find('游翎 '..rank..'级',1,true)~=nil end
                return text:find('游翎',1,true)==nil
            end)
            clear()
            return s
        end
        local function follow(w,phase,targets,before_next_tick)
            local last=-1
            await(function()
                if w.age~=last then
                    assert(w.age==last+1,'missing pursuit age')
                    last=w.age
                    ctx.record('WINGSCHECK_PATH',('phase=%s id=%d age=%d x=%.3f y=%.3f target=%d hits=%d ended=%s'):
                        format(phase,w.id,w.age,w.x,w.y,w.target and w.target.id or 0,w.hits,w.ended or 'active'))
                    for _,a in ipairs(targets) do
                        local exists=a.unit:is_exist()
                        local hp=exists and a.unit:get_hp() or 0
                        ctx.record('WINGSCHECK_HEALTH',('phase=%s age=%d target=%d alive=%d hp=%.2f'):
                            format(phase,w.age,a.id,combat.targetable(a) and 1 or 0,hp))
                    end
                    if before_next_tick and not w.ended then before_next_tick(w) end
                end
                return w.ended~=nil
            end,50,'flight exceeded its configured lifespan')
        end
        local function kill_locked(w,a,phase)
            assert(w.target==a and combat.targetable(a) and a.unit:get_hp()==8000)
            local ax,ay=pos(a)
            local distance=math.sqrt((w.x-ax)^2+(w.y-ay)^2)
            assert(distance>w.speed,'external death would coincide with contact')
            a.unit:kill_by(peer.unit)
            assert(not a.unit:is_alive() and not combat.targetable(a))
            ctx.record('WINGSCHECK_DEATH',('phase=%s cast=%d age=%d target=%d before=8000 after=%.2f distance=%.3f'):
                format(phase,w.id,w.age,a.id,a.unit:get_hp(),distance))
        end
        -- Build and reward cards below all go through the shared native buttons.
        local common={'UG_006','SP_006','UG_006','SP_003','SP_003','SP_011','UG_006','SP_011','SP_006',
            'SP_006','UG_006','SP_003','SP_003','SP_003','UG_006','SP_011','SP_006'}
        for level=2,18 do level_up(level,function()return common[level-1] end) end
        local base=earn_rank(1,19,'SP_018')
        peer.unit:stop()
        peer.unit:set_point(ctx.point(ox+230,oy+140),false)
        local a=target('chain','first',310,0)
        local b=target('chain','second',625,0)
        local c=target('chain','third',875,80)
        local spare=target('chain','fourth',1100,40)
        assert(not combat.cast_spell(peer,SPELL),'non-owner cast against live targets')
        local first=assert(combat.cast_spell(hero,SPELL))
        follow(first,'chain',{a,b,c,spare})
        check('three_distinct',first.ended=='target_cap' and first.hits==3 and not combat.wings.current(hero)
            and math.abs(a.unit:get_hp()-(8000-base.damage))<.04 and a.unit:get_hp()==b.unit:get_hp()
            and b.unit:get_hp()==c.unit:get_hp() and spare.unit:get_hp()==8000,
            ('cast=%d first=%d second=%d third=%d fourth=%d damage=%.3f'):format(first.id,a.id,b.id,c.id,spare.id,base.damage))
        clear()
        level_up(20,function()return 'UG_008' end)
        local advanced=earn_rank(2,21,'SP_006')
        local lead=target('redirect','first',420,0)
        local lost=target('redirect','lost',740,0)
        local next_target=target('redirect','next',810,180)
        local final=target('redirect','last',1080,100)
        wait(4)
        capture(ctx,wait,'idle')
        wait(4)
        local w=assert(combat.cast_spell(hero,SPELL))
        local killed,redirected=false,false
        follow(w,'redirect',{lead,lost,next_target,final},function(active)
            if active.age==3 then capture(ctx,wait,'chase',active) end
            if not killed and active.target==lost and active.x>ox+470 then
                kill_locked(active,lost,'redirect')
                killed=true
            elseif killed and not redirected and active.target==next_target then
                capture(ctx,wait,'redirect',active)
                redirected=true
            end
        end)
        local expected=8000-advanced.damage
        check('replacement_chain',killed and redirected and w.ended=='target_cap' and w.hits==3
            and math.abs(lead.unit:get_hp()-expected)<.04 and math.abs(next_target.unit:get_hp()-expected)<.04
            and math.abs(final.unit:get_hp()-expected)<.04 and not combat.wings.current(hero),
            ('cast=%d first=%d lost=%d next=%d last=%d damage=%.3f'):format(w.id,lead.id,lost.id,next_target.id,final.id,advanced.damage))
        wait(5)
        capture(ctx,wait,'ended',w)
        wait(4)
        clear()
        local remote=target('empty','out_of_range',1500,-700)
        check('no_initial_target',not combat.cast_spell(hero,SPELL) and #combat.wings.instances()==0,
            ('far=%d hp=%.2f'):format(remote.id,remote.unit:get_hp()))
        local only=target('empty','only',360,90)
        local single=assert(combat.cast_spell(hero,SPELL))
        follow(single,'empty',{only,remote},function(active)
            if active.age==2 then kill_locked(active,only,'empty') end
        end)
        check('no_remaining_target',single.ended=='no_target' and single.hits==0 and remote.unit:get_hp()==8000
            and #combat.wings.instances()==0,('cast=%d only=%d far=%d'):format(single.id,only.id,remote.id))
        local witness=target('cleanup','witness',360,0)
        local cut=assert(combat.cast_spell(hero,SPELL))
        wait(2)
        assert(cut.target==witness and combat.wings.current(hero)==cut and cut.hits==0)
        combat.finish_round()
        check('round_cleanup',cut.ended=='round_ended' and #combat.wings.instances()==0 and #combat.enemies()==0
            and not combat.cast_spell(hero,SPELL),('cast=%d age=%d'):format(cut.id,cut.age))
        wait(4)
        owners('finished',function()
            local v=ctx.wings_view.inspect(hero.id,cut.id)
            return not combat.wings.current(hero) and not (v and v.visible)
        end)
    end)
end
return Check
