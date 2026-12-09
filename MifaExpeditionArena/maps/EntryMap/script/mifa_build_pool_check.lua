-- Exercise the production reward queue using isolated builds and a separate battle clock.
-- The main scenario covers the actual seats' native XP pickups, offers, and buttons.
local Build=require 'mifa_spell_build'
local Progression=require 'mifa_progression'
local Check={}
function Check.run(ctx,wait,await,check)
    local source=assert(ctx.combat.hero(1))
    local live_build=source.build
    local live_stats=Build.stats(live_build)
    local function isolated(config,seats)
        local tick,serial,logs,awards=0,0,{},{}
        local actors={}
        local point=ctx.point(0,0)
        local unit={is_exist=function() return true end,is_alive=function() return true end,
            get_point=function() return point end,can_walk_to=function() return true end}
        for id=1,seats or 1 do
            actors[id]={id=id,round=1,build=Build.new(7),unit=unit,player=source.player}
        end
        local world={round=function() return 1 end,tick=function() return tick end,point=ctx.point,
            layout={contains=function() return true end,obstacles={}},
            record=function(name,detail) logs[#logs+1]={name=name,detail=detail} end,
            on_choice_award=function(id,option) awards[#awards+1]={id,option} end}
        local combat={hero=function(id) return actors[id] end,
            preview_upgrade=function(h,id,tier,level) return Build.preview(h.build,id,tier,level) end,
            apply_upgrade=function(h,id,tier,level) return Build.apply(h.build,id,tier,level) end}
        config.card_roll=function() return 0 end
        local p=Progression.new(world,combat,config)
        local function choose(id,option)
            local s=p.choice_state(id)
            return p.submit(id,1,s.batch_id,s.reward_id,option,'ui')
        end
        local function grant()
            p.on_seal_success({round=1,tick=tick,event='EV_002'})
            p.activate_pending()
        end
        local function drop(kind)
            serial=serial+1
            local orb=assert(p.on_enemy_death({id=10+serial,team='enemy',round=1,life=1,kind=kind,death_recorded=true},0,0))
            tick=tick+1
            assert(p.try_pickup(orb.id,1))
            for _=1,8 do
                if #p.orbs()==0 then break end
                tick=tick+1
                p.step()
            end
            assert(#p.orbs()==0,'isolated reward did not reach collector')
        end
        return {api=p,heroes=actors,award=grant,choose=choose,drop=drop,logs=logs,awards=awards}
    end
    local function ids(s)
        local result={}
        for _,c in ipairs(s.choices) do result[#result+1]=c.id end
        return table.concat(result,',')
    end
    local function cap(b)
        for _,id in ipairs(Build.imprints) do
            while Build.apply(b,id) do end
        end
    end
    local fresh=isolated({})
    local b=fresh.heroes[1].build
    assert(Build.apply(b,'SP_007'))
    assert(Build.apply(b,'SP_007'))
    check('slots_acquire_and_upgrade',#b.slots==2 and b.slots[2]=='SP_007' and Build.spell_level(b,'SP_007')==2
        and Build.spell_level(b,'SP_003')==1 and Build.spell_level(b,'SP_013')==0
        and Build.stats(b,'SP_007').damage==22 and Build.stats(b,'SP_003').damage==10
        and fresh.api.state().level==1 and Build.stats(b).permanent_rank==7,'slots=2 orb=1 mark=2 team=1 permanent=7')
    -- Occupied catalog slots model a saved four-slot inventory. Only three spells are implemented in this batch.
    b.slots[3],b.slots[4],b.SP_001,b.SP_002='SP_001','SP_002',1,1
    fresh.drop('EN_001'); fresh.drop('EN_005')
    local first=fresh.api.choice_state(1)
    assert(ids(first)=='UG_006,UG_007,UG_008' and fresh.choose(1,'UG_006'))
    fresh.drop('EN_005'); fresh.drop('EN_005'); fresh.drop('EN_001')
    local full=fresh.api.choice_state(1)
    check('slots_full_preserves_existing',#b.slots==4 and not Build.preview(b,'SP_013') and full.level==3
        and ids(full)=='SP_007,SP_003,UG_001' and fresh.choose(1,'SP_007') and b.SP_007==3,
        'offered='..ids(full)..' slots=4')
    while Build.apply(b,'SP_007') do end
    while Build.apply(b,'SP_003') do end
    -- Team level 4 offers general cards. Team level 5 refreshes its independent spell offers.
    for _=1,4 do fresh.drop('EN_005') end
    assert(fresh.choose(1,'UG_003'))
    for _=1,4 do fresh.drop('EN_005') end
    local capped=fresh.api.choice_state(1)
    check('slots_max_level_filtered',capped.level==5 and b.SP_007==Build.max_spell_level and b.SP_003==Build.max_spell_level
        and ids(capped)=='UG_001,UG_002,UG_003','offered='..ids(capped)..' cap='..Build.max_spell_level)
    local normal=isolated({});normal.award()
    check('imprint_normal_unlocks',ids(normal.api.choice_state(1))=='AU_007,AU_008','offered='..ids(normal.api.choice_state(1)))
    local multi=isolated({debug_imprints=true},2)
    assert(Build.apply(multi.heroes[2].build,'AU_007'))
    while Build.apply(multi.heroes[2].build,'AU_008') do end
    multi.award()
    local a,c=multi.api.choice_state(1),multi.api.choice_state(2)
    check('imprint_three_and_one_per_owner',ids(a)=='AU_007,AU_008,AU_009' and ids(c)=='AU_009'
        and a.reward_id~=c.reward_id and a.batch_id==c.batch_id,'p1='..ids(a)..' p2='..ids(c))
    assert(not multi.api.submit(2,a.round,a.batch_id,a.reward_id,'AU_007','ui'))
    assert(not multi.choose(2,'AU_007') and multi.choose(1,'AU_008') and multi.api.paused())
    assert(multi.choose(2,'AU_009') and not multi.api.paused())
    local once,why=multi.api.submit(1,a.round,a.batch_id,a.reward_id,'AU_008','ui')
    check('imprint_owner_and_replay',once and why=='already_submitted' and #multi.awards==2
        and multi.heroes[1].build.AU_008==1 and multi.heroes[2].build.AU_009==1,'awards=2 duplicate=already_submitted')
    local fallback=isolated({debug_imprints=true});cap(fallback.heroes[1].build);fallback.award()
    local general=fallback.api.choice_state(1)
    check('imprint_general_fallback',general.kind=='event' and general.offer_kind=='generic'
        and ids(general)=='UG_001,UG_002,UG_003' and fallback.choose(1,'UG_003') and not fallback.api.paused(),
        'offered='..ids(general))
    local none=isolated({debug_imprints=true,general_options={}},2)
    cap(none.heroes[1].build);none.award()
    assert(#none.api.queue(1)==0 and ids(none.api.choice_state(2))=='AU_007,AU_008,AU_009' and none.choose(2,'AU_007'))
    local reasons=0
    for _,line in ipairs(none.logs) do
        if line.name=='CHOICE_UNAVAILABLE' and line.detail:find('player=1') and line.detail:find('reason=no_options') then reasons=reasons+1 end
    end
    none.award()
    check('imprint_both_pools_empty',reasons==1 and #none.awards==1 and none.awards[1][1]==2
        and not none.api.paused() and none.api.state().total==0 and #none.api.queue(1)==0 and #none.api.queue(2)==0,
        'empty_seat=1 reason=no_options other_awards=1 empty_awards=0 xp=0')
    check('isolated_build_unchanged',source.build==live_build and #Build.stats(live_build).slots==#live_stats.slots
        and Build.stats(live_build).permanent_rank==live_stats.permanent_rank)
end
return Check
