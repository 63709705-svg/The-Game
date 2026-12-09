-- RL_017. The arena supplies one step per effective battle tick, including the boss phase.
local Stride={radius=120}
local HZ=require('mifa_spell_build').hz
local rule=require('mifa_relics').cards.RL_017
local speed_attr='移动速度'

function Stride.new(world,combat)
    local api={}
    local active,ready_at,touching={},{},{}
    local positions={{},{},{},{}}
    local last_tick
    local function speed(seat,rec,delta,reason)
        local u=rec.hero.unit
        if u:is_exist() then
            local old=u:get_attr(speed_attr)
            u:add_attr(speed_attr,delta-rec.bonus,'增益')
            world.record('DUO_STRIDE_SPEED',('seat=%d before=%.3f after=%.3f bonus=%.3f reason=%s')
                :format(seat,old,u:get_attr(speed_attr),delta,reason))
        end
        rec.bonus=delta
        rec.hero.duo_stride_speed_bonus=delta~=0 and delta or nil
    end
    local function release(seat,reason)
        local rec=active[seat]
        if rec then
            active[seat]=nil
            speed(seat,rec,0,reason)
        end
    end
    local function pair_key(a,b) return math.min(a,b)*4+math.max(a,b) end
    function api.release(hero,reason)
        if not hero or combat.hero(hero.id)~=hero then return end
        release(hero.id,reason)
        for id=1,4 do touching[pair_key(hero.id,id)]=nil end
    end
    function api.clear(reason)
        for seat=1,4 do release(seat,reason) end
        ready_at,touching,last_tick={},{},nil
    end
    local function sync_speed(seat,rec,reason)
        -- Road and card bonuses may change while the relic is running. Remove
        -- just our own contribution before calculating 25% of current speed.
        local other=rec.hero.unit:get_attr(speed_attr)-rec.bonus
        local desired=math.max(0,other)*rec.percent/100
        if math.abs(desired-rec.bonus)>.001 then speed(seat,rec,desired,reason) end
    end
    local function boost(hero,expires,percent)
        local rec=active[hero.id]
        if not rec then
            rec={hero=hero,expires=expires,bonus=0,percent=percent}
            active[hero.id]=rec
        end
        rec.expires=math.max(rec.expires,expires)
        sync_speed(hero.id,rec,'contact')
    end
    function api.refresh_speed(hero)
        local rec=active[hero.id]
        if rec and rec.hero==hero then sync_speed(hero.id,rec,'speed_changed') end
    end
    function api.state(seat)
        local rec=active[seat]
        return {bonus=rec and rec.bonus or 0,expires=rec and rec.expires,ready_at=ready_at[seat] or 0}
    end
    function api.step()
        local tick=world.tick()
        if tick==last_tick then return end
        last_tick=tick
        local any_owner=false
        for id=1,4 do
            local p=positions[id]
            p.hero=combat.hero(id)
            p.owns=p.hero and p.hero.build.relics and p.hero.build.relics.RL_017==true
            if p.owns then any_owner=true end
            local rec=active[id]
            if rec then
                if rec.hero~=p.hero or not combat.alive(rec.hero) then release(id,'unavailable')
                elseif tick>=rec.expires then release(id,'expired')
                else sync_speed(id,rec,'speed_changed') end
            end
        end
        if not any_owner then return end
        for _,p in ipairs(positions) do
            p.living=combat.alive(p.hero)
            if p.living then
                local pos=p.hero.unit:get_point()
                p.x,p.y=pos:get_x(),pos:get_y()
            end
        end
        for a=1,3 do
            local first=positions[a]
            for b=a+1,4 do
                local second=positions[b]
                local key=pair_key(a,b)
                if first.living and second.living and (first.owns or second.owns) then
                    local d2=(first.x-second.x)^2+(first.y-second.y)^2
                    local inside=d2<=(Stride.radius+.001)^2
                    if inside and touching[key]==false then
                        local can_a=first.owns and tick>=(ready_at[a] or 0)
                        local can_b=second.owns and tick>=(ready_at[b] or 0)
                        if can_a or can_b then
                            local ready=tick+rule.cooldown_s*HZ
                            local expires=tick+rule.duration_s*HZ
                            if can_a then ready_at[a]=ready end
                            if can_b then ready_at[b]=ready end
                            local owner,ally=can_a and a or b,can_a and b or a
                            world.record('DUO_STRIDE_TRIGGER',('owner=%d ally=%d expires=%d ready_at=%d distance=%.3f')
                                :format(owner,ally,expires,ready,math.sqrt(d2)))
                            boost(first.hero,expires,rule.move_pct)
                            boost(second.hero,expires,rule.move_pct)
                            if world.on_partner_sprint then world.on_partner_sprint(owner,ally) end
                        end
                    end
                    touching[key]=inside
                else touching[key]=nil end
            end
        end
    end
    return api
end
return Stride
