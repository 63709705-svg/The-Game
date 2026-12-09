-- Check the constructors used by expanded combat before creating the match.
local Controllers = {}
local bindings = {
    {'SP_001','beam'}, {'SP_002','orbit'}, {'SP_004','wings'}, {'SP_006','cardinal'},
    {'SP_008','falling'}, {'SP_009','hexbomb'}, {'SP_010','familiar'}, {'SP_012','returnblade'},
    {'SP_014','phantom'}, {'SP_015','rockyroad'}, {'SP_016','scepter'}, {'SP_017','slam'},
    {'SP_019','barrage'}, {'SP_020','scythe'}, {'SP_021','swipe'}, {'SP_022','vine'},
    {'SP_023','dice'}, {'SP_024','tremor'}, {'SP_025','buzzsaw'},
}

function Controllers.load()
    local result, errors = {}, {}
    for _, binding in ipairs(bindings) do
        local id, key = binding[1], binding[2]
        local module = 'mifa_'..key
        local ok, controller = pcall(require, module)
        if ok and type(controller) == 'table' and type(controller.new) == 'function' then
            result[key] = controller
        else
            local reason = ok and '缺少构造函数 new' or tostring(controller)
            errors[#errors+1] = 'spells['..id..'].controller — '..module..' '..reason
        end
    end
    if #errors > 0 then error(table.concat(errors, '\n'), 0) end
    return result
end

return Controllers
