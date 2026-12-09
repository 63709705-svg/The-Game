-- Editor-only maintenance for previously archived test expeditions. Normal matches never load this file.
local M={}
local json=require 'y3.tools.json'
local function keys(t)
    local result={}
    for k in pairs(t) do result[#result+1]=k end
    table.sort(result)
    return result
end
local function equal(a,b)
    for k,v in pairs(a) do if b[k]~=v then return false end end
    for k,v in pairs(b) do if a[k]~=v then return false end end
    return true
end
local function digest(t)
    local h=2166136261
    for _,k in ipairs(keys(t)) do
        local v=t[k]
        local item=#k..':'..k..#v..':'..v
        for i=1,#item do h=((h~item:byte(i))*16777619)&0xffffffff end
    end
    return ('%08x'):format(h)
end
local function matches(k,runs)
    if type(k)~='string' then return false end
    local base=k:gsub('^C[AB][1-9]%d*K','')
    for _,r in ipairs(runs) do
        local root='A33NT'..r
        if base==root..'H' or base:match('^'..root..'M'..r..'Zdr[1-9]%d*$') then return true end
    end
    return false
end
function M.start(mode,run)
    assert(#run==32 and run:match('^[a-f0-9]+$'))
    assert(mode=='backup' or mode=='reclaim' or mode=='verify' or mode=='restore')
    local function record(tag,details)
        log.info(('[MIFA] client=1 event=STORAGECARE_%s %s run=%s'):format(tag,details,run))
    end
    y3.ctimer.wait(2,function()
        local ok,why=pcall(function()
            local player=y3.player.get_by_id(1)
            local file=assert(io.open(script_path:match('^(.-)%?')..'/.log/'..run..'/test_profile_plan.json','rb'))
            local raw=file:read('a');file:close()
            local plan=json.decode(raw)
            assert(plan.version==1 and plan.slot==2 and plan.seat==1 and #plan.runs>0)
            for _,r in ipairs(plan.runs) do assert(type(r)=='string' and #r==32 and r:match('^[0-9a-f]+$') and r~=run) end
            local names=keys(plan.fields)
            assert(#names>0 and #names+plan.foreign_count<=500)
            for _,k in ipairs(names) do assert(matches(k,plan.runs) and type(plan.fields[k])=='string') end
            local slot=y3.save_data.load_table(player,2,true)
            local function snapshot()
                local selected,others={},{}
                for k,v in pairs(slot) do
                    assert(type(k)=='string' and type(v)=='string','unexpected_slot_type')
                    if matches(k,plan.runs) then
                        assert(plan.fields[k]~=nil and v==plan.fields[k],'unbacked_or_changed_test_field')
                        selected[k]=v
                    else others[k]=v end
                end
                assert(#keys(others)==plan.foreign_count and digest(others)==plan.foreign_digest,'foreign_fields_changed')
                return selected,others
            end
            local before,foreign=snapshot()
            local function check(expected,phase)
                local selected,untouched=snapshot()
                assert(equal(untouched,foreign) and equal(selected,expected),'native_readback_'..phase)
                record('SNAPSHOT',('phase=%s target=%d foreign=%d foreign_hash=%s'):format(phase,#keys(selected),plan.foreign_count,plan.foreign_digest))
            end
            if mode=='backup' then
                check(plan.fields,'backup')
                for _,k in ipairs(names) do
                    local bytes=slot[k]:gsub('.',function(c) return ('%02x'):format(c:byte()) end)
                    record('FIELD','key='..k..' value='..bytes)
                end
            elseif mode=='verify' then check({},'cold_read')
            else
                if mode=='reclaim' then check(plan.fields,'before') end
                local worked,err=pcall(function()
                    if mode=='reclaim' then
                        -- Exercise restoration using the persisted backup before reclaiming any batch.
                        local probe=names[1]
                        slot[probe]=nil;assert(slot[probe]==nil,'restore_probe_remove')
                        slot[probe]=plan.fields[probe]
                        check(plan.fields,'restored_probe')
                        for _,k in ipairs(names) do
                            assert(slot[k]==plan.fields[k],'changed_during_reclaim')
                            slot[k]=nil
                            assert(slot[k]==nil,'remove_not_acknowledged')
                        end
                        check({},'reclaimed')
                    else
                        for _,k in ipairs(names) do
                            assert(slot[k]==nil or slot[k]==plan.fields[k],'changed_during_restore')
                            if slot[k]==nil then slot[k]=plan.fields[k] end
                        end
                        check(plan.fields,'restored')
                    end
                    player:upload_save_data()
                    check(mode=='restore' and plan.fields or {},'uploaded')
                end)
                if not worked then
                    -- Roll back only the original allowlist and never overwrite a concurrent non-matching value.
                    for _,k in ipairs(names) do
                        local current=slot[k]
                        assert(current==nil or current==plan.fields[k],'rollback_conflict')
                        if current~=before[k] then slot[k]=before[k] end
                    end
                    player:upload_save_data(); check(before,'rolled_back')
                    error(err)
                end
            end
        end)
        if not ok then record('ERROR','message='..tostring(why):gsub('%s+','_')) end
        y3.ctimer.wait(2,function()
            record('END',('mode=%s failures=%d'):format(mode,ok and 0 or 1))
            y3.ctimer.wait(.2,function() y3.player.with_local(function(p) p:exit_game() end) end)
        end)
    end)
end
return M
