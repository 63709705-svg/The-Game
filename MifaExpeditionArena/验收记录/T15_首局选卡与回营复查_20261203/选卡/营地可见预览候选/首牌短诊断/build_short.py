"""Build isolated short-diagnostic variants. Ordinary natural, soak, and crossed timing rooms keep their gates."""
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
CAMP=HERE.parent
PROJECT=HERE.parents[4]


def load(p,sha):
    assert hashlib.sha256(p.read_bytes()).hexdigest()==sha,(p,sha)
    return p.read_text(encoding='utf8')


def once(s,a,b):
    assert s.count(a)==1,a
    return s.replace(a,b)


def emit(name,s):
    (HERE/name).write_bytes(s.encode('utf8'))


ps=load(CAMP/'Playtest_含暖局和飘字分层.ps1','25e9ae6e0ac01bd0ae72728e12c85b974160114cbcbc761fb9be4dec19d4d514')
ps=once(ps,'    [switch]$ProfileChoiceCampPreview,','    [switch]$ProfileChoiceCampPreview,\n    [switch]$FirstChoiceProfileOnly,')
ps=once(ps,'if ($CaptureChoiceCampPreview -and !$ProbeChoiceCampPreview)',
        "if ($FirstChoiceProfileOnly -and !$ProfileChoiceCampPreview) { throw 'FirstChoiceProfileOnly requires the profiled preview screenshot room.' }\nif ($CaptureChoiceCampPreview -and !$ProbeChoiceCampPreview)")
assert ps.count("'ProfileChoiceCampPreview',")==2
ps=ps.replace("'ProfileChoiceCampPreview',","'ProfileChoiceCampPreview','FirstChoiceProfileOnly',")
ps=once(ps,"    if ($ProfileChoiceCampPreview) { $options += ',lua_mifa_camp_card_tracy@yes' }",
        "    if ($ProfileChoiceCampPreview) { $options += ',lua_mifa_camp_card_tracy@yes' }\n    if ($FirstChoiceProfileOnly) { $options += ',lua_mifa_camp_profile_short@yes' }")
emit('Playtest.ps1',ps)

view=load(CAMP/'mifa_choice_camp_preview.lua','a75dcd3ee78d9345d579fe4537afd9101d7d1f22b8c7ba3f17d02c97e61b9eb6')
view=once(view,'local HOLD_TICKS=16',"local SHORT=arg.lua_mifa_camp_profile_short=='yes'\nlocal HOLD_TICKS=SHORT and 64 or 16")
view=once(view,'            if age==8 then','            if age==(SHORT and 16 or 8) then')
view=once(view,"            profile_mark(enabled and 'enable_return' or 'disable_return',","            profile_mark(enabled and 'enable_return' or 'disable_return',")
view=once(view,"                ('pcall_ok=%d return_type=%s result=%s'):format(ok and 1 or 0,type(value),result))",
        "                ('pcall_ok=%d return_type=%s result=%s'):format(ok and 1 or 0,type(value),result))\n            return ok and value~=false")
start=view.index('        y3.ltimer.wait(8,function()')
end=view.index('        invoke(true)',start)+len('        invoke(true)')
view=view[:start]+"""        local enabled=invoke(true)
        local function qpc() return assert(tonumber(tostring(python.debug_ns_timestamp()))) end
        local deadline=qpc()+8000000000
        local function close_when_due()
            local remaining=(deadline-qpc())/1000000000
            if remaining>0 then y3.ltimer.wait(math.min(1,math.max(.05,remaining)),close_when_due);return end
            profile_mark('stop')
            local closed=invoke(false)
            if SHORT then y3.sync.send('mifa_camp_profile_closed',{run=arg.lua_mifa_run,ok=enabled and closed}) end
        end
        y3.ltimer.wait(1,close_when_due)"""+view[end:]
emit('mifa_choice_camp_preview.lua',view)

natural=load(PROJECT/'maps/EntryMap/script/mifa_natural_party_check.lua','5c08efae46301ca30f7286a13939e23f0bd62b8bb9697e0ed98351a2a5550f1e')
natural=once(natural,'    local balances={0,0,0,0}',"""    local short=arg.lua_mifa_camp_profile_short=='yes'
    local profile_closed=false
    if short then
        assert(not soak and arg.lua_mifa_camp_card_preview_capture=='yes' and arg.lua_mifa_camp_card_tracy=='yes')
        y3.sync.onSync('mifa_camp_profile_closed',function(data,source)
            if source:get_id()==1 and type(data)=='table' and data.run==ctx.run then
                assert(data.ok,'public profiler toggles did not complete successfully')
                profile_closed=true
            end
        end)
    end
    local balances={0,0,0,0}""")
natural=once(natural,"        require('mifa_expedition_check').survey(ctx,wait_and_sample,check,true,pilot)", """        if short then
            pilot.done=function() return profile_closed and ctx.growth.state().level>=2 and not ctx.growth.paused() end
        end
        require('mifa_expedition_check').survey(ctx,wait_and_sample,check,true,pilot)
        if short then
            check('first_reward_and_profile_closed',profile_closed and ctx.growth.state().level>=2
                and not ctx.growth.paused() and ctx.training.phase()=='battle','source=earned_real_menu')
            stamp('CAMP_PROFILE_SHORT_BOUNDARY','profile_closed=1 battle=1')
            return
        end""")
natural=once(natural,".start(ctx,'NATURAL',soak and 3000 or 950,function", ".start(ctx,short and 'CAMP_PROFILE_SHORT' or 'NATURAL',short and 110 or soak and 3000 or 950,function")
natural=once(natural,'            wait(120)\n            play_round','            wait(short and 240 or 120)\n            play_round')
natural=once(natural,"if kind=='NATURAL_END' and stop_counters then","if (kind=='NATURAL_END' or kind=='CAMP_PROFILE_SHORT_END') and stop_counters then")
emit('mifa_natural_party_check.lua',natural)

supervisor=load(PROJECT/'playtest_assets/run_check.py','862bc8888e84a519920df5cd8ed63ea9c79777267cc37d6377e385966e5aa9af')
supervisor=once(supervisor,'    event = SUITES[args.suite][0].encode()',"""    event = b'CAMP_PROFILE_SHORT_END' if getattr(args,'first_choice_profile',False) else SUITES[args.suite][0].encode()""")
supervisor=once(supervisor,"                start_receipt = {'source':", """                args.first_choice_profile='lua_mifa_camp_profile_short@yes' in observed
                if args.first_choice_profile:
                    assert args.trace_all_party_menus and not args.party_soak and {'lua_mifa_camp_card_preview_capture@yes','lua_mifa_camp_card_tracy@yes','lua_mifa_choice_wait@yes'}<=set(observed)
                    assert len([p for p in observed if p in ('lua_mifa_camp_card_preview@odd','lua_mifa_camp_card_preview@even')])==1
                start_receipt = {'source':""")
supervisor=once(supervisor,'    elif args.suite == "naturalparty" and passed:',"""    elif args.suite == "naturalparty" and passed and getattr(args,'first_choice_profile',False):
        from verify_camp_profile_short import check as check_short
        check_short(args.log_dir,Path(args.exe))
    elif args.suite == "naturalparty" and passed:""")
emit('run_check.py',supervisor)
checks={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in HERE.iterdir() if p.suffix in ('.ps1','.py','.lua')}
(HERE/'短房候选指纹.json').write_text(json.dumps(checks,indent=2),encoding='utf8')
