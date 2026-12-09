-- Dedicated solo camp probe. Normal matches do not load this module.
local Probe = {}
local UNITS, WORK_TICKS = 12, 800
local orders = {
    {'idle', 'point', 'move', 'path'}, {'point', 'path', 'idle', 'move'},
    {'path', 'move', 'point', 'idle'}, {'move', 'idle', 'path', 'point'},
}

local function clock()
    return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp()))))
end

function Probe.start(ctx)
    require('mifa_native_scenario').start(ctx, 'MOVEMEM', 1200, function(wait, await, check)
        await(function() return ctx.training.state(1).can_start end, 240, 'camp did not become ready')
        local center = assert(ctx.hero(1)):get_point()
        local cx, cy = math.floor(center:get_x()), math.floor(center:get_y())
        local owner = y3.player.get_by_id(31)
        local templates = require('mifa_enemy_templates')
        local fixtures, ids = {}, {}
        local opening_balance = ctx.account.snapshot(1).profile.balance
        local function camp()
            assert(ctx.training.phase()=='prepare' and ctx.account.snapshot(1).profile.balance==opening_balance,
                'camp or isolated account changed')
            for index, f in ipairs(fixtures) do
                assert(f.unit:is_exist() and f.unit:is_alive() and f.unit:get_id()==ids[index], 'fixture changed')
            end
        end
        for index=1,UNITS do
            local angle = 2*math.pi*index/UNITS
            local x, y = cx+math.floor(490*math.cos(angle)), cy+math.floor(490*math.sin(angle))
            local anchor = ctx.point(x, y)
            local unit = assert(templates.create(owner, 203042, anchor, false))
            unit:add_state('禁止普攻')
            unit:add_state('禁止施法')
            unit:set_alert_range(0)
            unit:set_reward_exp(0)
            unit:set_attr('移动速度',165)
            assert(unit:get_model()==203042)
            local f = {x=x, y=y, anchor=anchor, unit=unit}
            for _, d in ipairs({{240,0},{0,240},{170,170},{170,-170}}) do
                local clear = true
                for offset=0,24 do
                    for sign=-1,1,2 do
                        local gx = x + sign*math.floor(d[1]*(64+offset)/64)
                        local gy = y + sign*math.floor(d[2]*(64+offset)/64)
                        if not unit:can_walk_to(anchor, ctx.point(gx, gy)) then clear = false; break end
                    end
                    if not clear then break end
                end
                if clear then
                    f.dx, f.dy = d[1], d[2]
                    break
                end
            end
            assert(f.dx, 'no symmetric reachable lane for unit '..index)
            fixtures[index], ids[index] = f, unit:get_id()
            ctx.record('MOVEMEM_LANE', ('index=%d id=%d x=%d y=%d dx=%d dy=%d'):format(index,ids[index],x,y,f.dx,f.dy))
        end

        local function reset()
            for _, f in ipairs(fixtures) do
                f.unit:stop()
                f.unit:set_point(f.anchor, false)
            end
            wait(20)
            camp()
        end

        local function stable_window(block, arm, stage)
            collectgarbage('collect')
            local id = ('block=%d arm=%s stage=%s'):format(block, arm, stage)
            local start = clock()
            ctx.record('LIFETIME_WINDOW', id..' counter_ns='..start)
            repeat wait(1) until clock()-start>=6500000000
            ctx.record('LIFETIME_WINDOW_END', id..' counter_ns='..clock())
            ctx.record('MOVEMEM_LUA', id..(' heap_KiB=%.3f'):format(collectgarbage('count')))
        end

        local function exercise(arm, ticks, block)
            local point_calls, queries, reachable, commands, stamp, moved = 0,0,0,0,0,0
            local origins, travel = {}, {}
            for i,f in ipairs(fixtures) do
                local p = f.unit:get_point()
                origins[i] = {p:get_x(),p:get_y()}
                travel[i] = 0
            end
            local begin = clock()
            for tick=1,ticks do
                for index,f in ipairs(fixtures) do
                    local sign = ((tick-1)//30+index)%2==0 and 1 or -1
                    local scale = 64+(tick*17+index*7)%25
                    local gx = f.x+sign*math.floor(f.dx*scale/64)
                    local gy = f.y+sign*math.floor(f.dy*scale/64)
                    stamp = (stamp*31 + f.x*3 + f.y*5 + gx*7 + gy*11 + index) % 100000007
                    if arm~='idle' then
                        local src = ctx.point(f.x, f.y)
                        local dst = ctx.point(gx, gy)
                        point_calls = point_calls+2
                        if arm=='path' or arm=='move' then
                            queries = queries+1
                            if f.unit:can_walk_to(src, dst) then reachable = reachable+1 end
                        end
                        if arm=='move' then
                            assert(f.unit:move_to_pos(dst), 'native move command missing')
                            commands = commands+1
                        end
                    end
                end
                wait(1)
                if tick==5 or tick%15==0 then
                    -- Same native position observations in every arm, outside the operation counts.
                    for i,f in ipairs(fixtures) do
                        local pos = f.unit:get_point()
                        local distance_sq = (pos:get_x()-origins[i][1])^2+(pos:get_y()-origins[i][2])^2
                        if travel[i]<16 and distance_sq>=16 then moved=moved+1 end
                        travel[i]=math.max(travel[i],distance_sq)
                    end
                end
                if block and tick%100==0 then
                    ctx.record('MOVEMEM_PROGRESS',('block=%d arm=%s ticks=%d points=%d queries=%d reachable=%d unreachable=%d orders=%d stamp=%d moved=%d')
                        :format(block,arm,tick,point_calls,queries,reachable,queries-reachable,commands,stamp,moved))
                end
            end
            local active_end = clock()
            if ticks==WORK_TICKS then
                -- Same 42-second wall window despite small host timing differences across the 800 game ticks.
                while clock()-begin<42000000000 do wait(1) end
            end
            local finish=clock()
            if block then
                local maxima={}
                for i,squared in ipairs(travel) do maxima[i]=('%.3f'):format(math.sqrt(squared)) end
                ctx.record('MOVEMEM_TRAVEL',('block=%d arm=%s max_cm=%s'):format(block,arm,table.concat(maxima,',')))
            end
            return begin, finish, point_calls, queries, reachable, commands, stamp, moved, active_end
        end

        reset()
        local _, _, _, _, ready, warm_moves, _, warm_moved = exercise('move', 60)
        ctx.record('MOVEMEM_WARM', ('reachable=%d commands=%d moved=%d'):format(ready,warm_moves,warm_moved))
        assert(ready>=0 and ready<=UNITS*60 and warm_moves==UNITS*60 and warm_moved>0, 'warm route or movement failed')
        reset()
        ctx.record('MOVEMEM_FIXTURES', ('created=%d ids=%s warm_ticks=60 warm_orders=%d moved=%d')
            :format(UNITS, table.concat(ids, ','), warm_moves, warm_moved))
        for group, order in ipairs(orders) do
            for position,arm in ipairs(order) do
                local block = (group-1)*#order+position
                reset()
                stable_window(block, arm, 'before')
                local begin, finish, points, queries, reaches, commands, stamp, moved, active_end = exercise(arm, WORK_TICKS, block)
                reset()
                local n = UNITS*WORK_TICKS
                ctx.record('MOVEMEM_BLOCK', ('block=%d group=%d arm=%s ticks=%d bundles=%d points=%d queries=%d reachable=%d unreachable=%d orders=%d stamp=%d moved=%d start_ns=%d finish_ns=%d active_end_ns=%d lua_pre_gc_KiB=%.3f')
                    :format(block,group,arm,WORK_TICKS,n,points,queries,reaches,queries-reaches,commands,stamp,moved,begin,finish,active_end,collectgarbage('count')))
                assert(queries>=0 and reaches>=0 and reaches<=queries and commands==(arm=='move' and n or 0),'native operation count mismatch')
                stable_window(block, arm, 'after')
            end
        end
        for _,f in ipairs(fixtures) do f.unit:remove() end
        wait(5)
        for _,f in ipairs(fixtures) do assert(not f.unit:is_exist(), 'fixture remained in camp') end
        check('fixed_native_units_retired', true, 'created=12 removed=12 blocks=16 orders=38400')
    end)
end

return Probe
