local Check={}
local Seed=require 'mifa_relic_offer_seed'

function Check.start(ctx)
    local suite,count=arg.lua_mifa_chest_check,ctx.expected_players
    local trio=count==3
    local c,g,v=ctx.combat,ctx.growth,ctx.choice_view
    ctx.record('COMPANION_CATALOG','cards='..table.concat(require('mifa_relics').order,','))
    local alive_count=count
    local last_positions={}
    local function coords(seat)
        local h=c.hero(seat)
        if h and h.unit:is_exist() then
            local p=h.unit:get_point()
            last_positions[seat]={p:get_x(),p:get_y()}
            return p:get_x(),p:get_y(),'native'
        end
        assert(last_positions[seat] and h.departed)
        return last_positions[seat][1],last_positions[seat][2],'last'
    end
    local function place(seat,x,y)
        local u=c.hero(seat).unit
        u:stop();u:set_point(ctx.point(x,y),false)
    end
    return require('mifa_native_scenario').start(ctx,suite:upper(),220,function(wait,await,check,owners)
        local function capture(stage)
            if arg.lua_mifa_capture~='yes' then return end
            wait(12)
            y3.player.with_local(function(p)
                if p:get_id()<=alive_count then
                    GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(suite,ctx.run,p:get_id(),stage),1280,720)
                end
            end)
            wait(6)
        end
        owners('ready',function()local m=ctx.round_view.inspect().meta;return m and m.status=='ready' end)
        owners('role',function(seat)return ctx.role_selection.chosen(seat) or ctx.round_view.test_native_click('CH_001') end)
        await(ctx.role_selection.ready,100,'camp roles')
        wait(6)
        owners('depart',function(seat)return seat~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,90,'expedition')
        ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false);c.set_autocast(false)
        for _,e in ipairs(c.enemies()) do c.remove(e,'companion_field') end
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
            ctx.record('COMPANION_BOX_SEED',('chest=%s seed=%d'):format(box.id,seed))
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
                ctx.record('COMPANION_BOX_PANEL',('seat=%d chest=%s reward=%s cards=%s target=%s'):format(seat,box.id,s.reward_id,table.concat(ids,','),target))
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
        chest(1,'RL_021','RL_014')
        chest(2,'RL_019','RL_018')
        local function state(stage,tag)
            local x,y=coords(1)
            local total,parts=c.companion_armor(c.hero(1))
            local armor,lamp,companion=c.hero_armor(c.hero(1))
            assert(armor==total and companion==total and lamp==0)
            for seat=2,count do
                local a,b,location=coords(seat)
                ctx.record('COMPANION_DISTANCE',('stage=%s tag=%s seat=%d live=%d pos=%s x1=%.5f y1=%.5f x=%.5f y=%.5f part=%d total=%d speed=%.5f'):
                    format(stage,tag,seat,c.alive(c.hero(seat)) and 1 or 0,location,x,y,a,b,parts[seat] or 0,total,c.hero(1).unit:get_attr('移动速度')))
            end
            return total
        end
        local function spawn(x,y)
            for _,p in ipairs({{x,y},{500,-380},{-440,190},{100,-600},{550,480},{-650,290}}) do
                local a=ctx.enemies.spawn(p[1],p[2],{kind='EN_001',hp=1200,stationary=true,fixture=true})
                if a then a.unit:set_point(ctx.point(x,y),false);return a end
            end
            error('native enemy')
        end
        local function hit(stage,seat)
            local h=c.hero(seat)
            local x,y=coords(seat)
            local e=spawn(x+80,y)
            local hero,enemy=h.unit,e.unit
            hero:set_hp(hero:get_attr('最大生命'))
            local h0,e0=hero:get_hp(),enemy:get_hp()
            local ok,reason,melee=c.melee(e,h,40,112)
            assert(ok and reason=='applied')
            local shot=assert(c.cast_spell(h,'SP_003',e))
            await(function()return e.hits==1 end,17,'real projectile')
            ctx.record('COMPANION_HIT',('stage=%s seat=%d enemy=%d melee=%s shot=%s h0=%.5f h1=%.5f e0=%.5f e1=%.5f'):
                format(stage,seat,e.id,melee,shot.key,h0,hero:get_hp(),e0,enemy:get_hp()))
            c.remove(e,'companion_target')
        end
        local function key(stage,k,down,only)
            y3.player.with_local(function(p)
                local seat=p:get_id()
                if seat<=alive_count and (not only or seat==only) then
                    ctx.record('COMPANION_KEY',('stage=%s seat=%d key=%s down=%d'):format(stage,seat,k,down and 1 or 0))
                    ctx.set_local_key(k,down,'injected')
                end
            end)
        end
        local function walk(stage,armor)
            -- The players travel along parallel lines. Close companions remain inside 100 cm.
            local launches={}
            for seat=1,alive_count do launches[seat]={coords(seat)} end
            key(stage,'W',true)
            await(function()
                for seat=1,alive_count do
                    local x,y=coords(seat)
                    local start=launches[seat]
                    if x-start[1]<32 or math.abs(y-start[2])>.12 then return false end
                end
                return true
            end,50,'each live owner actually walking before '..stage)
            wait(4)
            local starts,from={},ctx.tick()
            for seat=1,alive_count do
                starts[seat]={coords(seat)}
                ctx.record('COMPANION_WALK_READY',('stage=%s seat=%d start_x=%.5f x=%.5f dx=%.5f'):
                    format(stage,seat,launches[seat][1],starts[seat][1],starts[seat][1]-launches[seat][1]))
            end
            assert(state(stage,'walk_start')==armor)
            for _=1,20 do
                wait(1)
                assert(state(stage,'walk_tick')==armor,'armor changed inside walking sample')
            end
            assert(ctx.tick()==from+20 and state(stage,'walk_end')==armor)
            for seat=1,alive_count do
                local x,y=coords(seat)
                local a=starts[seat]
                local h=c.hero(seat)
                ctx.record('COMPANION_WALK',('stage=%s seat=%d from=%d ticks=20 x0=%.5f y0=%.5f x1=%.5f y1=%.5f speed=%.5f road=%.3f'):
                    format(stage,seat,from,a[1],a[2],x,y,h.unit:get_attr('移动速度'),ctx.road.state(h).bonus))
            end
            key(stage,'W',false)
            wait(6)
        end
        local function lanes(d2,d3)
            place(1,1000,-350)
            place(2,1000,-350-d2)
            if alive_count==3 then place(3,1000,-350+d3) end
            wait(24)
        end
        local function sample(stage,armor,image,travel)
            assert(state(stage,'steady')==armor,stage)
            for seat=1,alive_count do hit(stage,seat) end
            if image then capture(stage) end
            if travel then walk(stage,armor) end
        end
        local function route(stage,k,goal,near,mover)
            key(stage,k,true,mover)
            local arrived=false
            for frame=1,80 do
                wait(1)
                state(stage,'move')
                local x,y=coords(1)
                local a,b=coords(mover)
                local distance=((a-x)^2+(b-y)^2)^.5
                if (near and distance<=goal) or (not near and distance>=goal) then arrived=true;break end
            end
            key(stage,k,false,mover)
            assert(arrived,'synchronized walking '..stage)
            wait(6)
        end
        if not trio then
            for _,d in ipairs({500,481,480,300,120,101,100}) do
                lanes(d,0)
                sample('d'..d,math.max(0,math.min(20,(500-d)//20)),false,false)
            end
            place(1,1000,-350);place(2,1560,-350)
            wait(24)
            route('approach','S',90,true,2)
            route('separate','W',535,false,2)
            lanes(560,0);sample('far',0,true,true)
            lanes(80,0);sample('near',20,true,true)
        else
            place(1,1000,-350);place(2,1000,-430);place(3,1560,-350)
            wait(24)
            route('approach','S',90,true,3)
            route('separate','W',535,false,3)
            route('return_close','S',90,true,3)
            lanes(80,295);sample('mixed',30,false,false)
            lanes(80,80);sample('stack',40,true,true)
            lanes(290,80);sample('before_exit',30,false,false)
            owners('ready_for_exit',function()return true end)
            ctx.record('COMPANION_EXIT_ARMED','seat=3 expected_before=30 expected_after=10')
            y3.player.with_local(function(p)
                if p:get_id()==3 then
                    ctx.record('COMPANION_NATIVE_EXIT','seat=3 api=player.exit_game counter_ns='..tostring(python.debug_ns_timestamp()))
                    p:exit_game()
                end
            end)
            await(function()return c.hero(3).departed end,1600,'native departure of player 3')
            alive_count=2
            wait(6)
            sample('departed',10,true,true)
        end
        check('completed',not g.paused())
    end)
end
return Check
