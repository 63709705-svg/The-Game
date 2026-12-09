local Dice={}
local first_terrain=require('mifa_spitter').first_terrain
local SPELL='SP_023'
local ROLL,END=12,18
local function tag(g)
    return ('spell=%s cast=%d key=%s source=%d age=%d'):format(SPELL,g.id,g.key,g.source.id,g.age)
end
function Dice.new(world,combat,can_cast,hit)
    local api,active,serial,paused={},{},0,false
    local view=require('mifa_dice_view').new()
    api.refresh_view,api.inspect_view=view.refresh,view.inspect
    function api.instances()return {table.unpack(active)} end
    local function release(g)
        if g.fx then g.fx:remove();g.fx=nil end
        view.remove(g)
    end
    local function close(g,reason)
        if g.ended then return end
        g.ended=reason
        for i,v in ipairs(active) do if v==g then table.remove(active,i);break end end
        release(g)
        world.record('DICE_END',tag(g)..(' face=%d reason=%s'):format(g.face or 0,reason))
    end
    local function pose(g)
        local f=1-(1-g.age/ROLL)^2
        g.x,g.y=g.sx+g.dx*g.span*f,g.sy+g.dy*g.span*f
        g.spin=720*f
        g.height=24+math.abs(math.sin(4*math.pi*f))*20*(1-g.age/ROLL)
        g.point=world.point(g.x,g.y)
        if g.fx then g.fx:set_point(g.point);g.fx:set_height(g.height)
        else g.fx=y3.particle.create{type=world.fx,target=g.point,height=g.height,scale=.3,time=-1,immediate=true} end
        view.track(g)
    end
    function api.cast(source)
        if not can_cast(source) then return nil end
        local s=combat.spell_stats(source,SPELL)
        if not s or s.spell_level<1 then return nil end
        local p=source.unit:get_point()
        local x,y=p:get_x(),p:get_y()
        local snap=combat.element_snapshot(source,s)
        local len=math.sqrt(snap.facing_dx^2+snap.facing_dy^2)
        if len==0 then return nil end
        local dx,dy=snap.facing_dx/len,snap.facing_dy/len
        local distance=s.cast_range
        local f,terrain=first_terrain(world.layout,x,y,dx*distance,dy*distance,20)
        serial=serial+1
        local g={id=serial,key=('r%d.die%d'):format(world.round(),serial),source=source,life=source.life,age=0,
            sx=x,sy=y,dx=dx,dy=dy,span=terrain and f*distance or distance,terrain=terrain or 'none',snapshot=snap,
            base=s.damage,base_radius=s.radius,level=s.spell_level,stage='rolling',last_tick=world.tick()}
        active[#active+1]=g
        world.record('DICE_START',tag(g)..(' level=%d base=%.3f base_radius=%.3f x=%.3f y=%.3f dx=%.6f dy=%.6f span=%.3f terrain=%s'):
            format(g.level,g.base,g.base_radius,x,y,dx,dy,g.span,g.terrain))
        world.actions.hero_cast(source,SPELL,g.key,world.fx)
        pose(g)
        return g
    end
    local function settle(g)
        -- get_random_int is an engine must_sync API. The combat clock consumes exactly one draw per landed die.
        g.face=GameAPI.get_random_int(1,6)
        g.damage=g.base*(30+20*g.face)/100
        g.radius=g.base_radius*(80+8*(g.face-1))/100
        g.stage='settled'
        world.record('DICE_FACE',tag(g)..(' face=%d x=%.3f y=%.3f damage=%.4f radius=%.3f'):
            format(g.face,g.x,g.y,g.damage,g.radius))
        view.track(g)
    end
    local function explode(g)
        release(g)
        g.stage='blast'
        g.fx=y3.particle.create{type=102702,target=g.point,height=8,scale=g.radius/200,time=-1,immediate=true}
        view.blast(g)
        world.record('DICE_BLAST',tag(g)..(' face=%d x=%.3f y=%.3f damage=%.4f radius=%.3f'):
            format(g.face,g.x,g.y,g.damage,g.radius))
        g.firing=true
        for _,a in ipairs(combat.spell_targets()) do
            if g.ended or not can_cast(g.source) then break end
            if a~=g.source and combat.targetable(a) then
                local p=a.unit:get_point()
                local dx,dy=p:get_x()-g.x,p:get_y()-g.y
                if dx*dx+dy*dy<=g.radius*g.radius then hit(g,('%s.t%d'):format(g.key,a.id),a,dx,dy) end
            end
        end
        g.firing=false
        if not g.ended and (not combat.alive(g.source) or g.life~=g.source.life) then close(g,'source_dead') end
    end
    function api.step()
        if paused or #active==0 then return end
        for _,g in ipairs(api.instances()) do
            if not g.ended then
                if not combat.alive(g.source) or g.life~=g.source.life then close(g,'source_dead')
                elseif can_cast(g.source) and g.last_tick~=world.tick() then
                    g.last_tick,g.age=world.tick(),g.age+1
                    if g.age<=ROLL then
                        pose(g)
                        if g.age==ROLL then settle(g) end
                    elseif g.age==ROLL+1 then explode(g)
                    elseif g.age==END then close(g,'completed') end
                end
            end
        end
    end
    function api.pause(value)
        paused=value
        for _,g in ipairs(active) do if g.fx then g.fx:set_animation_speed(value and 0 or 1) end end
    end
    function api.remove(source,reason)
        for i=#active,1,-1 do if not source or active[i].source==source then close(active[i],reason) end end
    end
    function api.clear(reason)
        api.remove(nil,reason);paused=false
        if reason=='reset' or reason=='restart' then serial=0 end
    end
    return api
end
return Dice
