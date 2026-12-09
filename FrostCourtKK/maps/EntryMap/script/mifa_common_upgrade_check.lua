-- Real solo expedition. Battle XP is accelerated with native enemy deaths and ground pickups.
local Check={}
local catalog={
    UG_001={'壮息','点',100,200,300,400}, UG_002={'复息','点/秒',1,2,3,4},
    UG_003={'筑壁','点',16,26,36,50}, UG_004={'轻避','%',4,6,9,12},
    UG_005={'疾步','%',8,12,18}, UG_009={'准术','%',4,6,9,12},
    UG_010={'锐术','%',10,20,35,50}, UG_011={'广引','%',8,12,18,24},
    UG_012={'精进','%',7,12,17,21}, UG_013={'好运','点',2,4,6,8},
}
local tiers={'素品','精制','秘藏','圣遗'}
local priorities={{'UG_009','UG_010','UG_013','UG_001'},{'UG_002','UG_004','UG_011'},{'UG_003','UG_005','UG_012'}}
local function simple(text) return (tostring(text):gsub('%s+','_')) end
local function rarity(luck,roll)
    if roll<710-12*luck then return 1 end
    if roll<960-7*luck then return 2 end
    if roll<1000-3*luck then return 3 end
    return 4
end
local function lucky_seed(luck)
    for i=1,1024 do
        local seed=20261203+i*7919
        y3.game.set_random_seed(seed)
        local roll=GameAPI.get_random_int(0,999)
        if rarity(luck.before,roll)==1 and rarity(luck.after,roll)==2 then return seed end
    end
    error('Y3 luck control stream unavailable')
end

