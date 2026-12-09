-- Two native owners earn the spell and imprint through ordinary reward flows.
local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL,IMPRINT='SP_005','AU_072'
local function pick(first,second)return function(id)return id==1 and first or (second or first) end end
local function same(a,b)return math.abs(a-b)<0.03 end
local function at(ctx,unit,x,y) unit:stop();unit:set_point(ctx.point(x,y),false) end
local function distance(unit,x,y)
    local p=unit:get_point()
    return math.sqrt((p:get_x()-x)^2+(p:get_y()-y)^2)
end

function Check.start(ctx)
    local field=require('mifa_cardinal_check')
    return require('mifa_native_scenario').start(ctx,'STEPMARK',130,function(wait,await,check,owners)
        assert(ctx.expected_players==2 and ctx.expedition and ctx.pace_profile=='tuned' and ctx.expanded_spells)
        local combat=ctx.combat
        owners('prepare',function() return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6)
        owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'normal expedition did not start')
        local hero,origin,ox,oy,spawn,pick_cards,level_up=field.field_targets_and_cards(ctx,wait,await,owners,'stepmark')
        local peer=assert(combat.hero(2))
        level_up(2,pick('UG_008'))
        level_up(3,pick('SP_006'))
        level_up(4,pick('UG_008'))
        level_up(5,pick('SP_006','SP_003'))
        level_up(6,pick('SP_011','SP_003'))
        level_up(7,pick('SP_011','SP_007'))
        level_up(8,pick('UG_008'))
        level_up(9,pick('SP_011','SP_006'))
        level_up(10,pick('SP_006','SP_007'))
        level_up(11,pick(SPELL,'SP_006'))
        wait(2)
        local function owner_rank(rank)
            local stats=combat.spell_stats(hero,SPELL)
            assert(stats.spell_level==rank and combat.spell_stats(peer,SPELL).spell_level==0)
            owners('hud_rank_'..rank,function(seat)
                local text=ctx.growth_view.inspect().build_text or ''
                if seat==1 then return text:find('行震印 '..rank..'级',1,true)~=nil end
                return text:find('行震印',1,true)==nil
            end)
        end
        owner_rank(1)
        assert(not combat.cast_spell(peer,SPELL))
        local inside=spawn(ox+30,oy)
        local edge=spawn(ox+120,oy)
        local function drop()
            at(ctx,hero.unit,ox,oy)
            at(ctx,peer.unit,ox-600,oy+300)
            local a=assert(combat.cast_spell(hero,SPELL))
            assert(distance(hero.unit,a.x,a.y)>a.trigger)
            at(ctx,inside.unit,a.x+30,a.y)
            at(ctx,edge.unit,a.x+120,a.y)
            assert(distance(inside.unit,a.x,a.y)<85 and distance(edge.unit,a.x,a.y)>85
                and distance(edge.unit,a.x,a.y)<170)
            return a
        end
        local function hp(target)return target.unit:get_hp() end
        local initial=drop()
        wait(2)
        assert(initial.pulse==0 and same(hp(inside),800))
        at(ctx,peer.unit,initial.x,initial.y)
        wait(2)
        check('peer_and_enemy_cannot_trigger',initial.pulse==0 and not initial.ended and same(hp(inside),800),
            ('area=%d peer=%d enemy=%d peer_distance=%.2f enemy_hp=%.2f'):format(initial.id,peer.id,inside.id,distance(peer.unit,initial.x,initial.y),hp(inside)))
        at(ctx,peer.unit,ox-600,oy+300)
        hero.unit:move_to_pos(ctx.point(initial.x,initial.y))
        await(function()return initial.ended~=nil end,30,'walking owner did not activate the mark')
        hero.unit:stop()
        check('owner_walks_on_mark',initial.ended=='owner_contact' and initial.pulse==1
            and same(hp(inside),780) and same(hp(edge),780),
            ('area=%d owner=%d inner=%d outer=%d owner_distance=%.2f inner_hp=%.2f outer_hp=%.2f'):
            format(initial.id,hero.id,inside.id,edge.id,distance(hero.unit,initial.x,initial.y),hp(inside),hp(edge)))
        local function walk_leg(label,x,y,arrived)
            local samples=0
            local previous_tick
            hero.unit:move_to_pos(ctx.point(x,y))
            await(function()
                local tick=ctx.tick()
                local d=distance(hero.unit,initial.x,initial.y)
                if previous_tick~=tick then
                    samples=samples+1
                    ctx.record('STEPMARK_WALK',('area=%d leg=%s distance=%.2f inner_hp=%.2f outer_hp=%.2f'):
                        format(initial.id,label,d,hp(inside),hp(edge)))
                    previous_tick=tick
                end
                return arrived(d)
            end,32,'native '..label..' move did not reach its destination')
            hero.unit:stop()
            return samples
        end
        local outward=walk_leg('out',ox,oy,function(d)return d>=145 end)
        local inward=walk_leg('back',initial.x,initial.y,function(d)return d<=55 end)
        check('return_same_mark',outward>=3 and inward>=3 and initial.pulse==1 and same(hp(inside),780) and same(hp(edge),780),
            ('area=%d pulses=%d out_samples=%d back_samples=%d inner_hp=%.2f outer_hp=%.2f'):
            format(initial.id,initial.pulse,outward,inward,hp(inside),hp(edge)))
        local blank=drop()
        await(function()return blank.ended~=nil end,44,'base mark outlived its time limit')
        check('ordinary_expiry',blank.ended=='expired' and blank.pulse==0 and same(hp(inside),780) and same(hp(edge),780),
            ('area=%d lifetime=%d inner_hp=%.2f outer_hp=%.2f'):format(blank.id,ctx.tick()-blank.born,hp(inside),hp(edge)))
        level_up(12,pick('UG_008'))
        level_up(13,pick(SPELL,'SP_003'))
        wait(2)
        owner_rank(2)
        ctx.seek_stepmark_seal()
        field.break_active_seals(ctx,hero,await)
        pick_cards('expansion_imprint','event',pick(IMPRINT,'AU_007'))
        wait(2)
        check('exclusive_imprint',not combat.preview_upgrade(hero,IMPRINT) and not combat.preview_upgrade(peer,IMPRINT),
            'owner=1 reward=AU_072')
        local after=drop()
        await(function()return ctx.tick()>=after.expires-1 end,42,'expiry boundary not reached')
        assert(not after.ended and after.pulse==0 and same(hp(inside),780))
        await(function()return after.ended~=nil end,3,'missing aftershock')
        check('small_aftershock',after.ended=='aftershock' and after.pulse==1 and same(hp(inside),758) and same(hp(edge),780),
            ('area=%d inner=%d outer=%d inner_dist=%.2f outer_dist=%.2f inner_hp=%.2f outer_hp=%.2f lifetime=%d'):
            format(after.id,inside.id,edge.id,distance(inside.unit,after.x,after.y),distance(edge.unit,after.x,after.y),hp(inside),hp(edge),ctx.tick()-after.born))
        local pressed=drop()
        wait(2)
        at(ctx,hero.unit,pressed.x,pressed.y)
        await(function()return pressed.ended~=nil end,4,'owner contact missing with imprint')
        await(function()return ctx.tick()>pressed.expires end,44,'did not pass original expiry')
        check('activated_mark_has_no_aftershock',pressed.ended=='owner_contact' and pressed.pulse==1
            and same(hp(inside),736) and same(hp(edge),758),('area=%d inner_hp=%.2f outer_hp=%.2f pulses=%d'):
            format(pressed.id,hp(inside),hp(edge),pressed.pulse))
        combat.finish_round()
        owners('finished',function()return #combat.area_instances()==0 and combat.area_fx_count()==0 end)
    end)
end
return Check

