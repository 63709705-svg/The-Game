-- Prototype tuning for FX-193. The catalog specifies a healing pickup without base drop/heal values.
local Potions={id='PICKUP_HEALTH_POTION',art_id='FX-193',heal=20,radius=96,chance_per_thousand=50}
local Relics=require 'mifa_relics'
local HealthReceipt=require 'mifa_health_receipt'

-- Mix the synchronized seed with a single enemy life without advancing combat or card RNG.
function Potions.roll(seed,round,enemy,life)
    local h=(seed ~ (round*0x9e3779b9) ~ (enemy*0x85ebca6b) ~ life) & 0xffffffff
    h=((h ~ (h >> 16))*0x7feb352d) & 0xffffffff
    h=((h ~ (h >> 15))*0x846ca68b) & 0xffffffff
    return ((h ~ (h >> 16)) % 1000)+1
end

local function grid(x) return math.floor(x*1000+0.5) end
local function copy(p) return {id=p.id,x=p.x,y=p.y,source=p.source,created=p.created} end
local function held(hero,id)
    return hero.build and hero.build.relics and hero.build.relics[id]
end

-- Used both by a run reset and when the camp replaces the old role's build.
function Potions.clear_bonus(h)
    local bonus=h.build and h.build.potion_max_bonus
    if not bonus then return end
    h.build.potion_max_bonus=nil
    local u=h.unit
    if u and u:is_exist() then
        local hp=u:get_hp()
        u:add_attr('最大生命',-bonus,'增益')
        if hp>0 and u:is_alive() then u:set_hp(math.min(hp,u:get_attr('最大生命'))) end
    end
end

function Potions.new(world,combat,online)
    local api,ground={},{}
    function api.list()
        local out={}
        for _,p in ipairs(ground) do out[#out+1]=copy(p) end
        return out
    end
    -- Called exactly once, after progression has found a reachable point for this enemy death.
    function api.drop(actor,shard)
        local killer=online(actor.last_source or 0)
        local chance=Potions.chance_per_thousand
        if killer and killer.role_id=='CH_001' then chance=chance*110//100 end
        local seed=y3.math.get_random_seed()
        local roll=Potions.roll(seed,actor.round,actor.id,actor.life)
        local id=shard.id..'.potion'
        world.record('POTION_ROLL',('id=%s source=%d killer=%d seed=%d roll=%d chance=%d hit=%d')
            :format(id,actor.id,killer and killer.id or 0,seed,roll,chance,roll<=chance and 1 or 0))
        if roll>chance then return end
        local p={id=id,x=shard.x,y=shard.y,source=actor.id,created=world.tick()}
        ground[#ground+1]=p
        world.record('POTION_DROP',('id=%s content=%s art=%s source=%d kind=%s x=%.3f y=%.3f base=%d radius=%d')
            :format(id,Potions.id,Potions.art_id,actor.id,actor.kind,p.x,p.y,Potions.heal,Potions.radius))
        if world.on_potion_drop then world.on_potion_drop(copy(p)) end
    end
    local function collector(p)
        local winner,best,seats=nil,nil,{}
        local gx,gy=grid(p.x),grid(p.y)
        for seat=1,4 do
            local h=online(seat)
            if h and combat.alive(h) and (h.unit:get_hp()<h.unit:get_attr('最大生命') or held(h,'RL_008')) then
                local pos=h.unit:get_point()
                local dx,dy=grid(pos:get_x())-gx,grid(pos:get_y())-gy
                local squared=dx*dx+dy*dy
                if squared<=(Potions.radius*1000)^2 then
                    seats[#seats+1]=seat
                    if not best or squared<best then winner,best=h,squared end
                end
            end
        end
        return winner,seats
    end
    local function restore(hero,amount)
        local u=hero.unit
        local before,maximum=u:get_hp(),u:get_attr('最大生命')
        if before<maximum and amount>0 then u:set_hp(math.min(maximum,before+amount)) end
        local after=u:get_hp()
        if after~=before and combat.health_changed then combat.health_changed(hero) end
        return before,after,maximum
    end
    local function share(h,id,restored)
        local requested=restored*Relics.cards.RL_007.shared_potion_heal_pct/100
        for seat=1,4 do
            local ally=online(seat)
            if ally and ally~=h and combat.alive(ally) then
                -- Uses the original pickup's actual heal. A teammate's heal cannot create another pickup.
                local before,after,maximum=restore(ally,requested)
                world.record('POTION_SHARE',('id=%s player=%d ally=%d before=%.6f after=%.6f requested=%.6f restored=%.6f')
                    :format(id,h.id,seat,before,after,requested,after-before)
                    ..HealthReceipt.heal_fields(restored,Relics.cards.RL_007.shared_potion_heal_pct/100,requested,before,after,maximum))
                if after>before and world.on_potion_share then world.on_potion_share(seat,after-before) end
            end
        end
    end
    local function increase_maximum(h,id)
        local u=h.unit
        local hp,before=u:get_hp(),u:get_attr('最大生命')
        local gain=Relics.cards.RL_008.max_health_per_potion
        u:add_attr('最大生命',gain,'增益')
        local after=u:get_attr('最大生命')
        u:set_hp(hp) -- Y3 may also change current life when an attribute bonus is applied.
        h.build.potion_max_bonus=(h.build.potion_max_bonus or 0)+gain
        if combat.health_changed then combat.health_changed(h) end
        world.record('POTION_MAX',('id=%s player=%d before=%.6f after=%.6f gain=%.6f hp_before=%.6f hp_after=%.6f')
            :format(id,h.id,before,after,after-before,hp,u:get_hp()))
        return after-before
    end
    local function resolve(index,requested)
        local p=ground[index]
        if p.created>=world.tick() then return false,'newborn' end
        local h,seats=collector(p)
        if not h then return false,'no_collector' end
        if requested and requested~=h.id then return false,'another_collector' end
        table.remove(ground,index) -- Claim before any health write, event, or presentation callback.
        local base=h.role_id=='CH_012' and Potions.heal*120/100 or Potions.heal
        local heal=Relics.heal_amount(h,base)
        local before,after,maximum=restore(h,heal)
        local restored=after-before
        world.record('POTION_PICKUP',('id=%s player=%d contenders=%s count=%d before=%.6f after=%.6f max=%.6f healing=%.6f restored=%.6f')
            :format(p.id,h.id,table.concat(seats,','),#seats,before,after,maximum,heal,restored)
            ..HealthReceipt.heal_fields(Potions.heal,heal/Potions.heal,heal,before,after,maximum))
        if held(h,'RL_007') then share(h,p.id,restored) end
        local gain=held(h,'RL_008') and increase_maximum(h,p.id) or 0
        if world.on_potion_remove then world.on_potion_remove(p,'pickup',h.id,restored,gain) end
        return true,'picked'
    end
    function api.try_pickup(id,seat)
        for i,p in ipairs(ground) do if p.id==id then return resolve(i,seat) end end
        return false,'gone'
    end
    function api.step()
        local i=1
        while i<=#ground do
            if not resolve(i) then i=i+1 end
        end
    end
    function api.clear(reason)
        for _,p in ipairs(ground) do
            if world.on_potion_remove then world.on_potion_remove(p,reason) end
        end
        ground={}
    end
    return api
end
return Potions
