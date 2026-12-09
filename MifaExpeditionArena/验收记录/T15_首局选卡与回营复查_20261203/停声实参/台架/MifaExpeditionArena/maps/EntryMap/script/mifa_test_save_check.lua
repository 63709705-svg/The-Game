-- The runner supplies a fresh token and starts a second Y3 process for the read phase.
local Check = {}
local Save = require 'mifa_test_save'

function Check.start(ctx)
    local phase, token = ctx.phase, ctx.token
    local passed, failed = 0, 0
    local function check(name, ok, detail)
        if ok then passed=passed+1 else failed=failed+1 end
        ctx.record('SAVE_CASE', ('name=%s pass=%d %s'):format(name,ok and 1 or 0,detail or ''))
        if not ok then error(name, 0) end
    end
    local function report(ok, status, detail)
        return ('ok=%d status=%s detail=%s'):format(ok and 1 or 0,tostring(status),
            tostring(detail or '-'):gsub('%s','_'))
    end
    local function exercise()
        assert(phase=='write' or phase=='read','invalid save phase')
        assert(type(token)=='string' and #token==32 and token:match('^[0-9a-f]+$'),'invalid save token')
        local player = assert(y3.player.get_by_id(1))
        assert(player:is_alive(),'test save needs the active player in seat 1')
        local store = Save.open(player)
        local guard, probe = 'g'..token, 'p'..token
        local guard_value, probe_value = 'guard-'..token, 'probe-'..token
        ctx.record('SAVE_PHASE', ('phase=%s token=%s slot=%d player=%d'):format(phase,token,Save.slot,player:get_id()))

        local function verify(name, key, expected)
            local ok, value, detail = store.read(key)
            check(name, ok and value == expected, report(ok,value,detail))
        end
        if phase=='read' then
            -- This process is read-only. Missing data cannot be repaired here.
            verify('reopened_guard', guard, guard_value)
            verify('reopened_probe', probe, probe_value)
            return
        end

        verify('fresh_test_key', probe, nil)
        local ok, status, detail = store.submit(guard, guard_value)
        check('seed_existing_progress',ok,report(ok,status,detail))

        -- Only the failed call is synthetic. All surrounding reads, actual setters
        -- and the eventual successful upload run against this player's native slot.
        local function reject() error('injected_test_failure',0) end
        local broken = Save.open(player,{read=Save.native.read,write=reject,upload=Save.native.upload})
        ok,status,detail = broken.submit(probe, probe_value)
        check('injected_write_failure_reported',not ok and status=='write_failed',report(ok,status,detail))
        verify('failure_keeps_existing_progress',guard,guard_value)
        verify('failure_leaves_new_key_empty',probe,nil)

        -- Native setter succeeds, then an injected upload exception interrupts
        -- the operation. Reapplying the same request must reissue the upload.
        local interrupted = Save.open(player,{read=Save.native.read,write=Save.native.write,upload=reject})
        ok,status,detail = interrupted.submit(probe, probe_value)
        check('injected_upload_failure_reported',not ok and status=='upload_failed',report(ok,status,detail))
        ok,status,detail = store.submit(probe, probe_value)
        check('native_retry_requested',ok and status=='already_present',report(ok,status,detail))
        ok,status,detail = store.submit(probe, probe_value)
        check('duplicate_preserves_value',ok and status=='already_present',report(ok,status,detail))
        ok,status,detail = store.submit(probe, 'different-'..token)
        check('conflicting_value_rejected',not ok and status=='conflict',report(ok,status,detail))
        verify('retry_keeps_existing_progress',guard,guard_value)
        verify('same_session_probe',probe,probe_value)
    end

    y3.timer.wait(0.5,function()
        local ok, err = pcall(exercise)
        if not ok then
            if failed==0 then failed=1 end
            ctx.record('SAVE_ERROR','detail='..tostring(err):gsub('%s','_'))
        end
        -- Allow the native editor archive uploader to run before requesting normal exit.
        y3.timer.wait(phase=='write' and 3 or 0.2,function()
            ctx.record('SAVE_END',('phase=%s token=%s cases=%d failures=%d')
                :format(tostring(phase),tostring(token),passed+failed,failed))
            y3.player.get_by_id(1):exit_game()
        end)
    end)
end

return Check
