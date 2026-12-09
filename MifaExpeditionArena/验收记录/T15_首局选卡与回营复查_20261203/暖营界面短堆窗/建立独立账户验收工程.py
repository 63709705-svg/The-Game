"""Make a new standalone L account project and verify the copied map and untouched original save."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat


HERE=Path(__file__).resolve().parent
SOURCE=HERE.parents[2]
TARGET=SOURCE.parent/'.mifa_account_l_20261203'
STORE=Path('archive/archive_storage.json')
REPORT=HERE/'独立账户工程指纹.json'
EXPECTED='99436d72fd5f110506ee804633a2713bf70fcaea517d774e22256a21d55b410a'
IGNORED={'验收记录','.log','.git','__pycache__','lock'}


def digest(path):
    with path.open('rb') as fp:return hashlib.file_digest(fp,'sha256').hexdigest()


def original_state():
    f=SOURCE/STORE
    raw=json.loads(f.read_bytes())
    return dict(path=str(f),bytes=f.stat().st_size,mtime_ns=f.stat().st_mtime_ns,sha256=digest(f),
                slot2={s:len(json.loads(v['archive']['2']['data_value'])) for s,v in raw.items()})


def flat(root):
    rows={}
    for directory,folders,files in os.walk(root):
        folders[:]=sorted(folder for folder in folders if folder not in IGNORED)
        for entry in folders+files:
            path=Path(directory)/entry
            if path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError(f'Unexpected shared or redirected source: {path}')
        for name in sorted(files):
            if name.endswith(('.pyc','.pyo')):continue
            path=Path(directory)/name
            if path.relative_to(root)!=STORE:rows[path.relative_to(root).as_posix()]=digest(path)
    return rows


def group_sha(rows):
    return hashlib.sha256(''.join(f'{k}\t{rows[k]}\n' for k in sorted(rows)).encode('utf8')).hexdigest()


def empty_project():
    assert TARGET.parent.resolve()==SOURCE.parent.resolve() and TARGET.resolve()!=SOURCE.resolve()
    assert not TARGET.exists() and not REPORT.exists(),'Existing test state is never reset by this one-time preparation.'
    assert digest(SOURCE/'maps/EntryMap/script/mifa_meta_view.lua')==EXPECTED
    before=original_state()
    assert before['slot2']['test_account1']==500
    defs=json.loads((SOURCE/'archive/archive.json').read_bytes())['archive_slots']
    assert set(defs)=={'1','2'} and all(s['type']==4 and json.loads(s['value'])=={} for s in defs.values())
    def skip(folder,entries):
        forbidden={name for name in entries if name in IGNORED or name.endswith(('.pyc','.pyo'))}
        if Path(folder).resolve()==(SOURCE/'archive').resolve():forbidden.add(STORE.name)
        return forbidden
    source_files=flat(SOURCE)
    shutil.copytree(SOURCE,TARGET,ignore=skip,copy_function=shutil.copy2)
    (TARGET/'maps/EntryMap/script/.log').mkdir()
    (TARGET/'lock').mkdir(exist_ok=True)
    dst=TARGET/STORE
    accounts={f'test_account{i}':dict(role_id=i,platform_prop={},archive={
        k:dict(data_type=v['type'],data_value=v['value']) for k,v in sorted(defs.items())}) for i in range(1,5)}
    with dst.open('x',encoding='utf8') as fp:
        json.dump(accounts,fp,ensure_ascii=False,indent=2)
        fp.write('\n')
    assert json.loads(dst.read_bytes())==accounts
    assert not (TARGET/'archive').samefile(SOURCE/'archive') and not dst.samefile(SOURCE/STORE)
    copied=flat(TARGET)
    assert source_files==copied==flat(SOURCE)
    for rel in copied:
        assert not (SOURCE/rel).samefile(TARGET/rel)
    lua={k:v for k,v in copied.items() if k.startswith('maps/') and k.endswith('.lua')}
    assets={k:v for k,v in copied.items() if k.startswith('playtest_assets/')}
    archive_def={k:v for k,v in copied.items() if k.startswith('archive/')}
    stamp=original_state()
    assert before==stamp
    python=TARGET.parent/'tools/python/python.exe'
    assert python.is_file()
    report=dict(source=str(SOURCE),stage=str(TARGET),shared_bundled_python=str(python),new_copy=True,
        original_before=before,original_after=stamp,empty_storage_path=str(dst),empty_storage_sha256=digest(dst),
        empty_slot_contents={s:{str(k):json.loads(v['data_value']) for k,v in p['archive'].items()} for s,p in accounts.items()},
        independent_physical_files=len(copied),all_sources_sha256=group_sha(copied),archive_definitions=archive_def,
        map_lua_files=len(lua),map_lua_content_sha256=group_sha(lua),playtest_assets_files=len(assets),
        playtest_assets_sha256=group_sha(assets),critical={f:copied[f] for f in ('header.project','Playtest.ps1',
        'maps/EntryMap/script/main.lua','maps/EntryMap/script/mifa_meta_view.lua','playtest_assets/run_check.py')})
    REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(TARGET,report['independent_physical_files'],report['map_lua_files'],report['map_lua_content_sha256'],before['sha256'])


if __name__=='__main__':empty_project()
