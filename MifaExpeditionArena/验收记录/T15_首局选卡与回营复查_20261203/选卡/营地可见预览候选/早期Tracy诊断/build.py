"""Build the independent early profiling launcher and driver from fingerprinted ordinary sources."""
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
CAMP=HERE.parent
PROJECT=HERE.parents[4]
def source(path,sha):
    assert hashlib.sha256(path.read_bytes()).hexdigest()==sha,path
    return path.read_text('utf8')
def edit(s,old,new):
    assert s.count(old)==1,old
    return s.replace(old,new)
def write(file,s):
    (HERE/file).write_bytes(s.encode('utf8'))

ps=source(CAMP/'Playtest_含暖局和飘字分层.ps1','25e9ae6e0ac01bd0ae72728e12c85b974160114cbcbc761fb9be4dec19d4d514')
ps=edit(ps,'    [switch]$TraceAllPartyMenus,','    [switch]$TraceAllPartyMenus,\n    [switch]$TraceEarlyChoiceProfile,')
ps=edit(ps,'if ($ProfileChoiceCampPreview -and',"""if ($TraceEarlyChoiceProfile) {
    $earlyArgs = @('TraceEarlyChoiceProfile','CheckNaturalParty','Players','GameCamera','GameDir','ExpandedSpells','IndependentPartyMovement','TraceChoiceWait','TraceAllPartyMenus')
    if (!$CheckNaturalParty -or $playerCount -ne 4 -or !$GameCamera -or !$ExpandedSpells -or !$IndependentPartyMovement -or !$TraceChoiceWait -or !$TraceAllPartyMenus -or @($PSBoundParameters.Keys | Where-Object { $_ -notin $earlyArgs }).Count) { throw 'TraceEarlyChoiceProfile requires only the normal four-seat independent expanded diagnostic.' }
}
if ($ProfileChoiceCampPreview -and""")
ps=edit(ps,"'TraceAllPartyMenus','ProbeChoiceCampPreview'","'TraceAllPartyMenus','TraceEarlyChoiceProfile','ProbeChoiceCampPreview'")
ps=edit(ps,'    if ($ProfileChoiceCampPreview) { $options',"""    if ($TraceEarlyChoiceProfile) { $options += ',lua_mifa_early_tracy@yes' }
    if ($ProfileChoiceCampPreview) { $options""")
write('Playtest.ps1',ps)
natural=source(PROJECT/'maps/EntryMap/script/mifa_natural_party_check.lua','5c08efae46301ca30f7286a13939e23f0bd62b8bb9697e0ed98351a2a5550f1e')
natural=edit(natural,'    local balances={0,0,0,0}',"""    local early
    if arg.lua_mifa_early_tracy=='yes' then
        assert(not soak and arg.lua_mifa_independent_movement=='yes' and ctx.expanded_spells
            and not arg.lua_mifa_camp_card_preview and arg.lua_mifa_choice_wait=='yes')
        early=require('mifa_early_tracy_check').new(ctx)
    end
    local balances={0,0,0,0}""")
natural=edit(natural,'        require(\'mifa_expedition_check\').survey(ctx,wait_and_sample,check,true,pilot)',"""        if early then
            pilot.done=function()
                early.poll()
                return early.finished() and not ctx.growth.paused()
            end
        end
        require('mifa_expedition_check').survey(ctx,wait_and_sample,check,true,pilot)
        if early then
            check('captured_ordinary_menus',early.finished() and ctx.growth.state().level>=2
                and not ctx.growth.paused() and ctx.training.phase()=='battle','source=earned_menus')
            return
        end""")
natural=edit(natural,".start(ctx,'NATURAL',soak and 3000 or 950,function",".start(ctx,early and 'EARLY_TRACY' or 'NATURAL',early and 320 or soak and 3000 or 950,function")
natural=edit(natural,'            wait(120)\n            play_round','            wait(120)\n            if early then early.prepare(wait) end\n            play_round')
natural=edit(natural,"        if kind=='NATURAL_END' and stop_counters then","""        if early and (kind=='CHOICE_OPEN' or kind=='CHOICE_CLOSE' or kind=='PACE_CHOICE') then early.anchor(kind) end
        if (kind=='NATURAL_END' or kind=='EARLY_TRACY_END') and stop_counters then""")
write('mifa_natural_party_check.lua',natural)
sup=source(PROJECT/'playtest_assets/run_check.py','862bc8888e84a519920df5cd8ed63ea9c79777267cc37d6377e385966e5aa9af')
sup=edit(sup,'    event = SUITES[args.suite][0].encode()',"""    event = b'EARLY_TRACY_END' if getattr(args,'early_tracy',False) else SUITES[args.suite][0].encode()""")
sup=edit(sup,"                start_receipt = {'source':","""                args.early_tracy='lua_mifa_early_tracy@yes' in observed
                if args.early_tracy:
                    assert args.suite=='naturalparty' and args.players==4 and args.trace_all_party_menus and not args.party_soak
                    assert {'lua_mifa_independent_movement@yes','lua_mifa_choice_wait@yes','lua_mifa_expanded_spells@yes'}<=set(observed)
                    assert not any(x.startswith('lua_mifa_camp_card_') or x=='lua_mifa_capture@yes' for x in observed)
                start_receipt = {'source':""")
sup=edit(sup,'    elif args.suite == "naturalparty" and passed:',"""    elif args.suite == "naturalparty" and passed and getattr(args,'early_tracy',False):
        from verify_early_tracy import check as check_early
        check_early(args.log_dir)
    elif args.suite == "naturalparty" and passed:""")
write('run_check.py',sup)
receipts={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in HERE.iterdir() if p.suffix in ('.ps1','.py','.lua')}
(HERE/'源清单.json').write_text(json.dumps(receipts,indent=2),encoding='utf8')
