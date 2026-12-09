"""Prepare only one diagnostic clone from the ready but unplayed listener-fix room."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil

here=Path(__file__).resolve().parent
base=here.parent
project=next(p for p in here.parents if (p/'header.project').exists())
def change(source,old,new):
    assert source.count(old)==1,old
    return source.replace(old,new)
def main(frozen,stage):
    src=frozen/'after'
    dest=stage/'portrait'
    assert not dest.exists()
    shutil.copytree(src,dest)
    target=dest/project.name
    scripts=target/'maps/EntryMap/script'
    module=scripts/'mifa_meta_view.lua'
    original=module.read_text(encoding='utf8')
    first='if is_portrait and unit and unit:is_exist() and ui.bound_unit~=unit then'
    begin="            require('camp_listener_native').timed('portrait_unit'"
    end='            ui.bound_unit=unit'
    assert first in original and begin in original and end in original
    left,right=original.split(first)
    inside,right=right.split(end)
    assert inside.count('change_showroom')==2
    indented='\n'.join('    '+r if r.strip() else r for r in inside.split('\n'))
    module.write_text(left+first+'''
            local model=unit:get_model()
            if model==0 or ui.bound_model~=model then'''+indented+'''                ui.bound_model=model
            end
            require('camp_listener_native').preview_ui=ui.model
'''+end+right,encoding='utf8')
    source=scripts/'mifa_resource_memory_check.lua'
    script=change(source.read_text(encoding='utf8'),"        report('finished')","""        report('finished')
        click('prepare')
        wait(24)
        local native_ui=assert(probe.preview_ui)
        local current=assert(ctx.combat.hero(1)).unit
        local model=assert(current:get_model())
        check('same_hero_model_id',model~=0 and native_ui:is_visible(),'model='..tostring(model))
        local w,h=y3.ui.get_window_width(),y3.ui.get_window_height()
        ctx.record('CAMP_PORTRAIT_REGION',('x=%g y=%g w=%g h=%g resolution_y=%g model=%s'):format(
            native_ui:get_absolute_x(),native_ui:get_absolute_y(),w,h,GameAPI.get_ui_resolution_y(),tostring(model)))
        local function picture(label)
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures','campmodel_'..ctx.run..'_'..label,1280,720)
            wait(20)
        end
        -- These captures and reference binding occur only after the 22-second ETW window and original checks.
        picture('retained')
        native_ui:set_ui_model_unit(current,false,false,false)
        native_ui:change_showroom_cposition(0,1.45,4.6)
        native_ui:set_ui_model_focus_pos(0,1.10,0)
        native_ui:change_showroom_fov(44)
        wait(24)
        picture('fresh_reference')
        native_ui:set_visible(false)
        wait(12)
        picture('hidden_reference')
        native_ui:set_visible(true)""")
    source.write_text(script,encoding='utf8')
    archive=target/'archive/archive_storage.json'
    sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    expected='dc52a86d52ddefe5f8ec7ce2c042c707a89c7c9afdd43c7b6d6a27a3772dc5d8'
    assert sha(archive)==expected
    paths=[module,source,archive,target/'Playtest.ps1',target/'playtest_assets/camp_return_heap.py']
    (here/'本房入场源SHA256.json').write_text(json.dumps({p.relative_to(target).as_posix():sha(p) for p in paths},ensure_ascii=False,indent=2),encoding='utf-8')
    for p in (module,source):shutil.copyfile(p,here/p.name)
    print(target)
if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__);cli.add_argument('frozen',type=Path);cli.add_argument('stage',type=Path)
    args=cli.parse_args();main(args.frozen,args.stage)
