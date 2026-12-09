local Check={}
local Seed=require 'mifa_relic_offer_seed'

function Check.start(ctx)
    local suite,count=arg.lua_mifa_chest_check,ctx.expected_players
    local c,g,v=ctx.combat,ctx.growth,ctx.choice_view
    local function place(seat,x,y)
        local unit=c.hero(seat).unit
        unit:stop()
        unit:set_point(ctx.point(x,y),false)
    end
    local function coords(hero)
        local p=hero.unit:get_point()
        return p:get_x(),p:get_y()
    end
    return require('mifa_native_scenario').start(ctx,suite:upper(),180,function(wait,await,check,owners)
        ctx.record('CRIT_CATALOG','cards='..table.concat(require('mifa_relics').order,','))
        local function capture(label)
            if arg.lua_mifa_capture~='yes' then return end
            wait(8)
            y3.player.with_local(function(p)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(suite,ctx.run,p:get_id(),label),1280,720)
            end)
            wait(5)
        end
        owners('ready',function()local m=ctx.round_view.inspect().meta;return m and m.status=='ready' end)
        owners('role',function(seat)return ctx.role_selection.chosen(seat) or ctx.round_view.test_native_click('CH_001') end)
        await(ctx.role_selection.ready,100,'camp roles')
        wait(6)
        owners('depart',function(seat)return seat~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,90,'expedition')
        ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false);c.set_autocast(false)
        for _,e in ipairs(c.enemies()) do c.remove(e,'crit_heal_fixture') end
        local function chest(n,wanted,neutral)
            place(1,0,0)
            for seat=2,count do place(seat,-500,seat*180) end
            ctx.seek_next_chest()
            await(function()return ctx.chest.target()~=nil end,40,'natural chest')
            local box=ctx.chest.target()
            assert(box.id=='ob014_'..n and box.source=='natural')
            local saved=y3.math.get_random_seed()
            local seed
            for i=1,2048 do
                local trial=20261206+i*7919
                y3.game.set_random_seed(trial)
                local all=true
                for seat=1,count do
                    if Seed.for_owner(ctx,seat,seat==1 and wanted or neutral)~=trial then all=false;break end
                end
                if all then seed=trial;break end
            end
            y3.game.set_random_seed(assert(seed))
            ctx.record('CRIT_BOX_SEED',('chest=%s seed=%d'):format(box.id,seed))
            place(1,box.x,box.y+75)
            await(function()return ctx.chest.target()~=box end,24,'open chest')
            y3.game.set_random_seed(saved)
            wait(6)
            local rewards={}
            for seat=1,count do rewards[seat]=g.choice_state(seat).reward_id end
            owners('panel_'..n,function(seat)
                local s,u=g.choice_state(seat),v.inspect()
                if not u.visible or u.reward_id~=s.reward_id or u.revision~=s.revision then return false end
                local ids,target={},seat==1 and wanted or neutral
                for i,card in ipairs(s.choices) do
                    if not u.buttons[i].visible or u.buttons[i].id~=card.id then return false end
                    ids[i]=card.id
                end
                ctx.record('CRIT_BOX_PANEL',('seat=%d chest=%s reward=%s cards=%s target=%s'):format(seat,box.id,s.reward_id,table.concat(ids,','),target))
                return true
            end)
            if n==1 then capture('item') end
            local frame=0
            owners('take_'..n,function(seat)
                local s,u=g.choice_state(seat),v.inspect()
                local target=seat==1 and wanted or neutral
                if s.reward_id~=rewards[seat] then return true end
                if s.submitted then return s.selected==target end
                frame=frame+1
                if u.reward_id==s.reward_id and u.revision==s.revision and (frame-1)%10==0 then
                    for i,card in ipairs(s.choices) do if card.id==target then v.test_native_click(i);break end end
                end
                return false
            end)
            assert(not g.paused())
            for seat=1,count do assert(g.has_relic(seat,seat==1 and wanted or neutral)) end
        end
        chest(1,'RL_024','RL_014')
        if count==2 then chest(2,'RL_023','RL_018') end

        local function lanes()
            for seat=1,count do place(seat,1000,-350-(seat-1)*650) end
            wait(6)
        end
        local function target(seat,hp)
            local x,y=coords(c.hero(seat))
            for _,p in ipairs({{x+80,y},{500,-380},{-440,190},{100,-600},{550,480},{-650,290}}) do
                local e=ctx.enemies.spawn(p[1],p[2],{kind='EN_001',hp=1200,stationary=true,fixture=true})
                if e then
                    e.unit:set_point(ctx.point(x+80,y),false)
                    e.unit:set_hp(hp)
                    return e
                end
            end
            error('no target spawn')
        end
        local function health(actor)
            return actor.unit:is_exist() and actor.unit:get_hp() or 0
        end
        local function set_health(seat,hp)
            local h=c.hero(seat)
            h.unit:set_hp(hp)
            c.health_changed(h)
        end
        -- Pick a synchronized Y3 stream and disclose its next rolls. The real
        -- projectile or pulse reads the stream at contact through combat.apply.
        local function seed(label,critical,rolls)
            for n=1,4096 do
                local value=20261206+n*7919
                y3.game.set_random_seed(value)
                local predicted={}
                local ok=true
                for i=1,rolls do
                    predicted[i]=GameAPI.get_random_int(1,100)
                    if (predicted[i]<=12)~=critical then ok=false end
                end
                if ok then
                    y3.game.set_random_seed(value)
                    ctx.record('CRIT_SEED',('stage=%s seed=%d rolls=%s chance=12'):format(label,value,table.concat(predicted,',')))
                    return
                end
            end
            error('no crit stream '..label)
        end
        local function state(label,seat,h,enemy,key,hp0,foe0,armor0)
            ctx.record('CRIT_OBS',('stage=%s seat=%d key=%s enemy=%d foe0=%.9f foe1=%.9f hp0=%.9f hp1=%.9f max=%.6f held=%d armor0=%d armor1=%d'):
                format(label,seat,key,enemy.id,foe0,health(enemy),hp0,health(h),h.unit:get_attr('最大生命'),
                    g.has_relic(seat,'RL_024') and 1 or 0,armor0,h.build.backwater_armor or -1))
        end
        local function replay(label,h,e,key,raw)
            local ok,why=c.resolve(key,'spell',h,e,raw)
            ctx.record('CRIT_REPLAY',('stage=%s seat=%d key=%s ok=%d reason=%s hp=%.9f foe=%.9f'):
                format(label,h.id,key,ok and 1 or 0,why,health(h),health(e)))
            assert(not ok)
        end
        local function orb(label,holders,enemies,critical)
            local native={}
            for seat,hp in ipairs(holders) do
                set_health(seat,hp)
                local h=c.hero(seat)
                local e=target(seat,enemies[seat])
                native[seat]={h=h,e=e,before=health(h),foe=health(e),armor=h.build.backwater_armor or -1}
            end
            for _,n in ipairs(native) do
                n.shot=assert(c.cast_spell(n.h,'SP_003',n.e))
            end
            local saved=y3.math.get_random_seed()
            seed(label,critical,#native)
            await(function()
                for _,n in ipairs(native) do if n.e.hits<1 then return false end end
                return true
            end,20,'orb contact '..label)
            y3.game.set_random_seed(saved)
            for seat,n in ipairs(native) do
                state(label,seat,n.h,n.e,n.shot.key,n.before,n.foe,n.armor)
                replay(label,n.h,n.e,n.shot.key,n.shot.damage)
            end
            if label=='single_owner' then
                local n=native[1]
                local hp=health(n.h)
                local armor=n.h.build.backwater_armor
                local ok,why,key=c.melee(n.e,n.h,1,112)
                assert(ok and why=='applied')
                ctx.record('CRIT_FOLLOW',('seat=1 key=%s enemy=%d before=%.9f after=%.9f prior=%d current=%d'):
                    format(key,n.e.id,hp,health(n.h),armor,n.h.build.backwater_armor))
            end
            for _,n in ipairs(native) do
                if c.alive(n.e) then c.remove(n.e,'crit_heal_target_finished') end
            end
        end
        lanes()
        for seat=1,count do assert(c.apply_upgrade(c.hero(seat),'UG_009',4)) end
        if count==1 then
            orb('ordinary',{50},{1200},false)
            orb('critical',{50},{1200},true)
            capture('hit')
            assert(c.apply_upgrade(c.hero(1),'UG_010',4))
            orb('high_crit',{50},{1200},true)
            orb('overkill',{50},{5},true)
            orb('near_cap',{99.98},{1200},true)
            orb('full',{100},{1200},true)
        else
            assert(c.apply_upgrade(c.hero(2),'UG_010',4))
            orb('single_owner',{19.98,45},{1200,1200},true)
            capture('hit')
            chest(3,'RL_014','RL_024')
            lanes()
            orb('both_owners',{50,60},{1200,1200},true)

            -- One native vortex contacts the same live enemy at three genuine,
            -- separate pulse times; re-submit the same pulse receipt each time.
            local h=c.hero(1)
            assert(c.apply_upgrade(h,'SP_013'))
            local e=target(1,1200)
            local zone=assert(c.cast_spell(h,'SP_013',e))
            for pulse=1,3 do
                local label='pulse'..pulse
                await(function()return ctx.tick()>=zone.next_pulse-1 end,16,'next vortex pulse')
                local hp0,foe0,armor0=health(h),health(e),h.build.backwater_armor
                local saved=y3.math.get_random_seed()
                seed(label,true,1)
                await(function()return e.hits==pulse end,5,'vortex contact')
                y3.game.set_random_seed(saved)
                local key=('r%d.a%d.p%d.t%d'):format(zone.round,zone.id,pulse,e.id)
                state(label,1,h,e,key,hp0,foe0,armor0)
                local ok,why=c.area_hit(zone,pulse,e,zone.damage)
                ctx.record('CRIT_REPLAY',('stage=%s seat=1 key=%s ok=%d reason=%s hp=%.9f foe=%.9f'):
                    format(label,key,ok and 1 or 0,why,health(h),health(e)))
                assert(not ok)
            end
            c.remove(e,'crit_heal_vortex_finished')
        end
        capture('final')
        check('complete',not g.paused() and #c.enemies()==0)
    end)
end
return Check
