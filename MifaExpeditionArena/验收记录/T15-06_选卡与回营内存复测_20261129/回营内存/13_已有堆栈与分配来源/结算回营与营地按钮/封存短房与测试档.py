"""Seal the exact room and verify the isolated run's persisted native account."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import re

here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'header.project').is_file())
sys.path.insert(0,str(project/'playtest_assets'))
from test_profile_storage import field_for_run,packed,raw_seats
from verify_account_storage import contents

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def pack(stage,arm,untouched):
    clone=stage/arm/project.name
    rooms=[p for p in (clone/'maps/EntryMap/script/.log').iterdir() if p.is_dir() and len(p.name)==32]
    if len(rooms)!=1:raise ValueError(rooms)
    room,=rooms
    log=(room/'playtest-supervisor.log').read_text(encoding='utf-8-sig')
    assert 'Playtest cleanup verified: 0 processes in this run.' in log and 'Supervised playtest passed.' in log
    cleanup={'run':room.name,'remaining':0,'launched_pid':int(re.search(r'Playtest PID (\d+)',log).group(1)),
             'source':'playtest-supervisor.log'}
    archive=Path('archive/archive_storage.json')
    expected=json.loads((stage/'staged.json').read_text(encoding='utf-8'))['production_archive_sha256']
    assert expected==sha(untouched)
    baseline=raw_seats(untouched)
    production=raw_seats(project/archive)
    actual=raw_seats(clone/archive)
    before,after=baseline[1],actual[1]
    changes={k:v for k,v in after.items() if k not in before}
    assert changes and all(field_for_run(k,room.name) for k in changes)
    assert all(after.get(k)==v for k,v in before.items())
    assert all(production[1].get(k)==v for k,v in before.items())
    assert not any(field_for_run(k,room.name) for k in production[1])
    assert all(production.get(k)==v for k,v in baseline.items() if k!=1)
    assert {k:v for k,v in baseline.items() if k!=1}=={k:v for k,v in actual.items() if k!=1}
    head=contents(after,'A33NT'+room.name+'H')[0]
    assert head['revision']==1 and head['balance']==40
    dest=here/room.name
    if not dest.exists():shutil.copytree(room,dest)
    raw={p.relative_to(room).as_posix():sha(p) for p in room.rglob('*') if p.is_file()}
    assert all(sha(dest/name)==digest for name,digest in raw.items())
    receipt=dict(run=room.name,arm=arm,cleanup=cleanup,production_archive_sha256=sha(project/archive),
                 production_p1_keys_after=len(production[1]),production_keys_from_this_test=0,
                 production_added_namespaces=sorted({re.search(r'A33NT([a-f0-9]{32})',k).group(1) for k in production[1] if k not in before}),
                 source_archive_sha256=expected,clone_final_sha256=sha(clone/archive),
                 p1_slot2_keys_before=len(before),p1_slot2_keys_after=len(after),new_test_keys=len(changes),
                 old_keys_verified_unchanged=len(before),other_seats_verified_unchanged=len(baseline)-1,
                 other_slot2_seats_sha256=hashlib.sha256(packed({k:v for k,v in baseline.items() if k!=1})).hexdigest(),
                 final_balance=head['balance'],final_revision=head['revision'],raw_files=raw)
    (dest/'封存与存档核对.json').write_text(json.dumps(receipt,indent=2,ensure_ascii=False),encoding='utf-8')
    print(room.name,len(raw),len(before),len(after),head['balance'],head['revision'])

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('stage',type=Path)
    cli.add_argument('arm',choices=['before','after','portrait'])
    cli.add_argument('untouched',type=Path,help='Read-only 494-key source verified against staging SHA')
    args=cli.parse_args()
    pack(args.stage,args.arm,args.untouched)
