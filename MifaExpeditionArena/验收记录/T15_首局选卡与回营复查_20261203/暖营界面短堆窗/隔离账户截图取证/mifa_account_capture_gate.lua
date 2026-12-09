-- Used only by the account acceptance scripts in this isolated project.
local Gate={}
local json=require 'y3.tools.json'
function Gate.new(ctx,wait)
    if arg.lua_mifa_capture~='yes' then return function() end end
    assert(ctx.expected_players==1 and #ctx.run==32 and ctx.run:match('^%x+$'))
    local folder=assert(script_path:match('^(.-)%?'))..'/.log/'..ctx.run..'/'
    local function clock() return assert(tonumber(tostring(python.debug_ns_timestamp()))) end
    local function read(path)
        local file=io.open(path,'rb')
        if not file then return end
        local data=file:read('a')
        file:close()
        return data
    end
    local function state()
        local phase=ctx.training.phase()
        local meta=ctx.round_view.inspect().meta
        local menu=phase=='battle' and ctx.growth.choice_state(1)
        return table.concat({tostring(ctx.round()),phase,meta and meta.tab or '-',meta and meta.status or '-',
            menu and menu.active and tostring(menu.reward_id) or '-'},'/')
    end
    local function hold(ns,expected)
        local until_ns=clock()+ns
        repeat
            wait(1)
            assert(state()==expected,'account screenshot state changed during hold: '..expected)
        until clock()>=until_ns
    end
    return function(label)
        assert(label:match('^[a-z_]+$'))
        local prefix=folder..'account_shot_'..label
        local stem='account_'..ctx.run..'_'..label
        local expected=state()
        hold(1200000000,expected)
        local attempt=0
        local deadline=clock()+30000000000
        while clock()<deadline do
            assert(state()==expected,'account screenshot state changed: '..expected)
            local proof=read(prefix..'.verified')
            if proof then
                local info=json.decode(proof)
                local suffix=info.attempt==1 and '' or '_attempt'..info.attempt
                assert(info.run==ctx.run and info.label==label and info.png==stem..suffix..'.png' and
                    info.attempt>=1 and info.attempt<=attempt and #info.sha256==64 and info.bytes>0 and info.catchup_overlay==false)
                ctx.record('ACCOUNT_CAPTURE_VERIFIED',('label=%s request=%d file=%s bytes=%d sha256=%s state=%s')
                    :format(label,info.attempt,info.png,info.bytes,info.sha256,expected))
                hold(800000000,expected)
                return
            end
            if attempt==0 or read(prefix..'.'..attempt..'.retry') then
                attempt=attempt+1
                local file=attempt==1 and stem or stem..'_attempt'..attempt
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',file,1280,720)
                local flag=assert(io.open(prefix..'.'..attempt..'.asked','wb'))
                assert(flag:write(file..'\n'))
                assert(flag:close())
                ctx.record('ACCOUNT_CAPTURE_REQUEST',('label=%s attempt=%d file=%s state=%s')
                    :format(label,attempt,file..'.png',expected))
            end
            wait(1)
        end
        error('native account PNG not verified: '..label..' requests='..attempt)
    end
end
return Gate
