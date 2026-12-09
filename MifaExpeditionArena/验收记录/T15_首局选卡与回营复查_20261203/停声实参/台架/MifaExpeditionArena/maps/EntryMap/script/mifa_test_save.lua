-- Every operation is scoped to the native player and the dedicated
-- test slot. Retrying an acknowledged native setter still retries the upload.
local Save = {}
Save.slot = 1

Save.native = {
    read = function(player, key)
        return y3.save_data.load_table(player, Save.slot, true)[key]
    end,
    write = function(player, key, value)
        y3.save_data.load_table(player, Save.slot, true)[key] = value
    end,
    upload = function(player)
        player:upload_save_data()
    end,
}

local function probe_key(key)
    return type(key) == 'string' and key:match('^[gp][0-9a-f]+$') and #key == 33
end

function Save.open(player, backend, accepts_key)
    backend = backend or Save.native
    accepts_key = accepts_key or probe_key
    local api = {}
    function api.read(key)
        local ok, value = pcall(backend.read, player, key)
        if not ok then return false, 'read_failed', tostring(value) end
        if value == '' then value = nil end
        return true, value
    end

    function api.submit(key, value)
        if not accepts_key(key) or type(value) ~= 'string' or value == '' then return false, 'invalid' end
        local ok, current, detail = api.read(key)
        if not ok then return false, current, detail end
        if current ~= nil and current ~= value then return false, 'conflict' end
        if current == nil then
            local written, reason = pcall(backend.write, player, key, value)
            if not written then return false, 'write_failed', tostring(reason) end
            local loaded, actual, why = api.read(key)
            if not loaded then return false, actual, why end
            if actual ~= value then return false, 'readback_mismatch' end
        end
        local uploaded, reason = pcall(backend.upload, player)
        if not uploaded then return false, 'upload_failed', tostring(reason) end
        -- Native upload has no durable-success return value. Only a fresh client
        -- reading this token may report that the archive survived a restart.
        return true, current and 'already_present' or 'submitted'
    end
    return api
end

return Save
