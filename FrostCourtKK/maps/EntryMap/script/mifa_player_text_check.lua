-- Capture the text submitted by the map to native UI in an opt-in solo test.
local Check = {}

function Check.read_resources(record, player)
    local key = 'official_res_1'
    record('PLAYER_RESOURCE_NAME', ('key=%s name=%s balance=%s'):format(
        key, y3.player.get_res_name(key), tostring(player:get(key))))
    -- These sound/model labels are editor metadata. Read them for the audit
    -- without submitting any of them to a game widget.
    for id = 134299892, 134299902 do
        record('QA018_ASSET_NAME', ('kind=sound id=%d label=%s'):format(id, GameAPI.audio_key_to_str(id)))
    end
    record('QA018_ASSET_NAME', ('kind=model id=200766 label=%s'):format(GameAPI.model_key_to_str(200766)))
end

function Check.start()
    local seen = {}
    local function observe(class, method)
        local original = class[method]
        class[method] = function(receiver, value, ...)
            if type(value) == 'string' and value ~= '' then
                local caller = debug.getinfo(2, 'Sl')
                local source = caller and caller.source:match('(mifa_[%w_]+%.lua)$')
                if source then
                    local location = source .. ':' .. caller.currentline
                    local key = method .. '/' .. location .. '/' .. value
                    if not seen[key] then
                        seen[key] = true
                        -- Preserve newlines and non-ASCII bytes on a single log line.
                        local hex = value:gsub('.', function(c) return ('%02x'):format(c:byte()) end)
                        log.info(('[MIFA_TEXT] %s %s %s'):format(method, location, hex))
                    end
                end
            end
            return original(receiver, value, ...)
        end
    end
    observe(y3.ui, 'set_text')
    observe(y3.ui, 'display_message')
    observe(y3.player, 'display_info')
    observe(y3.player, 'display_message')
end

return Check
