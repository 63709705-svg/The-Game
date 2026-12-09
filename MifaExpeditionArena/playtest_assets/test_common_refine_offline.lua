local fixture,unit=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local room,point=assert(loadfile('playtest_assets/test_companion_armor_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Rescue=require 'mifa_rescue'
local ITEM='RL_015'

local function run(with_rescue)
    local f,c,heroes,g,open,_,pick=room(2,true)
    local owner,peer=heroes[1],heroes[2]
    local rng=GameAPI.get_random_int
    local rarity,face=0,100
    GameAPI.get_random_int=function(low,high)
        if low==0 and high==999 then return rarity end
        if low==0 and high==5 then return 0 end
        if low==1 and high==100 then return face end
        return rng(low,high)
    end
    for _,hero in ipairs(heroes) do
        assert(c.apply_upgrade(hero,'UG_009',1))
        hero.build.reroll_allowance=1
    end
    local targets={f:enemy(90,0,3000),f:enemy(690,0,3000)}
    local function measure(seat,stacks,normal,critical)
        local h=heroes[seat]
        local enemy=targets[seat]
        local function shot(roll)
            face=roll
            local before=enemy.unit:get_hp()
            assert(c.cast_spell(h,'SP_003',enemy))
            f:step(2)
            return before-enemy.unit:get_hp()
        end
        assert((h.build.common_refine_stacks or 0)==stacks)
        local stats=c.spell_stats(h,'SP_003')
        assert(stats.common_refine_stacks==(g.has_relic(seat,ITEM) and stacks or nil))
        local ordinary,crit=shot(100),shot(1)
        assert(math.abs(ordinary-normal)<.00001 and math.abs(crit-critical)<.00001,
            ('P%d %d stacks: %.4f/%.4f vs %.4f/%.4f'):format(seat,stacks,ordinary,crit,normal,critical))
        print(('MEASURE P%d stacks=%d actual normal=%.2f critical=%.2f'):format(seat,stacks,ordinary,crit))
    end
    local serial=0
    local function next_hand()
        assert(not g.paused())
        local old=g.state()
        repeat
            serial=serial+1
            local orb=assert(g.on_enemy_death({id=100+serial,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},0,0))
            f.t=f.t+1
            assert(g.try_pickup(orb.id,1))
            for _=1,8 do f.t=f.t+1;g.step(true) end
            g.activate_pending()
        until g.paused()
        assert(g.state().level==old.level+1)
        return g.choice_state(1)
    end
    local function choose_neutral(s)
        for _,card in ipairs(s.choices) do
            if card.id~='SP_003' and card.id~='AU_007' and card.id~='UG_006' and card.id~='UG_010'
                and card.id~='UG_012' and card.spell_id~='SP_003' then return card end
        end
        for _,card in ipairs(s.choices) do
            if card.id=='UG_007' or card.id=='UG_008' then return card end
        end
        error('No neutral pick in '..s.reward_id..': '..s.choices[1].id)
    end
    local function submit(seat,s,card)
        assert(g.submit(seat,s.round,s.batch_id,s.reward_id,card.id,'ui',s.revision))
        local ok,why=g.submit(seat,s.round,s.batch_id,s.reward_id,card.id,'ui',s.revision)
        assert(ok and why=='already_submitted')
    end
    local function drain()
        while g.paused() do
            g.activate_pending()
            for seat=1,2 do
                local s=g.choice_state(seat)
                if s.reward_id and not s.submitted then submit(seat,s,choose_neutral(s)) end
            end
        end
    end
    local function next_general()
        while g.state().level<36 do
            local s=next_hand()
            if s.kind=='level' and s.choices[1].roll~=nil then return s end
            drain()
        end
        error('No ordinary general hand')
    end
    local pre=next_general()
    assert(choose_neutral(pre).tier==1)
    drain()
    open('refinement',{ITEM,'RL_014'});pick(1,ITEM);pick(2,'RL_014')
    measure(1,0,10,15);measure(2,0,10,15)

    local old=next_general()
    local stale=choose_neutral(old)
    assert(stale.tier==1 and #f:records('RELIC_COMMON_REFINE')==0)
    rarity=850
    assert(g.reroll(1,old.round,old.batch_id,old.reward_id,old.revision))
    local ok,why=g.submit(1,old.round,old.batch_id,old.reward_id,stale.id,'ui',old.revision)
    assert(not ok and why=='stale_offer')
    local fresh=g.choice_state(1)
    assert(choose_neutral(fresh).tier==2)
    drain()
    rarity=0
    measure(1,0,10,15)

    local first=next_general()
    local peer_hand=g.choice_state(2)
    submit(2,peer_hand,choose_neutral(peer_hand))
    assert(not owner.build.common_refine_stacks and not peer.build.common_refine_stacks)
    submit(1,first,choose_neutral(first))
    measure(1,1,10,15.1);measure(2,0,10,15)
    if with_rescue then
        open('aid',{'RL_011','RL_001'});pick(1,'RL_011');pick(2,'RL_001')
        local rescue=Rescue.new(f.world,c)
        function peer.unit:set_point(p) self.p=p end
        function peer.unit:reborn(p) self.p=p;self.hp=self:get_attr('最大生命') end
        function peer.unit:add_state(name) self.flags[name]=true end
        function peer.unit:remove_state(name) self.flags[name]=nil end
        peer.unit.p=point(80,0)
        f.world.on_hero_death=function(h)
            h.ghost=true;h.ghost_unit=unit(80,0)
        end
        f.world.on_hero_revive=function(h)
            rescue.on_revive(h.id);h.ghost_unit:remove();h.ghost_unit=nil
        end
        face=100
        assert(c.melee(f:enemy(90,0),peer,9999,160) and peer.ghost)
        for _=1,60 do f.t=f.t+1;rescue.step() end
        assert(owner.build.rescue_power_stacks==1 and #f:records('RELIC_RESCUE_POWER')==1)
        measure(1,1,11,19.91)
        print('PASS one completed rescue and one confirmed common choice add independently')
        GameAPI.get_random_int=rng
        return
    end
    local second=next_general()
    local chosen=choose_neutral(second)
    submit(1,second,chosen)
    submit(2,g.choice_state(2),choose_neutral(g.choice_state(2)))
    measure(1,2,10,15.2)
    local expired=next_general()
    assert(expired.choices[1].tier==1)
    for _=1,expired.remaining_ticks do g.control_step() end
    assert(not g.paused())
    local records=f:records('RELIC_COMMON_REFINE')
    assert(#records==2 and records[1].reward==first.reward_id and records[2].reward==second.reward_id)
    for n,r in ipairs(records) do
        assert(r.player=='1' and tonumber(r.before)==n-1 and tonumber(r.after)==n and tonumber(r.crit_bonus)==n)
    end
    assert(owner.build.common_refine_stacks==2 and not peer.build.common_refine_stacks)
    g.finish_round();f.r=f.r+1;g.reset()
    assert(not g.has_relic(1,ITEM) and not owner.build.common_refine_stacks)
    assert(Build.effective_bonus(owner.build,'UG_010')==Build.bonus(owner.build,'UG_010'))
    ok,why=g.submit(1,second.round,second.batch_id,second.reward_id,chosen.id,'ui',second.revision)
    assert(not ok and why=='wrong_round' and #f:records('RELIC_COMMON_REFINE')==2)
    print('PASS held only, tier-1 manual confirmation only, redisplay/reroll/stale/refined/peer/timeout/duplicate submissions, restart and old-round rejection')
    GameAPI.get_random_int=rng
end
run(false)
run(true)

-- Force the same tier and card identity through two different reward sources.
-- Only the ordinary level may add the extra point on top of the sharpness card.
local solo=fixture(true)
solo.c.set_autocast(false)
local h=solo:hero(1)
assert(solo.c.apply_upgrade(h,'UG_009',1))
local g=require('mifa_progression').new(solo.world,solo.c,{general_options={'UG_010'},
    unlocked_imprint=function() return false end,relic_roll=function(low) return low end})
local function confirm(kind,id)
    g.activate_pending()
    local s=g.choice_state(1)
    assert(s.kind==kind)
    if id=='UG_010' then assert(s.choices[1].id==id and s.choices[1].tier==1) end
    assert(g.submit(1,s.round,s.batch_id,s.reward_id,id,'ui',s.revision))
    assert(select(2,g.submit(1,s.round,s.batch_id,s.reward_id,id,'ui',s.revision))=='already_submitted')
end
assert(g.on_chest_open{round=solo.r,tick=solo.t,id='sharpness',source='natural'})
confirm('relic',ITEM)
g.on_event_success{event='EV_002',round=solo.r,tick=solo.t}
confirm('event','UG_010')
assert(not h.build.common_refine_stacks and Build.effective_bonus(h.build,'UG_010')==10)
local enemy=solo:enemy(90,0,600)
local function shot(roll)
    local old=GameAPI.get_random_int
    GameAPI.get_random_int=function(low,high) assert(low==1 and high==100);return roll end
    local hp=enemy.unit:get_hp()
    assert(solo.c.cast_spell(h,'SP_003',enemy))
    solo:step(2)
    GameAPI.get_random_int=old
    return hp-enemy.unit:get_hp()
end
assert(math.abs(shot(1)-16)<.00001)
local serial=0
while not g.paused() do
    serial=serial+1
    local orb=assert(g.on_enemy_death({id=200+serial,kind='EN_005',team='enemy',round=solo.r,life=1,death_recorded=true},0,0))
    solo.t=solo.t+1
    assert(g.try_pickup(orb.id,1))
    for _=1,8 do solo.t=solo.t+1;g.step(true) end
    g.activate_pending()
end
confirm('level','UG_010')
assert((h.build.common_refine_stacks or 0)==1 and Build.bonus(h.build,'UG_010')==20 and Build.effective_bonus(h.build,'UG_010')==21)
assert(math.abs(shot(100)-10)<.00001 and math.abs(shot(1)-17.1)<.00001)
print('PASS identical tier-1 UG_010: event fallback gives +10 card/+0 relic, ordinary level adds +10 card/+1 relic; measured critical 16 then 17.1, normal 10')
