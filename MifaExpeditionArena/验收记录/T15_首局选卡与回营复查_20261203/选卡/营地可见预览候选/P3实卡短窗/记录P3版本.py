"""Save the live source hashes and observed shell arguments for this four-client diagnostic."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from capture_target import PROJECT, source_manifest


def record(rid):
    assert re.fullmatch('[a-f0-9]{32}',rid)
    original=PROJECT/'maps/EntryMap/script/.log'/rid
    launch=json.loads((original/'supervised_gameplay_launch.json').read_text('utf8'))
    assert launch['run']==rid and {'lua_mifa_target_tracy@5','lua_mifa_target_tracy_seat@3'} <= set(launch['gameplay_options'])
    out=HERE.parents[2]/rid/'运行版本.json'
    checked=source_manifest()
    baseline=json.loads((HERE.parents[2]/'G版开房前指纹.json').read_text('utf8'))
    paths=[v['path'] for v in baseline['source_files']]
    files=[]
    for relative in dict.fromkeys(paths+list(checked)+['maps/EntryMap/script/mifa_boss_attacks_view.lua']):
        raw=(PROJECT/relative).read_bytes()
        files.append({'path':relative,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)})
    assert all(next(f['sha256'] for f in files if f['path']==k)==v for k,v in checked.items())
    data={'room':rid,'arguments':launch['gameplay_options'],'source_files':files}
    out.parent.mkdir(parents=True,exist_ok=True)
    if out.exists():
        assert data==json.loads(out.read_text('utf8'))
    else:
        out.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('live source hashes:',len(files))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room')
    record(parser.parse_args().room)
