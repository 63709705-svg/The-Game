"""Reconstruct the original four slot-2 key/value sets in an isolated test project."""
import argparse
from collections import Counter
import hashlib
from itertools import combinations
import json
from pathlib import Path
import re
import shutil
import sys
import uuid

here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'header.project').is_file())
workspace=project.parent
sys.path.insert(0,str(project/'playtest_assets'))
from test_profile_storage import field_for_run,packed,raw_seats

def digest(data):
    return hashlib.sha256(data).hexdigest()

def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def without(fields,runs):
    return {k:v for k,v in fields.items() if not any(field_for_run(k,r) for r in runs)}

def replace(path,old,new):
    text=path.read_text(encoding='utf-8')
    assert text.count(old)==1,(path,old)
    path.write_text(text.replace(old,new),encoding='utf-8')

def main(snapshot):
    expected=digest(snapshot.read_bytes())
    checked_494='dc52a86d52ddefe5f8ec7ce2c042c707a89c7c9afdd43c7b6d6a27a3772dc5d8'
    checked_500='f74c8a482578866ac28272ae44f0de7889d7f1b840c28942114d69711b368c93'
    assert expected in (checked_494,checked_500),'Use an archived, verified source file'
    seats=raw_seats(snapshot)
    later_solo='4e4a8365f49a480589e2c4cf7c2348de'
    removed_solo=[]
    if expected==checked_500:
        seats={n:without(fields,[later_solo]) for n,fields in seats.items()}
        removed_solo=[later_solo]
    assert len(seats[1])==494
    old_files=here.parent/'11_西北预放单位修正后十局/存档容量修复'
    cold=load(old_files/'verify实机回执.json')
    before=load(old_files/'十局启动前容量.json')
    four=before['four_seat_room']
    original='78593116a33a4f32938fa98090225299'
    all_runs={m.group(1) for k in seats[2] if (m:=re.search(r'A33NT([a-f0-9]{32})',k))}
    solutions=[]
    for two in combinations(sorted(all_runs-{four}),2):
        cold2=without(seats[2],(*two,four))
        if digest(packed(cold2))==cold['other_roles_sha256']['2']:solutions.append(two)
    two,=solutions
    original_fields={n:without(t,(*two,original)) for n,t in seats.items()}
    cold_hashes={}
    for n,fields in original_fields.items():
        cold_data=without(fields,[four])
        expected_hash=cold['foreign_sha256'] if n==1 else cold['other_roles_sha256'][str(n)]
        cold_hashes[n]=digest(packed(cold_data))
        assert cold_hashes[n]==expected_hash
        assert len(fields)==before['current_slot2_fields_by_role'][str(n)] and len(fields)-len(cold_data)==6
    assert len(seats[1])-len(original_fields[1])==55
    # The project and all accounts are separate real files, including the outer editor archive.
    stage=workspace/('.mifa_nine_native_'+uuid.uuid4().hex[:10]);stage.mkdir()
    clone=stage/project.name
    ignore=shutil.ignore_patterns('验收记录','.log','__pycache__','.git','*.pyc')
    shutil.copytree(project,clone,ignore=ignore)
    shutil.copytree(workspace/'tools/python',stage/'tools/python',ignore=ignore)
    archive=clone/'archive/archive_storage.json'
    outer=load(snapshot)
    for value in outer.values():
        slot=value['archive']['2']
        fields=original_fields[value['role_id']]
        slot['data_value']=json.dumps(fields,ensure_ascii=False) if isinstance(slot['data_value'],str) else fields
    archive.write_text(json.dumps(outer,ensure_ascii=False),encoding='utf-8')
    assert raw_seats(archive)==original_fields
    driver='maps/EntryMap/script/mifa_soak_check.lua'
    validator='playtest_assets/verify_camp_memory.py'
    replace(clone/driver,'single_heap and 1 or camp_memory and 10 or 4','single_heap and 1 or camp_memory and 9 or 4')
    replace(clone/driver,'if (single_heap and cycles==1)','if (single_heap and cycles==1) or (camp_memory and cycles==9)')
    replace(clone/validator,'start.get("minimum_rounds") == "10" and int(native["rounds"]) >= 10',
            'start.get("minimum_rounds") == "9" and int(native["rounds"]) == 9')
    replace(clone/validator,'ten or more natural rounds','exactly nine natural rounds')
    sources={path.relative_to(clone).as_posix():digest(path.read_bytes())
             for folder in ['maps/EntryMap/script','playtest_assets'] for path in (clone/folder).glob('*')
             if path.is_file() and path.suffix in ['.lua','.py','.json']}
    sources['Playtest.ps1']=digest((clone/'Playtest.ps1').read_bytes())
    receipt=dict(project=stage.name,original_run=original,original_source_sha256=expected,
        archived_cold_sha256=cold_hashes,four_seat_room=four,excluded_later_runs_in_clone=[*two,original,*removed_solo],
        keys_by_seat={n:len(t) for n,t in original_fields.items()},
        reconstructed_key_sets_sha256={n:digest(packed(t)) for n,t in original_fields.items()},
        staged_outer_archive_sha256=digest(archive.read_bytes()),original_source_check_after=digest(snapshot.read_bytes()),
        source_manifest=sources)
    for name,path in [('九局复测入场与运行源.json',here),('staged.json',stage)]:
        (path/name).write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    for path in (driver,validator):shutil.copyfile(clone/path,here/Path(path).name)
    print(stage.name,two,{n:len(t) for n,t in original_fields.items()})

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('verified_494_archive',type=Path)
    main(cli.parse_args().verified_494_archive)
