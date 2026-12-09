-- Called in an ordinary expedition after P1 has picked RL_009 from an actual reward panel.
local Suite={}
local Build=require 'mifa_spell_build'

local function seed_for(face)
    for i=1,4096 do
        local seed=20261207+i*7919
        y3.game.set_random_seed(seed)
        if GameAPI.get_random_int(1,100)==face then return seed end
    end
    error('no native seed for dodge roll '..face)
end

function Suite.run(ctx,wait,await,check,count)
    local c,g=ctx.combat,ctx.growth
    local hp,positions={},{}
    local seed=y3.math.get_random_seed()
    local hit,dodge=seed_for(100),seed_for(1)
    y3.game.set_random_seed(seed)
    local foe
    for _,p in ipairs({{500,-380},{-440,190},{100,-600},{550,480},{-650,290}}) do
        foe=ctx.enemies.spawn(p[1],p[2],{kind='EN_005',hp=300,stationary=true,fixture=true})
        if foe then break end
    end
    assert(foe,'cannot spawn native attacker')
    foe.unit:set_point(ctx.point(1000,-350),false)
    for seat=1,count do
        local hero=c.hero(seat)
        hp[seat],positions[seat]=hero.unit:get_hp(),hero.unit:get_point()
        hero.unit:stop()
        hero.unit:set_point(ctx.point(1000+25*seat,-350),false)
        assert(c.apply_upgrade(hero,'UG_004',1))
        check('dodge_owner_'..seat,g.has_relic(seat,'RL_009')==(seat==1))
    end
    local function probe(stage,seat,armor,face,kind,missing)
        local hero=c.hero(seat)
        local unit=hero.unit
        local maximum=unit:get_attr('最大生命')
        local raw=40
        local trial=face==1 and dodge or hit
        local held=g.has_relic(seat,'RL_009')
        local chance=Build.effective_bonus(hero.build,'UG_004')
        check('armor_'..stage,c.hero_armor(hero)==armor and chance>0 and chance<100)
        unit:set_hp(maximum-missing)
        c.health_changed(hero)
        local before=unit:get_hp()
        local others={}
        for id=1,count do others[id]=c.hero(id).unit:get_hp() end
        local key,ok,why
        if kind=='ranged' then
            key=('r%d.v%d.%d'):format(hero.round,foe.id,foe.issued_ranged+1)
            assert(c.open_ranged(foe,key))
        end
        y3.game.set_random_seed(trial)
        if kind=='ranged' then ok,why=c.ranged(foe,hero,raw,key)
        else ok,why,key=c.melee(foe,hero,raw,160) end
        y3.game.set_random_seed(seed)
        local after=unit:get_hp()
        local avoided=raw*.99^armor
        local expected=face==100 and before-avoided or math.min(maximum,before+(held and avoided*.2 or 0))
        ctx.record('DODGE_HEAL_PROBE',('stage=%s seat=%d source=%d key=%s kind=%s face=%d seed=%d owned=%d armor=%g raw=%g before=%.9f after=%.9f max=%.9f result=%s')
            :format(stage,seat,foe.id,key,kind,face,trial,held and 1 or 0,armor,raw,before,after,maximum,tostring(why)))
        check('dodge_native_hp_'..stage,ok and why==(face==100 and 'applied' or 'dodged') and math.abs(expected-after)<.02)
        local replay,reason=c.resolve(key,kind,foe,hero,raw,160)
        ctx.record('DODGE_HEAL_REPLAY',('stage=%s seat=%d key=%s accepted=%d reason=%s hp=%.9f')
            :format(stage,seat,key,replay and 1 or 0,tostring(reason),unit:get_hp()))
        check('dodge_repeat_'..stage,not replay and reason==(kind=='ranged' and 'closed_projectile' or 'duplicate') and unit:get_hp()==after)
        for id=1,count do
            if id~=seat then check('dodge_private_'..stage..'_'..id,c.hero(id).unit:get_hp()==others[id]) end
        end
    end
    probe('noarmor_hit',1,0,100,'melee',15)
    probe('noarmor_dodge',1,0,1,'melee',25)
    for seat=2,count do probe('peer_'..seat,seat,c.hero_armor(c.hero(seat)),1,'melee',25) end
    probe('noarmor_lethal_dodge',1,0,1,'melee',c.hero(1).unit:get_attr('最大生命')-2)
    check('dodge_equip_armor',c.apply_upgrade(c.hero(1),'UG_003',1))
    probe('armor_hit',1,16,100,'melee',15)
    probe('armor_dodge',1,16,1,'melee',25)
    probe('ranged_dodge',1,16,1,'ranged',25)
    probe('cap_dodge',1,16,1,'melee',2)
    probe('full_dodge',1,16,1,'melee',0)
    for seat=1,count do
        local hero=c.hero(seat)
        hero.unit:set_hp(hp[seat])
        hero.unit:set_point(positions[seat],false)
        c.health_changed(hero)
    end
    c.remove(foe,'dodge_recovery_checks_done')
end
return Suite
