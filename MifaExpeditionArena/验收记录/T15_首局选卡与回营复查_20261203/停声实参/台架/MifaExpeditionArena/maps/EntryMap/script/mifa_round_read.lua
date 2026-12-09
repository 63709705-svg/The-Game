-- A separate, read-only Y3 process verifies the previous training run.
local Save = require 'mifa_training_save'
local Check = {}

function Check.start(ctx)
    local passed, failures = 0, 0
    y3.timer.wait(0.5, function()
        local ok, err = pcall(function()
            local writer = ctx.writer_id
            assert(type(writer) == 'string' and #writer == 32 and writer:match('^[0-9a-f]+$'), 'bad writer id')
            local request = ctx.rounds
            if type(request) == 'string' then
                local list = {}
                for n in request:gmatch('[^,]+') do list[#list+1] = n end
                assert(table.concat(list, ',') == request, 'bad round list')
                request = list
            end
            assert(type(request) == 'table' and #request > 0, 'empty round list')
            local player = assert(y3.player.get_by_id(1))
            local seen = {}
            for _, n in ipairs(request) do
                n = tostring(n)
                assert(n:match('^[1-9][0-9]*$') and not seen[n], 'bad or repeated round')
                seen[n] = true
                local match = writer .. '.r' .. n
                local loaded, receipt = Save.read(player, match)
                assert(loaded and receipt, 'missing_or_invalid_receipt_' .. n)
                ctx.record('ROUND_REOPEN', ('writer=%s player=%d match=%s receipt=%s'):format(
                    writer, player:get_id(), match, receipt))
                passed = passed+1
            end
        end)
        if not ok then
            failures = 1
            ctx.record('ROUND_READ_ERROR', 'detail=' .. tostring(err):gsub('%s','_'))
        end
        ctx.record('ROUND_READ_END', ('writer=%s cases=%d failures=%d'):format(tostring(ctx.writer_id), passed+failures, failures))
        y3.timer.wait(0.25, function() y3.player.get_by_id(1):exit_game() end)
    end)
end

return Check
