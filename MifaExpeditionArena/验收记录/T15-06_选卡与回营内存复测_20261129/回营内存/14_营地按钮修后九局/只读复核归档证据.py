"""Verify the archived nine rounds, public run-owned save keys, process snapshots and original sources."""
from pathlib import Path
import hashlib
import json
import runpy
import sys
from zipfile import ZipFile

here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'header.project').exists())
sys.path.insert(0,str(project/'playtest_assets'))
from verify_camp_regions import verify as verify_regions
from verify_account_storage import contents
from test_profile_storage import field_for_run

def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):
    with p.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def main():
    exit_proof=load(here/'独立九局存档与退出.json');run=exit_proof['run'];room=here/run
    raw=load(room/'原始房间SHA256.json')
    assert all(sha(room/k)==v for k,v in raw.items())
    ordinary=runpy.run_path(str(here/'verify_camp_memory.py'))['verify'](room)
    assert ordinary==load(here/'九局自然负载与十次营地采样.json')
    assert verify_regions(room,ordinary)==load(here/'营地区域复核.json')
    save=room/'本轮隔离账户.json';assert sha(save)==exit_proof['isolated_account_extract_sha256']
    extract=load(save);fields=extract['fields'];base='A33NT'+run
    assert (extract['seat'],extract['slot'],extract['namespace'])==(1,2,'T'+run)
    assert all(field_for_run(k,run) for k in fields)
    head=contents(fields,base+'H')[0]
    receipts=[contents(fields,base+'M'+run+'Zdr'+str(i))[0] for i in range(1,9)]+[head['last_op']]
    for s,t in zip(receipts,ordinary['gameplay']['cycles']):
        assert s['id']==t['match']==s['receipt']['match_id'] and s['receipt']['total']==t['reward']
    assert head['balance']==1380 and head['revision']==9 and exit_proof['departure_rounds']==list(range(1,10))
    frozen=load(here/'实测工程源码SHA256.json');bundle=here/'修后九局实测游戏源码.zip'
    assert sha(bundle)==frozen['zip_sha256']
    with ZipFile(bundle) as z:
        assert len(z.namelist())==len(frozen['paths_sha256'])==frozen['files']
        assert all(hashlib.sha256(z.read(k)).hexdigest()==v for k,v in frozen['paths_sha256'].items())
    print('raw files',len(raw),'valid camp snapshots',len(ordinary['camp_windows']),'owned account keys',len(fields),
          'settlements',len(receipts),'packaged files',frozen['files'],'Lua sources',frozen['entry_map_lua'])

if __name__=='__main__':main()
