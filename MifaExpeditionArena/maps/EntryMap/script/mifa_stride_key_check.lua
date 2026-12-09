-- A legal four-card test loadout accelerates the setup. Each owner holds the same
-- movement key through the existing local input and synchronized intent path.
local Probe={}
function Probe.run(ctx,wait,await,check,owners,place)
    local heroes={ctx.combat.hero(1),ctx.combat.hero(2)}
    local stride=ctx.duo_stride
    local function point(seat)
        local p=heroes[seat].unit:get_point()
        return p:get_x(),p:get_y()
    end
    local function separate()
        place(1,1000,-350);place(2,1240,-350)
    end
    separate()
    wait(3)
    for seat,h in ipairs(heroes) do
        for n=1,4 do
            local before=h.unit:get_attr('移动速度')
            local ok,change=ctx.combat.apply_upgrade(h,'UG_005',3)
            assert(ok and change.delta==18)
            ctx.record('STRIDE_KEY_FIXTURE_CARD',('seat=%d n=%d option=UG_005 tier=3 delta=%d speed_before=%.4f speed_after=%.4f')
                :format(seat,n,change.delta,before,h.unit:get_attr('移动速度')))
        end
    end
    local function keys(stage,down)
        owners('keys_'..stage..(down and '_down' or '_up'),function(seat)
            ctx.record('STRIDE_KEY_EDGE',('stage=%s seat=%d key=W down=%d'):format(stage,seat,down and 1 or 0))
            ctx.set_local_key('W',down,'injected')
            return true
        end)
    end
    local function walk(stage,expected)
        separate();wait(3)
        keys(stage,true)
        wait(6)
        local from=ctx.tick()
        local starts={{point(1)},{point(2)}}
        wait(20)
        assert(ctx.tick()==from+20)
        for seat,h in ipairs(heroes) do
            local x,y=point(seat)
            local start=starts[seat]
            local speed=h.unit:get_attr('移动速度')
            local cm=((x-start[1])^2+(y-start[2])^2)^.5
            ctx.record('STRIDE_KEY_WALK',('stage=%s seat=%d from=%d ticks=20 x1=%.4f y1=%.4f x2=%.4f y2=%.4f speed=%.4f road=%.4f stride=%.4f cm=%.4f')
                :format(stage,seat,from,start[1],start[2],x,y,speed,ctx.road.state(h).bonus,stride.state(seat).bonus,cm))
            assert(math.abs(speed-expected)<.1 and ctx.road.state(h).bonus==0 and math.abs(cm/speed-1)<.035,
                'sustained keyboard speed '..stage..' seat '..seat)
        end
        keys(stage,false);wait(5)
    end
    walk('stacked',344)
    await(function()return ctx.tick()>=stride.state(1).ready_at end,230,'ready for high-speed contact')
    place(1,1000,-350);place(2,1120,-350)
    await(function()return stride.state(1).expires~=nil end,16,'high speed contact')
    local deadline=stride.state(1).expires
    walk('boosted',430)
    await(function()return ctx.tick()>=deadline end,110,'high speed effect expiry')
    walk('restored',344)
    check('key_speed_recovered',stride.state(1).bonus==0 and stride.state(2).bonus==0)
end
return Probe
