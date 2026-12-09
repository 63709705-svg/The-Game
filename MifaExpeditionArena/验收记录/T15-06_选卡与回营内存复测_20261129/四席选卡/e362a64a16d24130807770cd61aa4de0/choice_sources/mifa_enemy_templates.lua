-- Ground enemies share their gameplay template. Each model needs only one
-- derived definition per map session, including every subsequent expedition.
local Templates={base=201339863}
local models={203042,101479}
local by_model
local checked={}

function Templates.for_model(model)
    if not by_model then
        by_model={}
        local base=y3.object.unit[Templates.base]
        for _,id in ipairs(models) do
            local ok,derived=pcall(base.new,base,nil,{model=id})
            if ok and derived and derived.key then by_model[id]=derived.key end
        end
    end
    return by_model[model] or Templates.base
end

function Templates.create(owner,model,point,legacy)
    local key=legacy and Templates.base or Templates.for_model(model)
    local unit=y3.unit.create_unit(owner,key,point,0)
    if key~=Templates.base then
        if unit and (checked[model] or unit:get_model()==model) then
            checked[model]=true
            return unit,key,'direct'
        end
        by_model[model]=nil
        if not unit then
            key=Templates.base
            unit=y3.unit.create_unit(owner,key,point,0)
        end
    end
    if unit then unit:replace_model(model) end
    return unit,key,legacy and 'swap' or 'fallback'
end

return Templates
