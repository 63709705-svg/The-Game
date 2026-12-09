local Probe={}
function Probe.run(ctx,wait,await,check,place,capture)
    local heroes={ctx.combat.hero(1),ctx.combat.hero(2)}
    local base,base_walk={},{}
    local function at(t)
        await(function()return ctx.tick()>=t end,230,'battle clock '..t)
        assert(ctx.tick()==t,'missed battle tick '..t)
    end
    local function position(seat)
        local p=heroes[seat].unit:get_point()
        return p:get_x(),p:get_y()
    end
    local function snap(stage,factor)
        local ax,ay=position(1)
        local bx,by=position(2)
        local distance=((ax-bx)^2+(ay-by)^2)^.5
        for seat,h in ipairs(heroes) do
            local native=h.unit:get_attr('移动速度')
            local s,road=ctx.duo_stride.state(seat),ctx.road.state(h)
            ctx.record('STRIDE_NATIVE',('stage=%s seat=%d speed=%.4f base=%.4f road=%.4f stride=%.4f expires=%d ready=%d distance=%.4f x=%.3f y=%.3f')
                :format(stage,seat,native,base[seat],road.bonus,s.bonus,s.expires or 0,s.ready_at,distance,position(seat)))
            assert(math.abs(road.bonus)<.01 and math.abs(native-base[seat]*factor)<.08,'speed at '..stage)
        end
    end
    local function walk(stage,factor)
        for seat,h in ipairs(heroes) do
            local x=1000+(seat-1)*240
            place(seat,x,-350)
            h.unit:set_facing(0,0);h.unit:move_to_pos(ctx.point(x+730,-350))
        end
        wait(5)
        local start=ctx.tick()
        local before={}
        for seat=1,2 do before[seat]={position(seat)} end
        at(start+20)
        for seat,h in ipairs(heroes) do
            local x,y=position(seat)
            local origin=before[seat]
            local cm=((x-origin[1])^2+(y-origin[2])^2)^.5
            local speed=h.unit:get_attr('移动速度')
            ctx.record('STRIDE_WALK',('stage=%s seat=%d start=%d ticks=20 x1=%.4f y1=%.4f x2=%.4f y2=%.4f speed=%.4f road=%.4f cm=%.4f')
                :format(stage,seat,start,origin[1],origin[2],x,y,speed,ctx.road.state(h).bonus,cm))
            if stage=='baseline' then base_walk[seat]=cm end
            assert(x>origin[1] and math.abs(y-origin[2])<2 and math.abs(cm/speed-1)<.055 and
                math.abs(cm/base_walk[seat]-factor)<.06,'actual displacement '..stage..' seat '..seat)
            h.unit:stop()
        end
    end
    local function gap(width)
        place(1,1000,-350);place(2,1000+width,-350)
    end
    -- Show the ordinary road contribution separately, before any eligible contact.
    place(1,1000,450);place(2,1400,450);wait(24)
    for seat,h in ipairs(heroes) do
        local r=ctx.road.state(h)
        ctx.record('STRIDE_ROAD_BASE',('seat=%d speed=%.4f road=%.4f stride=%.4f'):format(seat,h.unit:get_attr('移动速度'),r.bonus,ctx.duo_stride.state(seat).bonus))
        assert(r.bonus>0 and ctx.duo_stride.state(seat).bonus==0)
    end
    gap(240);wait(24)
    for seat,h in ipairs(heroes) do base[seat]=h.unit:get_attr('移动速度') end
    snap('off_road',1);walk('baseline',1)
    gap(121);wait(2);snap('outside',1)
    gap(120)
    await(function()return ctx.duo_stride.state(1).expires~=nil end,14,'first physical contact')
    local t=ctx.duo_stride.state(1).expires-100
    at(t);snap('trigger',1.25);capture('boost')
    walk('boosted',1.25)
    at(t+59);gap(120);at(t+60);snap('early_reentry',1.25)
    at(t+99);snap('last_active',1.25)
    at(t+100);snap('expired',1);capture('restored')
    walk('restored',1)
    at(t+197);gap(120);at(t+198);snap('late_reentry',1)
    gap(121);at(t+199);snap('last_cooldown',1)
    gap(120);at(t+200);snap('retrigger',1.25)
    at(t+299);snap('second_last_active',1.25)
    at(t+300);snap('second_expired',1)
    check('isolated_inventory',ctx.growth.has_relic(1,'RL_017') and not ctx.growth.has_relic(2,'RL_017'))
end
return Probe
