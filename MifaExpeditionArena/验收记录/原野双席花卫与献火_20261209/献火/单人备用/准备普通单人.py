"""Prepare independent ordinary 1-seat project, with only fixture input and native screenshot plumbing."""
from pathlib import Path
import sys
import shutil
import argparse
HERE=Path(__file__).resolve().parent
PROJECT=next(p for p in HERE.parents if (p/'header.project').is_file())
sys.path.insert(0,str(PROJECT/'playtest_assets'))
from prepare_capacity_project import prepare


def edits(path,changes):
    s=path.read_text('utf-8-sig')
    for a,b in changes:
        if s.count(a)!=1:
            raise ValueError(f'{path}: need exactly one {a}')
        s=s.replace(a,b)
    path.write_text(s,encoding='utf-8-sig' if path.suffix=='.ps1' else 'utf-8')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--near-window',action='store_true',help='revisit visuals after an independently recorded natural opening')
    p.add_argument('--deadline',action='store_true',help='open two event windows and land actual projectiles exactly at tick 9200')
    flags=p.parse_args()
    room=prepare(empty=True)
    lua=room/'maps/EntryMap/script'
    runner=room/'playtest_assets/run_check.py'
    edits(room/'Playtest.ps1',[("@('CheckOrdinaryEntry','Solo','Players','GameCamera','GameDir')",
        "@('CheckOrdinaryEntry','Solo','Players','GameCamera','GameDir','Capture')")])
    edits(runner,[('"ordinaryentry": ("READY", "arena", "")','"ordinaryentry": ("FIRESOLO_END", "firesolo", "p1_open p1_rim p1_awards p1_restart")'),
        ('"ordinaryentry": 90','"ordinaryentry": 800')])
    # Keep ordinary account, curve, clock and runtime flags. Expose only the private native UI button activators.
    edits(lua/'mifa_training_view.lua',[("function api.test_native_click(action)\n        if not ctx.test then return false end",
        "function api.test_native_click(action)")])
    edits(lua/'mifa_meta_view.lua',[("function api.test_native(viewer,action)\n        if not ctx.test or not ui or not ui.visible then return false end",
        "function api.test_native(viewer,action)\n        if not ui or not ui.visible then return false end")])
    edits(lua/'mifa_choice_view.lua',[("function api.test_native_click(index)\n        if ctx.test~=true then return false,'disabled' end",
        "function api.test_native_click(index)")])
    edits(lua/'mifa_arena.lua',[("y3.timer.loop(1/HZ, game_step)","""y3.timer.loop(1/HZ, game_step)
        assert(not scenario_test and managed_round and account_enabled and #Arena.get_player_ids()==1)
        require('mifa_firerite_solo_check').start{
            run=run_id,expected_players=1,roster=Arena.get_player_ids,round=input_context.round,tick=input_context.tick,
            record=record,point=point,rite=fire_rite,growth=growth,combat=combat,enemies=enemies,training=training,
            choice_view=choice_view,seal_view=seal_view,round_view=round_view,
        }""")])
    shutil.copy2(HERE/'mifa_firerite_solo_check.lua',lua)
    if flags.near_window or flags.deadline:
        edits(runner,[('p1_open p1_rim p1_awards p1_restart','p1_open p1_far p1_rim p1_awards p1_after p1_restart')])
        edits(lua/'mifa_arena.lua',[('expected_players=1,roster=Arena.get_player_ids,round=input_context.round,tick=input_context.tick,',
            """expected_players=1,roster=Arena.get_player_ids,round=input_context.round,tick=input_context.tick,
            near_window=function()
                assert(round==1 and tick<120 and training.phase()=='battle' and fire_rite.state().phase=='waiting')
                record('RITE_SOLO_FIXTURE_SEEK',('from=%d to=7990'):format(tick))
                tick=7990
            end,""")])
    if flags.deadline:
        edits(lua/'mifa_arena.lua',[
            ('near_window=function()','deadline_probe=true,near_window=function()'),
            ("assert(round==1 and tick<120 and training.phase()=='battle' and fire_rite.state().phase=='waiting')",
             "assert((round==1 or round==2) and tick<120 and training.phase()=='battle' and fire_rite.state().phase=='waiting')")])
        edits(runner,[('p1_open p1_far p1_rim p1_awards p1_after p1_restart','p1_open p1_far p1_rim p1_awards p1_after p1_restart p1_timeout')])
    print(room)


if __name__=='__main__':
    main()
