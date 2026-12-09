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
        ctx.record('BACK_CATALOG','cards='..table.concat(require('mifa_relics').order,','))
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
        for _,e in ipairs(c.enemies()) do c.remove(e,'backwater_fixture') end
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
            ctx.record('BACK_BOX_SEED',('chest=%s seed=%d'):format(box.id,seed))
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
                ctx.record('BACK_BOX_PANEL',('seat=%d chest=%s reward=%s cards=%s target=%s'):format(seat,box.id,s.reward_id,table.concat(ids,','),target))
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
        chest(1,'RL_023','RL_014')
        if count==2 then chest(2,'RL_019','RL_018') end

        local function lanes()
            for seat=1,count do place(seat,1000,-350-(seat-1)*330) end
            wait(24)
        end
        local function target(h)
            local x,y=coords(h)
            for _,p in ipairs({{x+80,y},{500,-380},{-440,190},{100,-600},{550,480},{-650,290}}) do
                local a=ctx.enemies.spawn(p[1],p[2],{kind='EN_001',hp=1200,stationary=true,fixture=true})
                if a then a.unit:set_point(ctx.point(x+80,y),false);return a end
            end
            error('native backwater target')
        end
        local function hud(label,expected)
            owners('hud_'..label,function(seat)
                local ui=ctx.growth_view.inspect()
                local text=ui.build_text or ''
                if seat==1 and not text:find('背水甲 +'..expected,1,true) then return false end
                if seat==2 and (text=='' or text:find('背水甲',1,true)) then return false end
                ctx.record('BACK_HUD',('stage=%s seat=%d caption=%s'):format(label,seat,text:gsub('　','_'):gsub('%s','_')))
                return true
            end)
        end
        local function melee(stage,seat,enemy,raw)
            local h=c.hero(seat)
            local before,cached=h.unit:get_hp(),h.build.backwater_armor
            local ok,reason,key=c.melee(enemy,h,raw,112)
            assert(ok and reason=='applied','actual melee '..stage)
            local after,current=h.unit:get_hp(),h.build.backwater_armor
            ctx.record('BACK_HIT',('stage=%s seat=%d enemy=%d key=%s raw=%.9f hp0=%.8f hp1=%.8f max=%.6f prior=%d current=%d'):
                format(stage,seat,enemy.id,key,raw,before,after,h.unit:get_attr('最大生命'),cached or -1,current or -1))
        end
        -- The crossing and the follow-up are consecutive combat calls with no
        -- intervening tick or stats query. In the pair both receive a raw 1.
        local function cross(limit,old)
            for seat=1,count do
                local h=c.hero(seat)
                local enemy=target(h)
                local unit=h.unit
                local boundary=unit:get_attr('最大生命')*limit/100
                local retention=.99^(seat==1 and old or 0)
                melee('above'..limit,seat,enemy,(unit:get_hp()-boundary-1)/retention)
                melee('exact'..limit,seat,enemy,(unit:get_hp()-boundary)/retention)
                melee('below'..limit,seat,enemy,1)
                c.remove(enemy,'backwater_incoming')
            end
        end
        local function key(label,down)
            y3.player.with_local(function(p)
                ctx.record('BACK_KEY',('stage=%s seat=%d key=W down=%d'):format(label,p:get_id(),down and 1 or 0))
                ctx.set_local_key('W',down,'injected')
            end)
        end
        local function walk(label)
            lanes()
            local launches={}
            for seat=1,count do launches[seat]={coords(c.hero(seat))} end
            key(label,true)
            await(function()
                for seat=1,count do
                    local x,y=coords(c.hero(seat))
                    if x-launches[seat][1]<32 or math.abs(y-launches[seat][2])>.08 then return false end
                end
                return true
            end,55,'both native units moving')
            wait(4)
            for n=0,20 do
                for seat=1,count do
                    local hero=c.hero(seat)
                    local x,y=coords(hero)
                    ctx.record('BACK_WALK',('stage=%s seat=%d n=%d x=%.6f y=%.6f start_x=%.6f hp=%.6f speed=%.6f road=%.6f armor=%d'):
                        format(label,seat,n,x,y,launches[seat][1],hero.unit:get_hp(),hero.unit:get_attr('移动速度'),ctx.road.state(hero).bonus,c.hero_armor(hero)))
                end
                if n<20 then wait(1) end
            end
            key(label,false);wait(6)
        end
        local function live(label,armor,image)
            hud(label,armor)
            if image then capture(label) end
            if count==1 then return end
            for seat=1,count do
                local h=c.hero(seat)
                local enemy=target(h)
                local before=enemy.unit:get_hp()
                local shot=assert(c.cast_spell(h,'SP_003',enemy))
                await(function()return enemy.hits==1 end,30,'native orb impact')
                ctx.record('BACK_STRIKE',('stage=%s seat=%d key=%s enemy=%d hp0=%.6f hp1=%.6f armor=%d'):
                    format(label,seat,shot.key,enemy.id,before,enemy.unit:get_hp(),c.hero_armor(h)))
                c.remove(enemy,'backwater_outgoing')
            end
            walk(label)
        end
        lanes()
        live('baseline',0)
        for i,boundary in ipairs({60,40,20}) do
            cross(boundary,30*(i-1))
            live(i==3 and 'low' or 'down'..boundary,i*30,i==3)
        end
        -- A regular UG_002 grant starts native, periodic healing. Observe HP and
        -- the cached component after each change without forcing a recalculation.
        for seat=1,count do
            local h=c.hero(seat)
            assert(c.apply_upgrade(h,'UG_002',4) and h.regen==4)
        end
        local previous={}
        for seat=1,count do previous[seat]=c.hero(seat).unit:get_hp() end
        for _=1,1600 do
            wait(1)
            local all=true
            for seat=1,count do
                local h=c.hero(seat)
                local hp=h.unit:get_hp()
                if hp~=previous[seat] then
                    ctx.record('BACK_HEAL',('seat=%d hp0=%.8f hp1=%.8f max=%.6f current=%d'):
                        format(seat,previous[seat],hp,h.unit:get_attr('最大生命'),h.build.backwater_armor or -1))
                    previous[seat]=hp
                end
                if hp<h.unit:get_attr('最大生命') then all=false end
            end
            if all then break end
        end
        for seat=1,count do assert(c.hero(seat).unit:get_hp()==c.hero(seat).unit:get_attr('最大生命'),'full recovery') end
        live('restored',0,true)
        if count==1 then
            -- Exercise Y3's fixed-point representation of a fractional HP cap.
            -- All three controlled writes finish in one battle tick, after the
            -- natural healing/return-to-full sequence and before round disposal.
            local h=c.hero(1)
            ctx.record('BACK_FIXED_BEGIN','seat=1 maximum=203.25')
            h.unit:set_attr('最大生命',203.25)
            for _,hp in ipairs({81.301,81.3,81.299}) do
                h.unit:set_hp(hp)
                c.health_changed(h)
                ctx.record('BACK_FIXED',('requested=%.3f hp=%.12f max=%.12f armor=%d effective=%d'):
                    format(hp,h.unit:get_hp(),h.unit:get_attr('最大生命'),h.build.backwater_armor,c.hero_armor(h)))
            end
        end
        check('complete',not g.paused() and #c.enemies()==0)
    end)
end
return Check
