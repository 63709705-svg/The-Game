-- All runes share the ordinary projectile, damage and element paths.
local Build=require 'mifa_spell_build'
local Cardinal={}
local axes=require('mifa_build_card_rules').cardinal_axes
local config=Build.cardinal

function Cardinal.new(world,combat,launch,can_cast)
    local queue={}
    local group=0
    local api={}

    local function volley(source,number,ordinal,stats,snapshot)
        local p=source.unit:get_point()
        local x,y=p:get_x(),p:get_y()
        local shots={}
        for direction=1,stats.cardinal_projectiles do
            local axis=axes[direction]
            local dx,dy=axis[1],axis[2]
            shots[direction]=launch({spell=config.spell,source=source,x=x,y=y,dx=dx,dy=dy,
                aim=0,direction=direction,remaining=config.range,speed_per_tick=config.speed,
                lifetime=math.ceil(config.range/config.speed)+2,generation=0,ordinal=ordinal,burst=number,
                stats=stats,snapshot=snapshot,damage=stats.damage,radius=stats.radius,
                scale=stats.projectile_scale,impact_scale=stats.impact_scale},x+dx*config.range,y+dy*config.range)
        end
        world.record('CARDINAL_VOLLEY',('spell=%s source=%d group=%d volley=%d directions=%d tick=%d x=%.3f y=%.3f')
            :format(config.spell,source.id,number,ordinal,#shots,world.tick(),x,y))
        return shots
    end
    function api.cast(source)
        if not can_cast(source) or Build.spell_level(source.build,config.spell)==0 then return nil end
        local stats=combat.spell_stats(source,config.spell)
        local snapshot=combat.element_snapshot(source,stats)
        group=group+1
        local shots=volley(source,group,1,stats,snapshot)
        if stats.burst_count==2 then
            queue[#queue+1]={source=source,round=source.round,life=source.life,group=group,
                due=world.tick()+stats.burst_gap_ticks,stats=stats,snapshot=snapshot}
        end
        return shots
    end
    function api.step()
        while queue[1] and queue[1].due<=world.tick() do
            local ticket=table.remove(queue,1)
            local source=ticket.source
            if source.round==world.round() and source.life==ticket.life and can_cast(source) then
                volley(source,ticket.group,2,ticket.stats,ticket.snapshot)
            end
        end
    end
    function api.pending() return #queue end
    function api.cancel(source)
        for i=#queue,1,-1 do
            if not source or queue[i].source==source then table.remove(queue,i) end
        end
    end
    function api.reset()
        queue,group={},0
    end
    return api
end
return Cardinal
