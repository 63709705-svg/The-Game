-- Two players earn the same beam through ordinary card selection. Only one takes Seeking Beam.
local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL,IMPRINT='SP_001','AU_003'
local function near(a,b)return math.abs(a-b)<.03 end
local function distance(source,target)
    local p,q=source.unit:get_point(),target.unit:get_point()
    return math.sqrt((q:get_x()-p:get_x())^2+(q:get_y()-p:get_y())^2)
end
local function capture(ctx)
    if arg.lua_mifa_capture~='yes' then return end
    y3.player.with_local(function(player)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('seeking_%s_p%d_divided_locks'):format(ctx.run,player:get_id()),1280,720)
    end)
end

function Check.earn_beam_imprint(ctx,wait,await,check,owners,prefix,imprint,level15_pick)
    assert(ctx.expected_players==2 and ctx.expedition and ctx.pace_profile=='tuned' and ctx.expanded_spells)
    local combat=ctx.combat
    owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
    wait(6)
    owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
    await(function()return ctx.training.phase()=='battle' end,80,'expedition did not start')
    local field=require('mifa_cardinal_check')
    local owner,_,ox,oy,spawn,pick_cards,level_up=field.field_targets_and_cards(ctx,wait,await,owners,prefix)
    local peer=assert(combat.hero(2))
    local normal={'UG_006','SP_006','UG_006','SP_006','SP_011','SP_011','UG_006','SP_011','SP_006','SP_006','UG_006','SP_003',SPELL}
    for level=2,14 do level_up(level,function()return normal[level-1] end) end
    wait(2)
    local a,b=combat.spell_stats(owner,SPELL),combat.spell_stats(peer,SPELL)
    check('equal_before_seal',a.spell_level==1 and b.spell_level==1 and near(a.damage,145.6) and near(b.damage,145.6),
        ('owner=1 peer=2 level=1 strong=4 damage1=%.2f damage2=%.2f'):format(a.damage,b.damage))
    if level15_pick then
        level_up(15,function()return level15_pick end)
        wait(2)
    end
    ctx.seek_beam_seal()
    field.break_active_seals(ctx,owner,await)
    pick_cards('expansion_imprint','event',function(id)return id==1 and imprint or 'AU_007' end)
    wait(2)
    return owner,peer,ox,oy,spawn
end

