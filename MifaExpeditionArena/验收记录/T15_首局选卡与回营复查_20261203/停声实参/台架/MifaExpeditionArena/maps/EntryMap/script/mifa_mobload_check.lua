-- Native two/four-seat stress scenario. All decisions use the synchronized battle
-- clock. Each observer's QPC and display readings are used only in its local log.
local Check={}
local WINDOW=600

local function display(ctx)
    local fields={}
    for _,name in ipairs({'get_window_mode','get_game_x_resolution','get_game_y_resolution',
        'get_window_real_x_size','get_window_real_y_size','get_screen_x_resolution','get_screen_y_resolution'}) do
        local ok,value=pcall(function() return GameAPI[name]() end)
        fields[#fields+1]=name..'='..(ok and tostring(value):gsub('%s+','_') or 'unavailable')
    end
    ctx.record('MOBLOAD_DISPLAY',table.concat(fields,' '))
end

function Check.start(ctx)
    local tier,site,measuring=0,0,false
    local kind_by_actor={}
    local measured={deaths=0,spits=0,melees=0,casts=0}
    local function observe(kind,detail)
        if kind=='UNIT_DIED' and detail:find('team=enemy',1,true) then
            local id=tonumber(detail:match('target=(%d+)'))
            local enemy_kind=kind_by_actor[id]
            if enemy_kind then
                ctx.record('MOBLOAD_DEATH',('tier=%d target=%d kind=%s source=%s key=%s measured=%d')
                    :format(tier,id,enemy_kind,detail:match('source=(%d+)'),detail:match('key=(%S+)'),measuring and 1 or 0))
                if measuring then measured.deaths=measured.deaths+1 end
            end
        elseif measuring then
            if kind=='SPIT_FIRE' then measured.spits=measured.spits+1
            elseif kind=='ENEMY_MELEE' then measured.melees=measured.melees+1
            elseif kind=='CAST_COMMITTED' then measured.casts=measured.casts+1 end
        end
    end
    require('mifa_native_scenario').start(ctx,'MOBLOAD',480,function(wait,await,check,owners)
        owners('camp_ready',function()
            return #ctx.roster()==ctx.expected_players and ctx.round_view.inspect().visible
        end)
        display(ctx)
        y3.game.set_game_speed(1)
        ctx.enemies.set_spawning(false)
        owners('begin',function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function() return ctx.training.phase()=='battle' end,150,'cannot_enter_battle')
        ctx.enemies.set_spawning(false)
        check('empty_before_fixture',#ctx.enemies.targets()==0)
        for id=1,ctx.expected_players do
            local h=ctx.combat.hero(id)
            local angle=(id-1)*2*math.pi/ctx.expected_players
            h.unit:set_point(ctx.point(185*math.cos(angle),185*math.sin(angle)),false)
            h.unit:set_attr('最大生命',100000)
            h.unit:set_hp(100000)
        end
        ctx.record('MOBLOAD_CONFIG',('players=%d steps=%d hz=20 hero_hp=100000 hostile_hp=native regular_spawns=off choices=off autofire=on ai=on'):format(ctx.expected_players,WINDOW))
        local sites={}
        for n=1,150 do
            local radius=390+((n-1)%3)*165
            local angle=(n*137.508%360)*math.pi/180
            local x,y=math.floor(radius*math.cos(angle)+.5),math.floor(radius*math.sin(angle)+.5)
            local create=ctx.enemies.prepare_load_site(x,y)
            if create then sites[#sites+1]={x=x,y=y,create=create} end
        end
        check('walkable_fixture_sites',#sites>=100,'count='..#sites)
        local function spawn(kind)
            site=site%#sites+1
            local point=sites[site]
            local a,why=point.create(kind)
            assert(a,'native_fixture_spawn_failed_'..tostring(why))
            kind_by_actor[a.id]=kind
            ctx.record('MOBLOAD_BIRTH',('tier=%d target=%d unit=%d kind=%s x=%d y=%d measured=%d')
                :format(tier,a.id,a.unit:get_id(),kind,point.x,point.y,measuring and 1 or 0))
        end
        local function fill()
            local before=ctx.enemies.targets()
            local ranged=0
            for _,a in ipairs(before) do if a.kind=='EN_005' then ranged=ranged+1 end end
            for _=#before+1,tier do
                if ranged<tier//3 then spawn('EN_005');ranged=ranged+1 else spawn('EN_001') end
            end
            -- Read the native live registry again only when spawning changed it.
            local live=before
            if #before<tier then live=ctx.enemies.targets() end
            assert(#live==tier,'incorrect_live_count_'..#live)
            return #before,#live,ranged
        end
        for _,target in ipairs({20,50,100}) do
            tier=target
            fill()
            for _=1,40 do wait(1);fill() end
            measured={deaths=0,spits=0,melees=0,casts=0}
            local first=ctx.tick()
            local floor_before,floor_after,ceiling=tier,tier,tier
            local min_before,min_live,max_live=tier,tier,tier
            measuring=true
            ctx.record('MOBLOAD_BEGIN',('tier=%d live=%d counter_ns=%s'):format(tier,tier,tostring(python.debug_ns_timestamp())))
            for step=1,WINDOW do
                wait(1)
                assert(ctx.training.phase()=='battle' and ctx.tick()==first+step,'battle_clock_interrupted')
                local before,live,ranged=fill()
                min_before,min_live,max_live=math.min(min_before,before),math.min(min_live,live),math.max(max_live,live)
                if step%20==0 then
                    ctx.record('MOBLOAD_SAMPLE',('tier=%d step=%d live=%d melee=%d ranged=%d min_before=%d min_live=%d max_live=%d')
                        :format(tier,step,live,live-ranged,ranged,min_before,min_live,max_live))
                    floor_before,floor_after,ceiling=math.min(floor_before,min_before),math.min(floor_after,min_live),math.max(ceiling,max_live)
                    min_before,min_live,max_live=tier,tier,tier
                end
            end
            ctx.record('MOBLOAD_FINISH',('tier=%d steps=%d min_before=%d min_live=%d max_live=%d deaths=%d fires=%d melees=%d casts=%d counter_ns=%s')
                :format(tier,WINDOW,floor_before,floor_after,ceiling,measured.deaths,measured.spits,measured.melees,measured.casts,
                    tostring(python.debug_ns_timestamp())))
            measuring=false
            check('combat_'..tier,measured.deaths>0 and measured.spits>0 and measured.melees>0 and measured.casts>0)
        end
        owners('all_seats_at_final_tier',function(id)
            return ctx.combat.alive(ctx.combat.hero(id)) and #ctx.enemies.targets()<=tier and #ctx.enemies.targets()>0
        end)
    end)
    return observe
end
return Check
