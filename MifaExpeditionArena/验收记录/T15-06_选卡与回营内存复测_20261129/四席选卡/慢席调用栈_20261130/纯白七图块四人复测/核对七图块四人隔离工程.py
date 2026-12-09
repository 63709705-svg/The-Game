"""Audit the isolated seven-image fixture without launching Y3 or modifying either project."""
from pathlib import Path
import csv
import hashlib
import json
import os

here=Path(__file__).resolve().parent
root=next(x for x in here.parents if (x/'.mifa_card_solid_20261130').is_dir())
path='MifaExpeditionArena'
base=root/'.mifa_choice_stacks_5dzuenx6'/path
trial=root/'.mifa_card_solid_20261130'/path

def digest(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def inventory(folder):
    result={}
    for dirpath,children,names in os.walk(folder):
        children[:]=[n for n in children if n not in ('.log','__pycache__','验收记录')]
        for name in names:
            p=Path(dirpath)/name
            if not name.endswith(('.lock','.pyc')) and not p.is_symlink():
                result[p.relative_to(folder).as_posix()]=digest(p)
    return result

def main():
    left,right=inventory(base),inventory(trial)
    changes={k:{'reference':left.get(k),'candidate':right.get(k)} for k in sorted(left.keys()|right.keys()) if left.get(k)!=right.get(k)}
    menu='maps/EntryMap/script/mifa_choice_view.lua'
    profile='archive/archive_storage.json'
    assert set(changes)<={menu,profile}
    expected='4b789e0b2d22cfadbb276efb5a6c90291738d6732ef7b5ff9690daf06afe09e1'
    assert right[menu]==expected and right[profile]==digest(trial.parent/'original_494_test_profile.json')=='dc52a86d52ddefe5f8ec7ce2c042c707a89c7c9afdd43c7b6d6a27a3772dc5d8'
    grouped=hashlib.sha256()
    for name,sha in sorted(right.items()):
        if name not in (menu,profile):grouped.update((name+'\0'+sha+'\n').encode('utf8'))
    rooms={}
    for room in ['ccbc85d6f0f34e299fd6b958d647583d','67856304ec3341e88815af978d9c04d3']:
        folder=here.parent/room
        with (folder/'DXGI/choice_windows.csv').open(encoding='utf-8-sig',newline='') as f: menus=list(csv.DictReader(f))
        launch=json.loads((folder/'supervised_gameplay_launch.json').read_text(encoding='utf8'))
        rooms[room]={'archived_argv':launch['gameplay_options'],'four_seat_choice_windows':len(menus),
                     'offered_SP011':sum('SP_011' in r['offers'].split(',') for r in menus)}
    record={'files_reference':len(left),'files_candidate':len(right),'same_bytewise':len(right)-len(changes),
            'changed':changes,'sha256_of_sorted_shared_files_excluding_menu_and_rolling_save':grouped.hexdigest(),
            'scope':'All regular project files; excludes historical acceptance artifacts, runtime logs, bytecode, lock files, symbolic links.',
            'launcher_sha':right['Playtest.ps1'],'frozen_profile_sha':right[profile],
            'passive_observer_shas':{k:right[k] for k in ('playtest_assets/choice_stack_fast.py','playtest_assets/choice_texture_reservation.py')},
            'historical_runs':rooms,'actual_reference_card_file_sha':'39c15d313692da9e7718c5250191ef9f37e8ef8916c221c3584398b1d7381b21',
            'formal_card_file_before_seven_images_sha':'6f5f2413d1e1e399e966e86e40bcb9a8ab3377b1624602b3a03d0665a3930c71',
            'candidate_card_file_sha':expected,'intent':'No ComparisonSeed override, matching the two archived four-seat launchers; the 150628 override belongs to the independent single-seat camp test.'}
    (here/'七图块四人入场基线.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(len(right),len(changes),{k:v['offered_SP011'] for k,v in rooms.items()})
if __name__=='__main__':
    main()

