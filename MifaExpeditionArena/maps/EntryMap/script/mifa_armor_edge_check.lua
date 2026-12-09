-- The natural chest and W inputs use their regular owner controls. Only the
-- build prerequisites, stationary targets and two final reversals are fixtures.
local Suite={}
local Build=require 'mifa_spell_build'
local Seed=require 'mifa_relic_offer_seed'

function Suite.start(ctx)
    local suite,count=arg.lua_mifa_chest_check,ctx.expected_players
    local solo=count==1
    return require('mifa_native_scenario').start(ctx,suite:upper(),240,function(wait,await,check,owners)
        local c,g,v=ctx.combat,ctx.growth,ctx.choice_view
        ctx.record('ARMOR_CATALOG','cards='..table.concat(require('mifa_relics').order,','))
        local function capture(stage)
            if arg.lua_mifa_capture~='yes' then return end
            wait(12)
            y3.player.with_local(function(p)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(suite,ctx.run,p:get_id(),stage),1280,720)
            end)
            wait(6)
        end
        local function place(seat,x,y)
            local u=c.hero(seat).unit
            u:stop()
            u:set_point(ctx.point(x,y),false)
        end
        local function lane(seat) return 1000+(seat-1)*240,-350 end
        local function reset_lanes()
            for seat=1,count do place(seat,lane(seat)) end
        end
        local function spawn(x,y)
            for _,p in ipairs({{x,y},{500,-380},{-440,190},{100,-600},{550,480},{-650,290}}) do
                local a=ctx.enemies.spawn(p[1],p[2],{kind='EN_001',hp=1200,stationary=true,fixture=true})
                if a then a.unit:set_point(ctx.point(x,y),false);return a end
            end
            error('cannot spawn armor probe enemy')
        end
        owners('ready',function()local m=ctx.round_view.inspect().meta;return m and m.status=='ready' end)
        owners('roles',function(seat)return ctx.role_selection.chosen(seat) or ctx.round_view.test_native_click('CH_002') end)
        await(ctx.role_selection.ready,100,'camp roles')
        wait(6)
        owners('depart',function(seat)return seat~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,90,'enter expedition')
        ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false);c.set_autocast(false)
        for _,enemy in ipairs(c.enemies()) do c.remove(enemy,'armor_fixture_field') end
        for seat=1,count do
            local h=c.hero(seat)
            assert(h.build.starter_spell=='SP_018' and c.apply_upgrade(h,'SP_003') and c.apply_upgrade(h,'AU_044'))
            ctx.record('ARMOR_SETUP',('seat=%d role=CH_002 starter=SP_018 orb=SP_003 guard=AU_044'):format(seat))
        end

        local function chest(n,wanted)
            place(1,0,0)
            if not solo then place(2,-500,450) end
            ctx.seek_next_chest()
            await(function()return ctx.chest.target()~=nil end,45,'natural chest')
            local box=ctx.chest.target()
            assert(box.source=='natural' and box.id=='ob014_'..n)
            local saved=y3.math.get_random_seed()
            local seed
            for i=1,1024 do
                local trial=20261206+i*7919
                y3.game.set_random_seed(trial)
                if Seed.for_owner(ctx,1,wanted)==trial and (solo or Seed.for_owner(ctx,2,'RL_014')==trial) then seed=trial;break end
            end
            assert(seed,'no repeatable owner chest seed')
            y3.game.set_random_seed(seed)
            ctx.record('ARMOR_CHEST_SEED',('chest=%s seed=%d wanted=%s'):format(box.id,seed,wanted))
            place(1,box.x,box.y+75)
            await(function()return ctx.chest.target()~=box end,24,'real chest contact')
            y3.game.set_random_seed(saved)
            wait(6)
            local rewards,targets={},{wanted,'RL_014'}
            for seat=1,count do rewards[seat]=g.choice_state(seat).reward_id end
            owners('panel_'..n,function(seat)
                local s,u=g.choice_state(seat),v.inspect()
                if s.kind~='relic' or s.chest_id~=box.id or not u.visible or u.revision~=s.revision or u.reward_id~=s.reward_id then return false end
                local ids,found={},false
                for i,card in ipairs(s.choices) do
                    if not u.buttons[i].visible or u.buttons[i].id~=card.id then return false end
                    ids[i]=card.id
                    if card.id==targets[seat] then found=true end
                end
                assert(found,'seeded ordinary choice missing')
                ctx.record('ARMOR_PANEL',('seat=%d chest=%s reward=%s choices=%s target=%s'):format(seat,box.id,s.reward_id,table.concat(ids,','),targets[seat]))
                return true
            end)
            if n==1 then capture('item') end
            local clock=0
            owners('pick_'..n,function(seat)
                local s,u=g.choice_state(seat),v.inspect()
                if s.reward_id~=rewards[seat] then return true end
                if s.submitted then return s.selected==targets[seat] end
                clock=clock+1
                if (clock-1)%10==0 and u.revision==s.revision and u.reward_id==s.reward_id then
                    for i,card in ipairs(s.choices) do
                        if card.id==targets[seat] and u.buttons[i].id==card.id then v.test_native_click(i);break end
                    end
                end
                return false
            end)
            await(function()return not g.paused() end,60,'native chest confirmation')
            for seat=1,count do assert(g.has_relic(seat,targets[seat])) end
        end

        local guards={}
        local function lamp(active)
            reset_lanes()
            for seat=1,count do
                if active then
                    local x,y=lane(seat)
                    guards[seat]=spawn(x+125,y-130)
                else
                    c.remove(assert(guards[seat]),'armor_fixture_guard_left')
                    guards[seat]=nil
                end
            end
        end
        local function keys(stage,down)
            owners(stage..(down and '_down' or '_up'),function(seat)
                ctx.record('ARMOR_KEY_EDGE',('stage=%s seat=%d down=%d key=W'):format(stage,seat,down and 1 or 0))
                ctx.set_local_key('W',down,'injected')
                return true
            end)
        end
        local function stage(name,base,guard,image)
            reset_lanes()
            wait(24)
            local targets,shots,before={},{},{}
            for seat=1,count do
                local x,y=lane(seat)
                targets[seat]=spawn(x,y+520)
            end
            wait(3)
            for seat=1,count do
                local h,target=c.hero(seat),targets[seat]
                local p=h.unit:get_point()
                local radius=Build.radius(h.build,'SP_018')
                local nearest=math.huge
                for _,enemy in ipairs(c.enemies()) do
                    local q=enemy.unit:get_point()
                    nearest=math.min(nearest,((q:get_x()-p:get_x())^2+(q:get_y()-p:get_y())^2)^.5)
                end
                local armor=Build.effective_bonus(h.build,'UG_003')
                assert(armor==base and (nearest<=radius)==(guard==20))
                ctx.record('ARMOR_STATE',('stage=%s seat=%d held=%d permanent=%g radius=%.4f nearest=%.4f armor=%g guard=%d target=%d'):
                    format(name,seat,g.has_relic(seat,'RL_019') and 1 or 0,armor,radius,nearest,armor+guard,guard,target.id))
                before[seat]=target.unit:get_hp()
                shots[seat]=assert(c.cast_spell(h,'SP_003',target),'orb cast')
            end
            await(function()
                for _,target in ipairs(targets) do if target.hits~=1 then return false end end
                return true
            end,50,'single hit on each separate native enemy')
            for seat,target in ipairs(targets) do
                local after=target.unit:get_hp()
                ctx.record('ARMOR_STRIKE',('stage=%s seat=%d key=%s target=%d before=%.5f after=%.5f'):
                    format(name,seat,shots[seat].key,target.id,before[seat],after))
                c.remove(target,'armor_fixture_target_done')
            end
            owners('hud_'..name,function(seat)
                local u=ctx.growth_view.inspect()
                local shown=u.damage_text:match('伤害%s*([%d%.]+)')
                if not u.damage_visible or not shown then return false end
                local expected=51*(1+(seat==1 and (base+guard) or 0)/100)
                if math.abs(tonumber(shown)-expected)>.006 then return false end
                ctx.record('ARMOR_HUD',('stage=%s seat=%d damage=%s title=%s'):format(name,seat,shown,u.damage_text:gsub('%s','_')))
                return true
            end)
            if image then capture(name) end
            keys(name,true)
            wait(6)
            local from,starts=ctx.tick(),{}
            for seat=1,count do starts[seat]=c.hero(seat).unit:get_point() end
            wait(20)
            assert(ctx.tick()==from+20)
            for seat=1,count do
                local h=c.hero(seat)
                local p,q=starts[seat],h.unit:get_point()
                local speed=h.unit:get_attr('移动速度')
                local cm=((q:get_x()-p:get_x())^2+(q:get_y()-p:get_y())^2)^.5
                ctx.record('ARMOR_WALK',('stage=%s seat=%d from=%d ticks=20 x1=%.5f y1=%.5f x2=%.5f y2=%.5f speed=%.5f cm=%.5f road=%.4f'):
                    format(name,seat,from,p:get_x(),p:get_y(),q:get_x(),q:get_y(),speed,cm,ctx.road.state(h).bonus))
                assert(ctx.road.state(h).bonus==0 and math.abs(cm-speed)<.22,'native walk '..name..' seat '..seat)
            end
            keys(name,false)
            wait(6)
        end
        chest(1,'RL_019')
        stage('zero',0,0)
        lamp(true)
        stage('lamp',0,20,not solo)
        lamp(false)
        stage('zero_again',0,0,not solo)
        if solo then
            chest(2,'RL_005')
            stage('one',1,0,true)
            local b=c.hero(1).build
            local old_card,old_bonus=b.UG_003,(b.common_bonuses or {}).UG_003
            local ok,change=c.apply_upgrade(c.hero(1),'UG_003',4)
            assert(ok and change.delta==50)
            ctx.record('ARMOR_FIXTURE','action=apply option=UG_003 tier=4 delta=50')
            stage('middle',51,0)
            lamp(true)
            stage('high',51,20,true)
            lamp(false)
            stage('fallen',51,0,true)
            b.UG_003,b.common_bonuses.UG_003=old_card,old_bonus
            ctx.record('ARMOR_FIXTURE','action=rollback option=UG_003 delta=-50')
            stage('one_again',1,0)
            b.relics.RL_005=nil
            ctx.record('ARMOR_FIXTURE','action=rollback option=RL_005 delta=-1')
            stage('zero_final',0,0)
            for _=1,8 do assert(c.apply_upgrade(c.hero(1),'UG_003',4)) end
            ctx.record('ARMOR_FIXTURE','action=apply option=UG_003 tier=4 count=8 delta=400')
            stage('stop400',400,0)
            b.UG_003,b.common_bonuses.UG_003=old_card,old_bonus
            ctx.record('ARMOR_FIXTURE','action=rollback option=UG_003 delta=-400')
            stage('recovered',0,0)
        end
        check('clear',g.has_relic(1,'RL_019') and not g.paused() and #c.enemies()==0)
    end)
end
return Suite
