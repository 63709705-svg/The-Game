"""Archive only launch-stage names and error numbers from the local platform log."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import shutil

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('run_folder',type=Path)
    parser.add_argument('engine_files',type=Path,nargs='+')
    args=parser.parse_args()
    home=Path(__file__).resolve().parent
    out=home/('入场失败_'+args.run_folder.name)
    out.mkdir(exist_ok=True)
    files=[]
    for path in args.engine_files:
        raw=path.read_bytes()
        methods=[k for k in ('getAccountProfile','editor_notify_login_fail','startGameByEditor','on_mb_failed') if k.encode() in raw]
        errors=re.findall(r'\b(?:err|errcode|errnum|error_code|errno)["\']?\s*[:=]\s*["\']?(\d+)',raw.decode('utf8','replace'),flags=re.I)
        files.append({'engine_basename':path.name,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'methods':methods,'numeric_errors':errors})
    report={'run':args.run_folder.name,'lua_clients':len(list(args.run_folder.glob('lua_player*.log'))),'accepted_windows':0,'engine':files}
    for name in ('playtest-supervisor.log','supervised_gameplay_launch.json','window-input-supervisor.log'):
        if (args.run_folder/name).exists():shutil.copy2(args.run_folder/name,out/name)
    (out/'官方入口原始回执摘要.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print(json.dumps(report,ensure_ascii=False))
if __name__=='__main__':
    main()

