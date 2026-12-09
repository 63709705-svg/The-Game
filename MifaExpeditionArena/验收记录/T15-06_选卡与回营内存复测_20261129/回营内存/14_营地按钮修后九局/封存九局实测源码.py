"""Archive the actual executed Lua and game data from the now-quiescent clone."""
from pathlib import Path
import argparse
import hashlib
import json
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED

here=Path(__file__).resolve().parent
def sha(b):return hashlib.sha256(b).hexdigest()
def main(stage):
    project=stage/'MifaExpeditionArena'
    run='f9f7991a96f54eb08c42a542aeea9199'
    cleanup=json.loads((project/'maps/EntryMap/script/.log'/run/'cleanup.json').read_text(encoding='utf8'))
    assert cleanup['remaining']==0 and cleanup['run']==run
    registered=json.loads((stage/'staged.json').read_text(encoding='utf8'))['source_manifest']
    bundle=here/'修后九局实测游戏源码.zip'
    signatures={}
    with ZipFile(bundle,'w',compression=ZIP_DEFLATED,compresslevel=6) as z:
        for path in sorted(project.rglob('*')):
            rel=path.relative_to(project)
            if not path.is_file() or rel.parts[0] in ('archive','lock') or set(rel.parts)&{'.log','.git','__pycache__'}:continue
            if rel.parts[0]=='playtest_assets' and path.suffix not in ('.py','.ps1') and path.name!='manifest.json':continue
            name=rel.as_posix();data=path.read_bytes()
            entry=ZipInfo(name,date_time=(2026,11,30,0,0,0));entry.compress_type=ZIP_DEFLATED
            z.writestr(entry,data)
            signatures[name]=sha(data)
    with ZipFile(bundle) as z:
        assert z.testzip() is None and all(sha(z.read(name))==s for name,s in signatures.items())
    for name,s in registered.items():
        if name in signatures:assert signatures[name]==s
    summary=dict(run=run,pid=cleanup['pid'],zip_sha256=sha(bundle.read_bytes()),files=len(signatures),
        entry_map_lua=sum(n.startswith('maps/EntryMap/script/') and n.endswith('.lua') for n in signatures),
        paths_sha256=signatures)
    (here/'实测工程源码SHA256.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    print(summary['files'],summary['entry_map_lua'],bundle.stat().st_size,summary['zip_sha256'])
if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__);cli.add_argument('stage',type=Path)
    main(cli.parse_args().stage)
