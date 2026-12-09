-- Exercise the real main.lua and permission gate, with harmless recorders for Y3 and game dispatch.
local map='maps/EntryMap/script/'
local run=string.rep('a',32)
local token=string.rep('b',32)
local cases=0
local function check(name,ok)
    assert(ok,name)
    cases=cases+1
    print('PASS '..name)
end

local function boot(mode,options,ticket,settings)
    settings=settings or {}
    local observation={reads=0,deletes=0,scheduled=0}
    local env=setmetatable({}, {__index=_G})
    local proxy=assert(io.open(map..'main.lua','rb'))
    local original_meta=debug.getmetatable(proxy)
    -- Replace only this userdata's metatable, never fields on the shared file metatable.
    debug.setmetatable(proxy,{__index=options,__pairs=function() error('native argument object cannot be enumerated') end})
    env.arg=proxy
    env.script_path='sandbox/?.lua'
    env.os={time=function() return 1000 end,remove=function()
        observation.deletes=observation.deletes+1
        if settings.delete_error then return nil end
        return true
    end}
    env.io={open=function(path,flags)
        if flags=='wb' then
            if settings.read_only then return end
            observation.truncated=true
            return {close=function() end}
        end
        observation.reads=observation.reads+1
        assert(flags=='rb' and path:match('%.log/'..run..'/editor%-access%-'..token..'%-p2%.txt$'))
        if settings.read_error then error('could not read test fixture') end
        if not ticket then return end
        return {read=function() return ticket end,close=function() end}
    end}
    env.GameAPI={api_get_start_mode=function() if mode=='error' then error('engine unavailable') end return mode end,
        get_client_role=function() return {get_role_id_num=function() return settings.seat or 2 end} end}
    env.y3={
        game={get_game_init_time_stamp=function() return 4321 end,is_debug_mode=function() return true end},
        player={with_local=function(f) f({get_id=function() return settings.seat or 2 end}) end},
        ctimer={wait=function() observation.scheduled=observation.scheduled+1 end},
    }
    env.log={info=function(message) observation.receipt=message end}
    local gate=assert(loadfile(map..'mifa_launch_access.lua','t',env))()
    env.require=function(name)
        if name=='y3' then return env.y3 end
        if name=='mifa_launch_access' then return gate end
        if name=='mifa_arena' then return {start=function(opts) observation.arena=opts end} end
        if name=='mifa_test_storage_check' then return {start=function(action,key) observation.storage={action,key} end} end
        error('unexpected module '..name)
    end
    local success,err=pcall(assert(loadfile(map..'main.lua','t',env)))
    observation.engine_setting=env.arg.engine_setting
    debug.setmetatable(proxy,original_meta)
    proxy:close()
    assert(success,err)
    observation.args=env.arg
    return observation
end

local function options()
    return {engine_setting='retained',lua_mifa_run=run,lua_mifa_access=token,lua_mifa_mode='scripted',
        lua_mifa_meta='storagecare',lua_mifa_storage_care='verify',lua_mifa_full_expeditions='yes',
        lua_mifa_save='write',lua_mifa_save_token='offline_fixture',lua_mifa_meta_profile='T'..run,
        lua_mifa_build='2',lua_mifa_art='yes',lua_mifa_boss='4',lua_mifa_training='yes',
        lua_mifa_expanded_spells='yes',lua_mifa_camera='developer'}
