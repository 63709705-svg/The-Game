"""Freeze explicitly listed verified gameplay files into the unused nine-round test project."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import shutil

here=Path(__file__).resolve().parent
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def write(path,obj):path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')

def main(stage,source,run,paths):
    project=stage/'MifaExpeditionArena'
    assert (project/'header.project').is_file() and (source/'header.project').is_file()
    assert re.fullmatch('[0-9a-f]{32}',run) and not any((project/'maps/EntryMap/script/.log').glob('*/lua_player*'))
    frozen_file=here/'九局复测入场与运行源.json'
    frozen=json.loads(frozen_file.read_text(encoding='utf8'))
    assert stage.name==frozen['project']
    manifest=frozen['source_manifest']
    registry=here/'已验版本更新.json'
    updates=json.loads(registry.read_text(encoding='utf8')) if registry.exists() else []
    changes=[]
    for name in paths:
        rel=Path(name)
        assert not rel.is_absolute() and '..' not in rel.parts and rel.parts[0] in ('maps','playtest_assets')
        assert rel.parts[0:3]!=('maps','EntryMap','script') or rel.name not in ('mifa_soak_check.lua','main.lua')
        origin,dest=source/rel,project/rel
        assert origin.is_file() and (not dest.exists() or dest.is_file())
        before=digest(dest) if dest.exists() else None
        after=digest(origin)
        fixed=manifest.get(rel.as_posix())
        assert fixed is None or before==fixed
        assert after!=before,'Already identical: '+name
        changes.append((rel,before,after))
    for rel,before,after in changes:
        dest=project/rel
        dest.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(source/rel,dest)
        assert digest(dest)==after
        manifest[rel.as_posix()]=after
        archive=here/'修后入场文件'/Path(run)/rel
        archive.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(dest,archive)
    updates.append(dict(verified_run=run,changes=[dict(path=p.as_posix(),previous_sha256=b,applied_sha256=a) for p,b,a in changes]))
    write(registry,updates)
    write(stage/'staged.json',frozen);write(frozen_file,frozen)
    print(len(changes),run)

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('stage',type=Path);cli.add_argument('verified_source_project',type=Path);cli.add_argument('run')
    cli.add_argument('paths',nargs='+')
    args=cli.parse_args();main(args.stage,args.verified_source_project,args.run,args.paths)