function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'SEEKING',135,function(wait,await,check,owners)
        local combat=ctx.combat
        local owner,peer,ox,oy,spawn=Check.earn_beam_imprint(ctx,wait,await,check,owners,'seeking',IMPRINT)
        local a,b=combat.spell_stats(owner,SPELL),combat.spell_stats(peer,SPELL)
        check('owned_additive_bonus',a.ranks.AU_003==1 and (b.ranks.AU_003 or 0)==0 and near(a.damage,182) and near(b.damage,145.6)
            and near(a.frequency,2.09) and near(b.frequency,2.09) and near(a.cast_range,750) and near(b.cast_range,750),
            ('owner=1 peer=2 damage1=%.2f damage2=%.2f rate=%.2f range=%.2f'):format(a.damage,b.damage,a.frequency,a.cast_range))
        for _,actor in ipairs(combat.enemies()) do combat.remove(actor,'seeking_range_setup') end
        owner.unit:stop();owner.unit:set_point(ctx.point(ox,oy),false)
        peer.unit:stop();peer.unit:set_point(ctx.point(ox-70,oy-95),false)
        local nearest=spawn(ox+90,oy+120,'EN_001',9000)
        local middle=spawn(ox-252,oy+336,'EN_001',5500)
        local far=spawn(ox+420,oy-560,'EN_001',8000)
        nearest.unit:set_hp(1800)
        far.unit:set_hp(5600)
        local function hp(target)return target.unit:get_hp() end
        local function max_hp(target)return target.unit:get_attr('最大生命') end
        assert(distance(peer,far)<750 and distance(owner,far)<750)
        assert(distance(owner,nearest)<distance(owner,middle) and distance(peer,nearest)<distance(peer,middle))
        check('target_field',hp(far)>hp(middle) and hp(middle)>hp(nearest) and max_hp(nearest)>max_hp(far)
            and hp(middle)/max_hp(middle)>hp(far)/max_hp(far),
            ('near=%d mid=%d far=%d near_hp=%.2f mid_hp=%.2f far_hp=%.2f near_max=%.2f mid_max=%.2f far_max=%.2f owner_to_far=%.2f peer_to_far=%.2f'):
            format(nearest.id,middle.id,far.id,hp(nearest),hp(middle),hp(far),max_hp(nearest),max_hp(middle),max_hp(far),distance(owner,far),distance(peer,far)))
        local stamp
        local function step(phase)
            local tick=ctx.tick()
            if stamp==tick then return end
            stamp=tick
            -- Request only this spell on each active tick. The production cast gate decides which requests deal damage.
            combat.cast_spell(owner,SPELL)
            combat.cast_spell(peer,SPELL)
            local left,right=combat.beam.current(owner),combat.beam.current(peer)
            local p=far.unit:get_point()
            ctx.record('SEEKING_STEP',('phase=%s far_x=%.2f far_y=%.2f distance=%.2f near_hp=%.2f mid_hp=%.2f far_hp=%.2f beam1=%d target1=%d beam2=%d target2=%d'):
                format(phase,p:get_x(),p:get_y(),distance(owner,far),hp(nearest),hp(middle),hp(far),left and left.id or 0,left and left.target.id or 0,
                    right and right.id or 0,right and right.target.id or 0))
        end
        step('first')
        local preferred,ordinary=assert(combat.beam.current(owner)),assert(combat.beam.current(peer))
        check('different_targets',preferred.target==far and ordinary.target==nearest and near(hp(far),5418)
            and near(hp(nearest),1654.4) and near(hp(middle),5500),
            ('beam1=%d target1=%d beam2=%d target2=%d'):format(preferred.id,far.id,ordinary.id,nearest.id))
        await(function()step('rank_changed');return preferred.pulses>=2 and ordinary.pulses>=2 end,15,'missing normal pulse')
        capture(ctx)
        await(function()step('rank_changed');return preferred.pulses>=3 and ordinary.pulses>=3 end,15,'missing third pulse')
        check('kept_after_rank_flip',combat.beam.current(owner)==preferred and hp(middle)>hp(far) and near(hp(far),5054)
            and near(hp(nearest),1363.2) and near(hp(middle),5500),
            ('beam=%d remaining=%.2f new_highest=%.2f pulses=%d'):format(preferred.id,hp(far),hp(middle),preferred.pulses))
        local goal=ctx.point(ox+504,oy-672)
        assert(far.unit:can_walk_to(far.unit:get_point(),goal))
        far.unit:move_to_pos(goal)
        await(function()step('walking');return distance(owner,far)>805 end,60,'living enemy did not walk across range')
        far.unit:stop()
        local start=ctx.tick()
        local held=hp(far)
        await(function()step('outside');return ctx.tick()>=start+25 end,29,'outside hold incomplete')
        local new=assert(combat.beam.current(owner))
        check('out_of_range_switch',preferred.ended=='target_out_of_range' and not preferred.fx and new.id~=preferred.id
            and new.target==middle and new.pulses>=2 and near(hp(far),held)
            and combat.beam.current(peer)==ordinary and ordinary.target==nearest,
            ('old=%d next=%d ordinary=%d far=%d mid=%d from=%d to=%d before=%.2f after=%.2f'):
            format(preferred.id,new.id,ordinary.id,far.id,middle.id,start,ctx.tick(),held,hp(far)))
        combat.finish_round()
        owners('finished',function()return not combat.beam.current(owner) and not combat.beam.current(peer) and not new.fx and not ordinary.fx end)
    end)
end
return Check

