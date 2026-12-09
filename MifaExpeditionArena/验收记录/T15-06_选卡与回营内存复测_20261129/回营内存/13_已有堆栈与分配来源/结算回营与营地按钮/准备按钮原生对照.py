"""Stage two independent copies from one unchanged real archive. Run the two native rooms serially."""
import hashlib
import json
import shutil
import uuid
from pathlib import Path

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def substitute(path,old,new):
    text=path.read_text(encoding='utf-8')
    assert text.count(old)==1,(path,old)
    path.write_text(text.replace(old,new),encoding='utf-8')

def install_timing(here,target):
    scripts=target/'maps/EntryMap/script'
    probe="require('camp_listener_native').timed"
    substitute(scripts/'mifa_meta_view.lua',"ui.model:set_ui_model_unit(unit,false,false,false)",
               f"{probe}('portrait_unit',ui.model.set_ui_model_unit,ui.model,unit,false,false,false)")
    substitute(scripts/'mifa_arena.lua',"y3.unit.create_unit(player, hero_key, point(spawn.x, lane), 0)",
               f"{probe}('create_hero',y3.unit.create_unit,player,hero_key,point(spawn.x, lane),0)")
    substitute(scripts/'mifa_arena.lua',"camera.bind({id=slot.id,player=slot.player,unit=unit})",
               f"{probe}('camera_bind',camera.bind,{{id=slot.id,player=slot.player,unit=unit}})")
    substitute(scripts/'mifa_account_session.lua',"ok,code,p=s.store.load()",
               f"ok,code,p={probe}('read_archive',s.store.load)")
    shutil.copyfile(here/'camp_return_heap.py',target/'playtest_assets/camp_return_heap.py')
    substitute(target/'playtest_assets/run_check.py','from solo_heap_trace import BoundHeap',
               'from camp_return_heap import ReturnHeap as BoundHeap')
def main():
    here=Path(__file__).resolve().parent
    project=next(p for p in here.parents if (p/'header.project').exists())
    workspace=project.parent
    scratch=workspace/('.mifa_camp_listeners_'+uuid.uuid4().hex[:10])
    scratch.mkdir()
    old=scratch/'before'/project.name
    new=scratch/'after'/project.name
    frozen=here/'修改前/mifa_meta_view.lua'
    fixed=project/'maps/EntryMap/script/mifa_meta_view.lua'
    assert sha(frozen)!=sha(fixed)
    ignores=shutil.ignore_patterns('验收记录','.log','__pycache__','.git','*.pyc')
    shutil.copytree(project,old,ignore=ignores)
    shutil.copytree(old,new)
    archive=Path('archive/archive_storage.json')
    original=sha(project/archive)
    for target,module in ((old,frozen),(new,fixed)):
        assert sha(target/archive)==original
        scripts=target/'maps/EntryMap/script'
        source=module.read_text(encoding='utf-8')
        old_call="b:add_local_event('左键-点击',function(p)"
        new_call="require('camp_listener_native').bind(b,action,function(p)"
        assert source.count(old_call)==1
        (scripts/'mifa_meta_view.lua').write_text(source.replace(old_call,new_call),encoding='utf-8')
        shutil.copyfile(here/'camp_listener_native.lua',scripts/'camp_listener_native.lua')
        shutil.copyfile(here/'camp_listener_scenario.lua',scripts/'mifa_resource_memory_check.lua')
        install_timing(here,target)
        shutil.copytree(workspace/'tools/python',target.parent/'tools/python',ignore=ignores)
    receipt={'stage':str(scratch),'production_archive_sha256':original,'cases':{}}
    for label,target,mod in (('before',old,frozen),('after',new,fixed)):
        entry={'archive_sha256':sha(target/archive),'source_module_sha256':sha(mod)}
        for path in ('maps/EntryMap/script/mifa_meta_view.lua','maps/EntryMap/script/mifa_arena.lua',
                'maps/EntryMap/script/mifa_account_session.lua','maps/EntryMap/script/camp_listener_native.lua',
                'maps/EntryMap/script/mifa_resource_memory_check.lua','playtest_assets/run_check.py','playtest_assets/camp_return_heap.py'):
            entry[path]=sha(target/path)
        receipt['cases'][label]=entry
    (scratch/'staged.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    print(scratch)

if __name__=='__main__':main()
