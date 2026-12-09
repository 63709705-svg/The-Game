"""Build the standalone first-return room without changing the gameplay project or the account fixture."""
import hashlib
import json
import os
import re
import shutil
import stat
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[3]
STAGE=PROJECT.parent/'.mifa_broadcast_camp_20261203'
SKIP={'验收记录','.git','.log','__pycache__','lock'}
SRC=Path('maps/EntryMap/script')
BOUND=Path('playtest_assets/camp_broadcast_supervisor.py')
RUN=Path('playtest_assets/run_check.py')
SYNC=SRC/'y3/util/sync.lua'
CHECK=SRC/'mifa_natural_party_check.lua'
MANIFEST=HERE/'隔离单局输入指纹.json'


def digest(f):
    with f.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def fingerprint(root):
    found={}
    for current, dirs, files in os.walk(root):
        dirs[:]=[d for d in dirs if d not in SKIP]
        for name in dirs+files:
            p=Path(current)/name
            if p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:raise ValueError(str(p))
        for name in files:
            if name.endswith(('.pyc','.pyo')):continue
            p=Path(current)/name
            found[p.relative_to(root).as_posix()]=digest(p)
    return found


def swapped(data,a,b):
    if data.count(a)!=1:raise ValueError(f'Anchor count {data.count(a)}: {a[:80]}')
    return data.replace(a,b)


def generated(path):
    data=(PROJECT/path).read_text(encoding='utf8')
    if path==SYNC:
        a='local function broadcast_with_log(tag, data)\n    broadcast_lua_msg(tag, data)'
        b="""-- Local P1 observer, enabled only between settlement confirmation and the ordinary single-round verdict.
local return_broadcast_rows
local return_broadcast_count=0
function M.begin_return_broadcast_observation()
    assert(not return_broadcast_rows)
    return_broadcast_rows={}
    return_broadcast_count=0
end
function M.end_return_broadcast_observation()
    local rows,total=return_broadcast_rows,return_broadcast_count
    return_broadcast_rows=nil
    return rows,total
end
local function broadcast_with_log(tag, data)
    if return_broadcast_rows then
        local start=python.debug_ns_timestamp()
        broadcast_lua_msg(tag, data)
        local finish=python.debug_ns_timestamp()
        return_broadcast_count=return_broadcast_count+1
        if return_broadcast_count<=512 then
            return_broadcast_rows[return_broadcast_count]={tag=tag,bytes=#data,start=start,finish=finish}
        end
    else
        broadcast_lua_msg(tag, data)
    end"""
        return swapped(data,a,b)
    if path==CHECK:
        a="    return function(kind,detail)\n        if kind=='NATURAL_END' and stop_counters"
        b="""    return function(kind,detail)
        if kind=='TRAINING_PHASE' and ctx.round()==1 and ctx.training.phase()=='confirm' then
            y3.player.with_local(function(p)
                if p:get_id()==1 then y3.sync.begin_return_broadcast_observation() end
            end)
        elseif kind=='NATURAL_CASE' and detail:match('^name=account_readback%s') or kind=='NATURAL_END' then
            y3.player.with_local(function(p)
                if p:get_id()~=1 then return end
                local rows,total=y3.sync.end_return_broadcast_observation()
                if not rows then return end
                for index,row in ipairs(rows) do
                    ctx.record('BROADCAST_RETURN_ROW',('index=%d tag=%s bytes=%d start_ns=%s end_ns=%s')
                        :format(index,row.tag,row.bytes,tostring(row.start),tostring(row.finish)))
                end
                stamp('BROADCAST_RETURN_SUM',('count=%d kept=%d'):format(total,#rows))
            end)
        end
        if kind=='NATURAL_END' and stop_counters"""
        return swapped(data,a,b)
    if path==RUN:
        data=swapped(data,'from overlap_performance import PartyTrace','from camp_broadcast_supervisor import BoundParty as PartyTrace')
        data=swapped(data,'if args.suite == \x27naturalparty\x27 and (args.party_soak or args.trace_all_party_menus or args.trace_choice_level17 or\n                    any(\x27lua_mifa_choice_stacks@yes\x27 in opt.split(\x27,\x27) for opt in command)):','if args.suite == \x27naturalparty\x27:')
        data=swapped(data,'            heap_context = nullcontext()\n            if args.party_boss_heap:',"""            if args.suite!='naturalparty' or args.players!=4 or args.party_soak or args.party_boss_heap or args.natural_heap_window:
                raise ValueError('Isolated supervisor requires the original single-round naturalparty suite')
            from camp_broadcast_supervisor import FirstReturnHeap
            heap_context = FirstReturnHeap(job, performance, args.exe)
            if args.party_boss_heap:""")
        return swapped(data,'        from natural_party_performance import analyze\n        analyze(args.log_dir, args.log_dir / "performance", require_clean_exits=True)',
            '        from camp_broadcast_supervisor import verify_round\n        verify_round(args.log_dir, args.log_dir / "performance")')
    raise ValueError(path)


def prepare():
    assert not STAGE.exists() and not MANIFEST.exists()
    assert STAGE.parent==PROJECT.parent and STAGE!=PROJECT
    before=fingerprint(PROJECT)
    ignore=lambda folder,entries:{e for e in entries if e in SKIP or e.endswith(('.pyc','.pyo'))}
    shutil.copytree(PROJECT,STAGE,copy_function=shutil.copy2,ignore=ignore)
    assert fingerprint(STAGE)==before
    for rel in before:
        assert not (PROJECT/rel).samefile(STAGE/rel)
    for path in [SYNC,CHECK,RUN]:
        (STAGE/path).write_text(generated(path),encoding='utf8')
    assert not (STAGE/BOUND).exists()
    shutil.copyfile(HERE/BOUND.name,STAGE/BOUND)
    (STAGE/'lock').mkdir(exist_ok=True)
    (STAGE/SRC/'.log').mkdir()
    after=fingerprint(STAGE)
    assert set(k for k in after if before.get(k)!=after[k])=={p.as_posix() for p in (SYNC,CHECK,RUN,BOUND)}
    assert before==fingerprint(PROJECT)
    original_inputs={k:before[k] for k in (RUN.as_posix(),CHECK.as_posix(),SYNC.as_posix(),'Playtest.ps1',
        'maps/EntryMap/script/mifa_native_scenario.lua','maps/EntryMap/script/mifa_meta_view.lua','header.project')}
    receipt=dict(stage=str(STAGE),source=str(PROJECT),source_untouched=original_inputs,all_original_physical_files=len(before),
        changed_in_stage={k:after[k] for k in after if before.get(k)!=after[k]},stage_default_options=
        ['-CheckNaturalParty','-Players','4','-GameCamera','-IndependentPartyMovement','-ExpandedSpells','-TraceChoiceWait'],
        unmodified_copied_archive=before['archive/archive_storage.json'],independent_archive=True,
        capture='Only the supervisor-bound fresh P1 Windows heap, allocation and expansion stacks. No display, CPU or all-host ETW sessions.',
        completion='Original NATURAL_END verdict, per-seat native return and four natural exit codes')
    MANIFEST.write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(STAGE,receipt['all_original_physical_files'])


if __name__=='__main__':prepare()
