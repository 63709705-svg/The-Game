-- Normal XP, candidate filtering, slot levels, submit and spell dispatch of the current build.
local fixture = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Progression=require 'mifa_progression'
GameAPI=GameAPI or {}
GameAPI.get_random_int=function(_,high)return high end

local function earn(spell,expanded)
    math.randomseed(20261208)
    local f=fixture(expanded)
    local h=f:hero(1)
    f.c.set_autocast(false)
    local g=Progression.new(f.world,f.c,{pace='tuned',card_roll=math.random})
    if Build.spell_level(h.build,spell)>0 then
        print(('START spell=%s level=%d expanded=%s'):format(spell,Build.spell_level(h.build,spell),tostring(expanded)))
        return f,h,g
    end
    local count=0
    for level=2,85 do
        while g.state().level<level do
            count=count+1
            local orb=assert(g.on_enemy_death({id=1000+count,kind='EN_005',team='enemy',round=1,life=1,death_recorded=true},0,0))
            f.t=f.t+1
            assert(g.try_pickup(orb.id,1))
            for _=1,8 do f.t=f.t+1;g.step() end
        end
        local learned=false
        while g.paused() do
            local state=g.choice_state(1)
            local chosen,best
            for _,c in ipairs(state.choices) do
                local score=c.id==spell and 100 or c.stat=='frequency' and 50 or
                    c.category=='new_spell' and 1 or c.id:sub(1,3)=='SP_' and 2 or 3
                if not chosen or score>best then chosen,best=c,score end
            end
            assert(g.submit(1,state.round,state.batch_id,state.reward_id,chosen.id,'ui'))
            if chosen.id==spell then
                local extra=g.choice_state(1)
                assert(chosen.category=='new_spell' and extra.kind=='spell_upgrade' and extra.spell_id==spell)
                print(('LEARN spell=%s expanded=%s team_level=%d slot=%d rank=%d'):format(
                    spell,tostring(expanded),level,#h.build.slots,Build.spell_level(h.build,spell)))
                learned=true
            end
        end
        if learned then return f,h,g end
    end
    error('missing eligible offer: '..spell)
end

for _,spell in ipairs({'SP_003','SP_007','SP_013','SP_010','SP_014','SP_015','SP_018','SP_022','SP_025'}) do
    earn(spell,not (spell=='SP_003' or spell=='SP_007' or spell=='SP_013'))
end

for _,imprint in ipairs({'base','AU_077','AU_076'}) do
    local f,h,g=earn('SP_009',true)
    if imprint~='base' then
        g.on_seal_success{round=f.r,tick=f.t,event='EV_002'}
        g.activate_pending()
        local state=g.choice_state(1)
        assert(state.kind=='event' and state.offer_kind=='imprint')
        local ids={}
        for _,opt in ipairs(state.choices) do ids[opt.id]=true end
        assert(ids.AU_076 and ids.AU_077 and h.build[imprint]==nil)
        assert(g.submit(1,state.round,state.batch_id,state.reward_id,imprint,'ui'))
        assert(h.build[imprint]==1 and not f.c.preview_upgrade(h,imprint))
    end
    local first=f:enemy(-360,0,5000)
    local bounce=f:enemy(-600,0,5000)
    local left=f:enemy(-515.56,-155.56,5000)
    local right=f:enemy(-515.56,155.56,5000)
    local front=f:enemy(360,0,5000)
    local cast=assert(f.c.cast_spell(h,'SP_009'))
    local damage=cast.damage
    f:step(12)
    assert(cast.impacts==1 and math.abs(5000-first.unit.hp-damage)<.005 and front.unit.hp==5000)
    f:step(38)
    local n=imprint=='base' and 1 or imprint=='AU_077' and 2 or 3
    assert(cast.impacts==n and #cast.nodes==n and cast.ended=='completed' and h.unit:is_alive())
    local b,l,r=5000-bounce.unit.hp,5000-left.unit.hp,5000-right.unit.hp
    assert(math.abs(b-(imprint=='AU_077' and .75*damage or 0))<.005)
    assert(math.abs(l-(imprint=='AU_076' and .5*damage or 0))<.005 and math.abs(r-l)<.005)
    print(('CAST imprint=%s blasts=%d core=%.4f bounce=%.4f left=%.4f right=%.4f front=%.4f'):format(
        imprint,n,5000-first.unit.hp,b,l,r,5000-front.unit.hp))
end