function Check.start(ctx)
    local g,c,v=ctx.growth,ctx.combat,ctx.choice_view
    local receipts,done={},{}
    require('mifa_native_scenario').start(ctx,'COMMON',290,function(wait,await,check)
        local hero,combat_probe,range_orb,pending_luck,crit_ready
        local count=0
        local function place(x,y)
            hero.unit:stop()
            hero.unit:set_point(ctx.point(x,y),false)
        end
        local function spawn(x,y,kind,hp)
            for _,p in ipairs({{x,y},{500,-380},{-440,190},{100,-600},{550,480},{-650,290}}) do
                local actor=ctx.enemies.spawn(p[1],p[2],{kind=kind or 'EN_001',fixture=true,stationary=true,hp=hp or 800})
                if actor then actor.unit:set_point(ctx.point(x,y),false);return actor end
            end
            error('could not place native target')
        end
        local function drop(x,y)
            local actor=spawn(x,y,'EN_005',10)
            actor.unit:kill_by(hero.unit)
            return actor
        end
        local function find_orb(actor)
            for _,orb in ipairs(g.orbs()) do if orb.source==actor.id then return orb end end
        end
        local function reposition()
            hero=c.hero(1)
            place(0,0)
        end
        local function ui_action(action,completed)
            wait(6)
            for i=1,100 do
                if completed() then return end
                if (i-1)%12==0 then ctx.round_view.test_native_click(action) end
                wait(1)
            end
            assert(completed(),'native menu '..action)
        end
        local function setup()
            await(function() return ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end,140,'initial camp')
            if not ctx.role_selection.chosen(1) then
                ui_action('CH_001',function() return ctx.role_selection.chosen(1) end)
            end
            ui_action('start',function() return ctx.training.phase()=='battle' end)
            ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false);c.set_autocast(false)
            for _,actor in ipairs(c.enemies()) do c.remove(actor,'common_setup') end
            reposition()
            crit_ready,range_orb,pending_luck=false,nil,nil
            combat_probe=require('mifa_common_combat_probe').new(ctx,wait,await,spawn)
            if combat_probe.prime then combat_probe.prime() end
            reposition()
        end
        local function prepare_range()
            local actor=drop(1000,0)
            await(function() range_orb=find_orb(actor);return range_orb end,18,'no ranged pickup probe orb')
            place(range_orb.x+250,range_orb.y)
            wait(12)
            local ground=find_orb(actor)
            assert(ground and not ground.collector,'unupgraded hero already collects at 250 cm')
            range_orb.actor=actor
            reposition()
        end
        local function xp100()
            local state=g.state()
            return state.total*100+state.xp_remainder
        end
        local function measure_range(card)
            assert(range_orb,'no before-pickup baseline')
            local radius=240*(1+card.after/100)
            local function edge(distance)
                place(range_orb.x+distance,range_orb.y)
                wait(12)
                return find_orb(range_orb.actor)
            end
            assert(edge(radius+1),'outside upgraded pickup radius was collected')
            local total=xp100()
            assert(not edge(radius),'upgraded pickup edge missed')
            assert(xp100()>total,'range pickup not credited')
            ctx.record('COMMON_EFFECT',('option=UG_011 before_cm=240 after_cm=%.3f baseline_safe_cm=250 outside_cm=%.3f collected_cm=%.3f'):format(radius,radius+1,radius))
        end
        local function xp_probe(card)
            local previous=xp100()
            for _=1,3 do drop(0,0) end
            local expected=18*(100+card.after)
            await(function() return xp100()-previous>=expected end,35,'upgraded pickup yield')
            local actual=xp100()-previous
            assert(actual==expected,'wrong shared XP credit')
            ctx.record('COMMON_EFFECT',('option=UG_012 base=18 before_pct=%.0f after_pct=%.0f expected=%.2f observed=%.2f visible_xp=%d remainder=%d')
                :format(card.before,card.after,expected/100,actual/100,g.state().total,g.state().xp_remainder))
        end
        local function luck_result(choices)
            if not pending_luck then return end
            for _,card in ipairs(choices) do
                if card.roll and card.roll>=0 and card.luck==pending_luck.after then
                    local old,new=rarity(pending_luck.before,card.roll),rarity(pending_luck.after,card.roll)
                    if old~=new then
                        assert(new==card.tier and card.delta,'new tier differs from real offer')
                        local b
                        for _,button in ipairs(v.inspect().buttons) do if button.id==card.id then b=button end end
                        assert(b and b.visible and b.caption:find(tiers[new],1,true),'lucky tier missing from actual panel')
                        ctx.record('COMMON_EFFECT',('option=UG_013 observed_option=%s luck=%d roll=%d before_tier=%d after_tier=%d caption=%s actual_delta=%g')
                            :format(card.id,pending_luck.after,card.roll,old,new,simple(b.caption),card.delta))
                        pending_luck=nil
                        return
                    end
                end
            end
        end
        local function choose(pass)
            local state=g.choice_state(1)
            local order=priorities[pass] or {}
            local idx
            for _,wanted in ipairs(order) do
                for i,card in ipairs(state.choices) do
                    if card.id==wanted and not done[wanted] and (wanted~='UG_010' or crit_ready) then idx=i;break end
                end
                if idx then break end
            end
            if not idx then
                -- Prefer a spell or an opening upgrade between the designated checks.
                local rank=math.huge
                for i,card in ipairs(state.choices) do
                    if not catalog[card.id] and (card.rank or 0)<rank then rank,idx=card.rank or 0,i end
                end
            end
            idx=idx or 1
            local card=assert(state.choices[idx])
            local id=card.id
            local wanted=false
            for _,target in ipairs(order) do if target==id then wanted=true end end
            local test=wanted and not done[id] and (id~='UG_010' or crit_ready)
            await(function()
                local b=v.inspect().buttons[idx]
                return b and b.visible and b.id==id
            end,45,'native card missing '..id)
            -- Newly attached handles resolve before the native touch listener receives events.
            wait(6)
            luck_result(state.choices)
            local baseline
            if test then
                local ref=catalog[id]
                assert(ref[2+card.tier]==card.delta and card.before+card.delta==card.after,'catalog or accumulation mismatch '..id)
                local b=v.inspect().buttons[idx]
                local values=('%g → %g %s'):format(card.before,card.after,ref[2])
                assert(b.values==values,'native preview '..id..' got '..tostring(b.values)..' expected '..values)
                assert(b.caption:find(ref[1],1,true) and b.caption:find(tiers[card.tier],1,true),'native name/tier '..id)
                ctx.record('COMMON_CARD',('option=%s level=%d slot=%d batch=%s tier=%d delta=%g before=%g after=%g title=%s values=%s')
                    :format(id,state.level,idx,state.batch_id,card.tier,card.delta,card.before,card.after,simple(b.caption),simple(b.values)))
                if arg.lua_mifa_capture=='yes' then
                    wait(4)
                    GameAPI.screenshot_func_for_lua('MifaArenaCaptures','common_'..ctx.run..'_'..id,1280,720)
                    wait(15)
                end
                if id<'UG_011' then baseline=combat_probe.before(id,card) end
            end
            for attempt=1,3 do
                if receipts[state.batch_id]==id then break end
                assert(v.test_native_click(idx),'native touch failed '..id)
                for _=1,18 do
                    if receipts[state.batch_id]==id then break end
                    wait(1)
                end
            end
            assert(receipts[state.batch_id]==id,'accepted native card '..id)
            await(function() return g.choice_state(1).batch_id~=state.batch_id end,75,'reward remained active')
            if id=='UG_009' then crit_ready=true end
            if test then
                -- The next arena step releases the native attack and movement pause.
                local frozen_tick=ctx.tick()
                await(function() return ctx.tick()>frozen_tick end,14,'world resume before '..id)
                if id=='UG_011' then measure_range(card)
                elseif id=='UG_012' then xp_probe(card)
                elseif id=='UG_013' then pending_luck={before=card.before,after=card.after}
                else assert(combat_probe.after(id,card,baseline),'missing combat proof '..id) end
                reposition()
                done[id]=true
                count=count+1
                check(id,true,'tier='..card.tier)
            end
        end
        for pass,targets in ipairs(priorities) do
            setup()
            if pass==2 then prepare_range() end
            local function satisfied()
                for _,id in ipairs(targets) do if not done[id] then return false end end
                return not pending_luck
            end
            while not satisfied() do
                local state=g.state()
                assert(state.level<=32,'card rotation exhausted in pass '..pass)
                if not g.paused() then
                    reposition()
                    local bonus=require('mifa_spell_build').bonus(hero.build,'UG_012')
                    local needed=(state.threshold-state.xp)*100-state.xp_remainder
                    local n=math.ceil(needed/(6*(100+bonus)))
                    for _=1,n do drop(0,0) end
                    if pending_luck then
                        local seed=lucky_seed(pending_luck)
                        y3.game.set_random_seed(seed)
                    end
                    await(g.paused,45,'ground XP did not level '..state.level)
                end
                choose(pass)
            end
            if pass<#priorities then
                assert(ctx.training.finish('loss'))
                await(function() return ctx.training.phase()=='result' and ctx.training.state(1).can_return end,180,'settlement')
                ui_action('return',function() return ctx.training.phase()=='prepare' end)
            end
        end
        assert(count==10 and not pending_luck,'all ten real selections and probes required')
    end)
    return function(event,detail)
        if event=='CHOICE_INPUT_SYNC' and detail:find('accepted=1',1,true) and detail:find('origin=ui',1,true) then
            receipts[detail:match('batch=(%S+)')]=detail:match('option=(%S+)')
        end
    end
end
return Check
