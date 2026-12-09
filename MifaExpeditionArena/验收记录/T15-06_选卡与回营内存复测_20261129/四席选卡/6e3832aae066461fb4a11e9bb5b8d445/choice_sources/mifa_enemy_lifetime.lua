-- Reuse only this encounter's ordinary enemies after their full death animation.
-- A combat actor, its ID, damage receipts, death listener and drop belong to one life.
local Lifetime={}
local LIMIT=48
local models={203042,101479}
local templates={}
local function states(unit)
    local bits=0
    for name,flag in pairs(y3.const.UnitEnumState) do
        if name~='禁止普攻' and name~='禁止施法' and unit:has_state(flag) then bits=bits|flag end
    end
    return bits
end

local function template(model)
    if templates[model]==nil then
        local base=y3.object.unit[require('mifa_enemy_templates').base]
        local ok,definition=pcall(base.new,base,nil,{model=model,destroy_after_die=false,poolable=false})
        templates[model]=ok and definition and definition.key or false
    end
    return templates[model]
end

function Lifetime.new(record)
    local free={[203042]={},[101479]={}}
    local owned={}
    local count,peak,new_units,reused,retired=0,0,0,0,0
    local api={}
    local function forget(unit)
        owned[unit]=nil
        count=count-1
    end
    local function reset(unit,point,model,owner)
        if not unit:is_exist() or unit:is_alive() then return false,'retired_identity' end
        if unit:get_owner():get_id()~=owner:get_id() then return false,'owner' end
        if unit:kv_serialize()~=owned[unit].kv then return false,'kv' end
        unit:remove_state('隐藏')
        unit:reborn(point)
        if not unit:is_exist() or not unit:is_alive() then return false,'revive' end
        if unit:get_model()~=model then return false,'model' end
        if states(unit)~=owned[unit].states then return false,'state' end
        if unit:kv_serialize()~=owned[unit].kv then return false,'kv' end
        if #unit:get_buffs()>0 then return false,'buff' end
        unit:stop()
        local x,y=point:get_x(),point:get_y()
        local pos=unit:get_point()
        if (pos:get_x()-x)^2+(pos:get_y()-y)^2>4 then
            unit:set_point(point,false)
            pos=unit:get_point()
            if (pos:get_x()-x)^2+(pos:get_y()-y)^2>4 then return false,'position' end
        end
        unit:set_animation_speed(1)
        unit:set_facing(0,0)
        return true
    end
    function api.take(owner,model,point)
        local key=template(model)
        if not key then return end
        local unit=table.remove(free[model])
        if unit then
            local ok,clean,reason=pcall(reset,unit,point,model,owner)
            if ok and clean then
                reused=reused+1
                return unit,key,'direct',true
            end
            record('ENEMY_LIFETIME_FALLBACK',('unit=%d model=%d reason=%s'):format(unit:get_id(),model,ok and reason or 'engine_error'))
            forget(unit)
            if unit:is_exist() then unit:remove() end
        end
        if count>=LIMIT then return end
        unit=y3.unit.create_unit(owner,key,point,0)
        if not unit then return end
        if unit:get_model()~=model then
            unit:remove()
            templates[model]=false
            return
        end
        owned[unit]={model=model,states=states(unit),kv=unit:kv_serialize()}
        count=count+1
        new_units=new_units+1
        peak=math.max(peak,count)
        return unit,key,'direct',false
    end
    function api.retire(actor,reason,has_pending_shot)
        local unit=actor.unit
        local previous=owned[unit]
        if not previous then return false end
        if reason=='retired' and actor.death_recorded and actor.xp_orb_id and not has_pending_shot
            and unit:is_exist() and not unit:is_alive() and not unit:has_state('隐藏') then
            unit:add_state('隐藏')
            table.insert(free[previous.model],unit)
            retired=retired+1
            return true
        end
        forget(unit)
        return false
    end
    function api.clear(reason)
        local idle=0
        for _,model in ipairs(models) do
            for _,unit in ipairs(free[model]) do
                forget(unit)
                if unit:is_exist() then unit:remove() end
                idle=idle+1
            end
            free[model]={}
        end
        if new_units>0 then
            record('ENEMY_LIFETIME_CLEAR',('reason=%s created=%d reused=%d retired=%d inactive_removed=%d remaining=%d peak=%d limit=%d')
                :format(reason,new_units,reused,retired,idle,count,peak,LIMIT))
        end
        peak,new_units,reused,retired=count,0,0,0
    end
    return api
end

return Lifetime
