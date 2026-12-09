-- Each plant stays rooted where its owner cast. Planting and attacking use independent clocks.
local Build=require 'mifa_spell_build'
local Vine={}
local SPELL='SP_022'
local ATTACK_CREDIT,ATTACK_DUE=135,2000 -- 1.35 strikes/second on a 20 Hz combat clock
local function detail(v)
    return ('spell=SP_022 id=%d key=%s source=%d age=%d hits=%d x=%.3f y=%.3f'):
        format(v.id,v.key,v.source.id,v.age,v.hits,v.x,v.y)
end
function Vine.new(world,combat,can_cast,nearest,hit)
    local api,active,serial={},{},0
    local view=require('mifa_vine_view').new()
    api.inspect,api.refresh_view=view.inspect,view.refresh
    function api.instances()return {table.unpack(active)} end
    local function record_end(v)world.record('VINE_END',detail(v)..' reason='..v.ended) end
    local function close(v,reason)
        if v.ended then return end
        v.ended=reason;v.flash=nil
        for i,other in ipairs(active) do if v==other then table.remove(active,i);break end end
        view.remove(v)
        if not v.firing then record_end(v) end
    end
    function api.cast(source)
        if not can_cast(source) or Build.spell_level(source.build,SPELL)==0 then return nil end
        local stats=combat.spell_stats(source,SPELL)
        local point=source.unit:get_point()
        serial=serial+1
        local v={id=serial,key=('r%d.vine%d'):format(world.round(),serial),source=source,life=source.life,
            x=point:get_x(),y=point:get_y(),z=point.get_z and point:get_z() or 0,age=0,credit=0,hits=0,
            last_tick=world.tick(),damage=stats.damage,radius=stats.radius,lifetime=stats.lifetime_ticks,snapshot=combat.element_snapshot(source,stats)}
        active[#active+1]=v
        world.record('VINE_START',detail(v)..(' level=%d damage=%.3f radius=%.3f lifetime=%d rate=1.35'):
            format(stats.spell_level,v.damage,v.radius,v.lifetime))
        world.actions.hero_cast(source,SPELL,v.key,world.fx)
        view.track(v)
        return v
    end
    local function pulse(v)
        local t=nearest(v.x,v.y,v.radius)
        world.record('VINE_ATTACK',detail(v)..(' target=%d'):format(t and t.id or 0))
        if not t then return end
        local p=t.unit:get_point()
        local tx,ty=p:get_x(),p:get_y()
        local tz=p.get_z and p:get_z() or 0
        local key=('%s.a%d.t%d'):format(v.key,v.age,t.id)
        v.firing=true
        if hit(v,key,t,tx-v.x,ty-v.y) then
            v.hits=v.hits+1
            world.record('VINE_HIT',detail(v)..(' target=%d hitkey=%s tx=%.3f ty=%.3f'):format(t.id,key,tx,ty))
            if not v.ended then v.flash={x=tx,y=ty,z=tz,target=t.id,until_age=v.age+3} end
        end
        v.firing=nil
        if v.ended then record_end(v) end
    end
    function api.step()
        if #active==0 then return end
        for _,v in ipairs(api.instances()) do
            if not v.ended and v.last_tick~=world.tick() then
                if not combat.alive(v.source) or v.source.life~=v.life then close(v,'source_dead')
                elseif can_cast(v.source) then
                    v.last_tick,v.age=world.tick(),v.age+1
                    if v.age==v.lifetime then close(v,'expired')
                    else
                        if v.flash and v.age>=v.flash.until_age then v.flash=nil end
                        v.credit=v.credit+ATTACK_CREDIT
                        if v.credit>=ATTACK_DUE then v.credit=v.credit-ATTACK_DUE;pulse(v) end
                        if not v.ended then view.track(v) end
                    end
                end
            end
        end
    end
    function api.remove(source,reason)
        for i=#active,1,-1 do if not source or active[i].source==source then close(active[i],reason) end end
    end
    function api.clear(reason)
        api.remove(nil,reason)
        if reason=='reset' or reason=='restart' then serial=0 end
    end
    function api.pause() end -- Game-state timers and the projected lashing vine both use effective ticks.
    return api
end
return Vine
