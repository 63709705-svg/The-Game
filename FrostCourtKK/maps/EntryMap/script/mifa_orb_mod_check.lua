-- Runs in a fresh training battle with spawning and autocast disabled by the scenario.
local Check={}

function Check.run(ctx,wait,await,check)
    local combat=ctx.combat
    local hero=assert(combat.hero(1))
    local saved={}
    local function place(actor,x,y)
        actor.unit:stop()
        actor.unit:set_point(ctx.point(x,y),false)
    end
    for _,actor in ipairs(combat.heroes()) do
        local p=actor.unit:get_point()
        saved[#saved+1]={actor=actor,x=p:get_x(),y=p:get_y(),hp=actor.unit:get_hp()}
        place(actor,-250*actor.id,-650)
    end
    place(hero,0,0)
    local function enemy(x,y,hp)
        for _,p in ipairs({{x,y},{500,-380},{-440,190},{100,-600}}) do
            local actor=ctx.enemies.spawn(p[1],p[2],{hp=hp,stationary=true,fixture=true})
            if actor then place(actor,x,y);return actor end
        end
        error('orb_fixture_spawn_failed')
    end
    local function children(parent)
        local found={}
        for _,shot in ipairs(combat.projectiles()) do
            if shot.parent==parent.id then found[#found+1]=shot end
        end
        return found
    end
    local function resolved(shot)
        await(function() return shot.resolved end,30,'orb_no_contact_'..shot.id)
    end
    local function remove(...)
        for _,a in ipairs({...}) do combat.remove(a,'orb_fixture') end
    end
    local function candidates(stage,...)
        for _,a in ipairs({...}) do
            local p=a.unit:get_point()
            ctx.record('ORB_CANDIDATE',('stage=%s actor=%d x=%.2f y=%.2f hp=%.2f max_hp=%.2f alive=%d immune=%d range=%.2f')
                :format(stage,a.id,p:get_x(),p:get_y(),a.unit:get_hp(),a.unit:get_attr('最大生命'),
                    a.unit:is_alive() and 1 or 0,a.unit:has_state('无敌') and 1 or 0,combat.spell_stats(hero).cast_range))
        end
    end

    local ranks=combat.spell_stats(hero).ranks
    assert(ranks.AU_007==0 and ranks.AU_008==0 and ranks.AU_009==0,'orb_fixture_needs_fresh_build')
    local older=enemy(290,250,400)
    local newer=enemy(640,-140,200)
    local outside=enemy(1800,500,900)
    local shield=enemy(400,-430,700)
    shield.unit:add_state('无敌')
    older.unit:set_hp(100)
    newer.unit:set_hp(160)
    assert(combat.apply_upgrade(hero,'AU_009'))
    candidates('current',older,newer,outside,shield)
    local shot=assert(combat.cast_spell(hero,'SP_003'))
    check('hunt_highest_current_hp',shot.aim==newer.id and older.unit:get_hp()==100 and newer.unit:get_hp()==160,
        ('cast=%d aim=%d expected=%d near=%d near_hp=%.0f far_hp=%.0f outside=%d immune=%d')
        :format(shot.id,shot.aim,newer.id,older.id,older.unit:get_hp(),newer.unit:get_hp(),outside.id,shield.id))
    resolved(shot)
    place(older,650,200)
    place(newer,260,-200)
    older.unit:set_hp(130)
    newer.unit:set_hp(130)
    candidates('tie',older,newer,outside,shield)
    local tie=assert(combat.cast(hero))
    check('hunt_tie_stable_id',tie.aim==older.id and older.id<newer.id and older.unit:get_hp()==newer.unit:get_hp(),
        ('cast=%d aim=%d expected=%d other=%d hp=%.0f'):format(tie.id,tie.aim,older.id,newer.id,older.unit:get_hp()))
    resolved(tie)
    remove(older,newer,outside,shield)

    assert(combat.apply_upgrade(hero,'AU_008'))
    local first=enemy(180,0,120)
    local left=enemy(420,190,120)
    local right=enemy(420,-190,120)
    local parent=assert(combat.cast(hero,first))
    resolved(parent)
    local pair=children(parent)
    check('split_contact_two_children',parent.hit_actor==first and #pair==2 and pair[1].generation==1 and pair[2].generation==1
        and pair[1].aim==left.id and pair[2].aim==right.id and pair[1].source==hero and pair[2].source==hero,
        ('parent=%d count=%d left=%d right=%d'):format(parent.id,#pair,left.id,right.id))
    assert(#pair==2,'orb_expected_two_children')
    local a,b=pair[1],pair[2]
    check('split_child_stats',a.damage==parent.damage*.5 and b.damage==a.damage
        and a.radius==parent.radius*.75 and b.radius==a.radius
        and a.scale==parent.scale*.75 and b.scale==a.scale,
        ('parent=%d first=%d second=%d damage=%.2f radius=%.2f scale=%.4f'):format(parent.id,a.id,b.id,a.damage,a.radius,a.scale))
    resolved(a);resolved(b)
    check('split_child_hit_stops_generation',a.hit_actor==left and b.hit_actor==right
        and first.hits==1 and left.hits==1 and right.hits==1 and #children(a)==0 and #children(b)==0
        and first.unit:get_hp()==120-parent.damage and left.unit:get_hp()==120-a.damage and right.unit:get_hp()==120-b.damage,
        ('parent=%d first=%d second=%d left_hp=%.1f right_hp=%.1f outstanding=%d')
        :format(parent.id,a.id,b.id,left.unit:get_hp(),right.unit:get_hp(),#combat.projectiles()))
    remove(first,left,right)

    local mate=combat.hero(2)
    if mate then
        place(mate,160,0)
        local far=enemy(500,0,200)
        local before=mate.unit:get_hp()
        local allied=assert(combat.cast(hero,far))
        resolved(allied)
        check('split_friendly_no_children',allied.hit_actor==mate and allied.relation=='ally' and not allied.can_proc
            and #children(allied)==0 and math.abs((before-mate.unit:get_hp())-allied.damage/10)<.01 and far.hits==0,
            ('cast=%d ally=%d before=%.2f after=%.2f expected_loss=%.2f children=%d procs=%d enemy_hits=%d')
            :format(allied.id,mate.id,before,mate.unit:get_hp(),allied.damage/10,#children(allied),allied.can_proc and 1 or 0,far.hits))
        place(mate,-500,-650)
        remove(far)
    end

    local escape=enemy(600,0,200)
    local expired=assert(combat.cast(hero,escape))
    place(escape,5000,0)
    await(function() return expired.cancel_reason end,65,'orb_expiry_missing')
    local fallback=children(expired)
    check('split_expiry_two_children',expired.cancel_reason=='expired' and not expired.resolved and #fallback==2
        and fallback[1].aim==0 and fallback[2].aim==0 and fallback[1].dy<0 and fallback[2].dy>0,
        ('parent=%d count=%d x=%.2f y=%.2f'):format(expired.id,#fallback,expired.x,expired.y))
    assert(#fallback==2,'orb_expiry_children_missing')
    await(function() return fallback[1].cancel_reason and fallback[2].cancel_reason end,65,'orb_child_expiry_missing')
    check('split_child_expiry_stops_generation',fallback[1].cancel_reason=='expired' and fallback[2].cancel_reason=='expired'
        and #children(fallback[1])==0 and #children(fallback[2])==0 and #combat.projectiles()==0 and escape.hits==0,
        ('parent=%d first=%d second=%d outstanding=%d'):format(expired.id,fallback[1].id,fallback[2].id,#combat.projectiles()))
    remove(escape)
    local removed=enemy(380,0,200)
    local invalid=assert(combat.cast(hero,removed))
    remove(removed)
    await(function() return invalid.cancel_reason end,4,'removed_target_still_tracked')
    check('split_invalid_target_no_children',invalid.cancel_reason=='target_dead' and not invalid.resolved
        and #children(invalid)==0,('cast=%d target=%d'):format(invalid.id,removed.id))
    if mate then
        local anchor=enemy(300,0,120)
        local flank1=enemy(590,170,120)
        local flank2=enemy(590,-170,120)
        assert(combat.apply_upgrade(hero,'AU_007'))
        local last=assert(combat.cast(hero,anchor))
        hero.unit:kill_by(anchor.unit)
        await(function() return hero.death_recorded end,3,'orb_owner_still_alive')
        assert(not combat.cast(hero,anchor) and combat.pending_bursts()==0,'dead_owner_recast')
        resolved(last)
        local heirs=children(last)
        assert(#heirs==2,'orphan_first_failed_to_split')
        resolved(heirs[1]);resolved(heirs[2])
        check('split_orphans_keep_source',not combat.alive(hero) and last.hit_actor==anchor and heirs[1].hit_actor==flank1
            and heirs[2].hit_actor==flank2 and #combat.projectiles()==0
            and math.abs(flank1.unit:get_hp()-(120-heirs[1].damage))<.01 and math.abs(flank2.unit:get_hp()-(120-heirs[2].damage))<.01,
            ('parent=%d first=%d second=%d owner=%d'):format(last.id,heirs[1].id,heirs[2].id,hero.id))
        assert(combat.revive(hero,ctx.point(0,0)))
        remove(anchor,flank1,flank2)
    end
    for _,s in ipairs(saved) do
        place(s.actor,s.x,s.y)
        s.actor.unit:set_hp(s.hp)
    end
    ctx.record('ORB_CHECK_END',('source=%d seats=%d pending=%d'):format(hero.id,#saved,#combat.projectiles()))
end

return Check
