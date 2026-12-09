"""Validate the staged gameplay files, real slot contents and active bundled-resource manifests."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'header.project').is_file())
sys.path.insert(0,str(project/'playtest_assets'))
from test_profile_storage import raw_seats,packed

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def load(path):return json.loads(path.read_text(encoding='utf8'))

def check(stage,verified):
    target=stage/project.name
    frozen=load(here/'九局复测入场与运行源.json')
    assert load(stage/'staged.json')==frozen
    for p,s in frozen['source_manifest'].items():
        assert sha(target/p)==s,p
    scene='maps/EntryMap/script'
    card=scene+'/mifa_choice_view.lua'
    camp=scene+'/mifa_meta_view.lua'
    assert sha(target/card)==sha(verified/card)==sha(project/card)=='39c15d313692da9e7718c5250191ef9f37e8ef8916c221c3584398b1d7381b21'
    assert sha(target/camp)==sha(project/camp)=='0acc3d5b845a416c9f0cc931bcd2105a12cb9fd521a223fe194bd5ac97e2a717'
    archive=target/'archive/archive_storage.json'
    assert sha(archive)==frozen['staged_outer_archive_sha256']
    seats=raw_seats(archive)
    keys={str(k):len(v) for k,v in seats.items()}
    assert keys==frozen['keys_by_seat']
    assert {str(k):hashlib.sha256(packed(v)).hexdigest() for k,v in seats.items()}==frozen['reconstructed_key_sets_sha256']
    init=Path('playtest_assets/initialize_resources.ps1')
    assert sha(target/init)==sha(project/init)==sha(verified/init)
    bundles=re.findall("'([^']+)'",re.search(r'\$bundles = @\(([^)]+)\)', (target/init).read_text(encoding='utf-8-sig')).group(1))
    names={};files={}
    for bundle in bundles:
        p=Path('playtest_assets')/bundle/'manifest.json'
        sig=sha(target/p)
        assert sig==sha(project/p)==sha(verified/p)
        names[bundle]=sig
        for name,signature in load(target/p)['files'].items():
            assert name not in files or files[name]==signature
            files[name]=signature
    assert not any((target/scene/'.log').glob('*/lua_player*'))
    proof=dict(verified_card_room='1e4b4cc80e4240a6b0ce29afbc9d1d2e',card_sha256=sha(target/card),
        camp_sha256=sha(target/camp),nine_driver_sha256=sha(target/scene/'mifa_soak_check.lua'),
        archive_sha256=sha(archive),keys_by_seat=keys,verified_source_files=len(frozen['source_manifest']),
        resource_initializer_sha256=sha(target/init),active_manifest_sha256=names,
        distinct_bundled_files=len(files))
    assert len(files)==334
    (here/'最终版本与439键入场核验.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding='utf8')
    print(keys,len(names),'bundles',len(files),'files',proof['verified_source_files'],'sources')

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__);cli.add_argument('stage',type=Path);cli.add_argument('verified',type=Path)
    args=cli.parse_args();check(args.stage,args.verified)