end
local function grant(rows,expires)
    local lines={'MIFA_EDITOR_V1',tostring(expires or 1100),'lua_mifa_run='..run}
    for _,line in ipairs(rows) do lines[#lines+1]=line end
    return table.concat(lines,'\n')..'\n'
end
local scoped=grant({'lua_mifa_mode=scripted'})
local storage=grant({'lua_mifa_meta=storagecare','lua_mifa_storage_care=verify'})
local function ordinary(case,obs)
    local a=obs.arena
    local filtered=obs.args
    check(case,a and a.mode=='manual' and not a.meta_test and not a.meta_profile and not a.save_phase
        and not a.save_token and not a.build_test and not a.art_test and not a.boss_test and not a.training
        and not obs.storage and not filtered.lua_mifa_full_expeditions and not filtered.lua_mifa_storage_care
        and not filtered.lua_mifa_save and not filtered.lua_mifa_save_token and not filtered.lua_mifa_meta_profile
        and not filtered.lua_mifa_build and not filtered.lua_mifa_art and not filtered.lua_mifa_boss and not filtered.lua_mifa_training
        and not filtered.lua_mifa_access and obs.engine_setting=='retained'
        and obs.receipt:find('entry=ordinary',1,true))
end
for _,mode in ipairs({2,0,'error'}) do
    local obs=boot(mode,options(),storage)
    ordinary('ordinary engine '..mode,obs)
    check('no file read in environment '..mode,obs.reads==0 and obs.arena.run_id=='4321')
end
local normal=options()
normal.lua_mifa_access=nil
normal.lua_mifa_capture='yes'
normal.lua_mifa_domain='MP_002'
local obs=boot(1,normal,storage)
check('ordinary launch ignores an external domain selector',obs.args.lua_mifa_domain==nil)
local unpublished=options()
unpublished.lua_mifa_domain='unknown'
check('unknown domain is ignored',boot(1,unpublished,nil).args.lua_mifa_domain==nil)
ordinary('ordinary editor with extra untrusted flags',obs)
check('ordinary editor presentation, expansion and room identity',obs.reads==0 and obs.arena.run_id==run
    and obs.arena.developer_camera and obs.arena.expanded_spells and obs.scheduled==1)
for _,fixture in ipairs({
    {'isolated test-save writer', {lua_mifa_save='write',lua_mifa_save_token='offline_fixture'}},
    {'two-seat build fixture', {lua_mifa_build='2'}},
    {'four-seat boss seek fixture', {lua_mifa_art='yes',lua_mifa_boss='4'}},
}) do
    local raw=fixture[2]
    raw.lua_mifa_run,raw.engine_setting=run,'retained'
    ordinary(fixture[1],boot(1,raw,nil))
end
ordinary('ticket unavailable',boot(1,options(),nil))
ordinary('ticket expired',boot(1,options(),grant({'lua_mifa_mode=scripted'},999)))
ordinary('unreasonable future expiry',boot(1,options(),grant({'lua_mifa_mode=scripted'},999999)))
ordinary('malformed ticket',boot(1,options(),'invalid\n'))
ordinary('wrong seat',boot(1,options(),storage,{seat=5}))
ordinary('read denied',boot(1,options(),storage,{read_error=true}))
ordinary('could not consume ticket',boot(1,options(),storage,{delete_error=true,read_only=true}))
local consumed=boot(1,options(),storage,{delete_error=true})
check('Y3 limited filesystem consumes via truncate',consumed.truncated and consumed.storage~=nil)
ordinary('room mismatch',boot(1,options(),(storage:gsub(run,string.rep('c',32)))))
ordinary('approved option differs from command',boot(1,options(),grant({'lua_mifa_mode=manual'})))
ordinary('duplicate conflicting field',boot(1,options(),grant({'lua_mifa_mode=scripted','lua_mifa_mode=manual'})))
local allowed=boot(1,options(),scoped)
check('only registered choices survive',allowed.arena.mode=='scripted' and not allowed.arena.meta_test
    and not allowed.arena.training and not allowed.storage and not allowed.args.lua_mifa_full_expeditions and allowed.deletes==1)
local training=boot(1,options(),grant({'lua_mifa_mode=scripted','lua_mifa_training=yes'}))
check('explicit interactive training',training.arena.mode=='scripted' and training.arena.training and not training.storage
    and not training.arena.save_phase and not training.arena.build_test and not training.arena.boss_test)
local accepted=boot(1,options(),storage)
check('approved maintenance dispatch',accepted.storage[1]=='verify' and accepted.storage[2]==run and not accepted.arena
    and not accepted.args.lua_mifa_mode and not accepted.args.lua_mifa_access and accepted.receipt:find('entry=test',1,true))
print(('MIFA_ENTRY_END cases=%d failures=0 engine=offline'):format(cases))
