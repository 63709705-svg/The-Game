"""Re-read actual native PNGs, per-page verification receipts and game-side request logs."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from account_screenshot_gate import LABELS,png_details


def verify(folder,cap,suite,previous):
    rid=folder.name
    assert re.fullmatch('[0-9a-f]{32}',rid)
    log,=folder.glob('lua_player01_*.log')
    results={}
    for line in log.read_text('utf8',errors='replace').splitlines():
        if ' [MIFA] ' not in line:continue
        fields=dict(re.findall(r'(\w+)=([^\s]+)',line.partition(' [MIFA] ')[2]))
        if fields.get('run')!=rid or fields.get('client')!='1':continue
        key=fields.get('event')
        if key in ('ACCOUNT_TEST_END','ACCOUNT_EDGE_END','ACCOUNT_HANDOFF','ACCOUNT_REOPEN'):
            assert key not in results
            results[key]=fields
        elif key in ('ACCOUNT_TEST_CASE','ACCOUNT_EDGE_CASE','ACCOUNT_OPERATION'):
            results.setdefault(key,[]).append(fields)
        elif key in ('ACCOUNT_CAPTURE_REQUEST','ACCOUNT_CAPTURE_VERIFIED'):
            results.setdefault(key,{}).setdefault(fields['label'],[]).append(fields)
    end=results['ACCOUNT_EDGE_END' if suite=='accountedges' else 'ACCOUNT_TEST_END']
    assert end['owners']=='1' and end['failures']=='0'
    cases=results['ACCOUNT_EDGE_CASE' if suite=='accountedges' else 'ACCOUNT_TEST_CASE']
    assert len(cases)==int(end['cases']) and all(c['pass']=='1' for c in cases)
    expected=set(LABELS[suite].split())
    assert set(results['ACCOUNT_CAPTURE_REQUEST'])==set(results['ACCOUNT_CAPTURE_VERIFIED'])==expected
    if previous:
        reopen=results['ACCOUNT_REOPEN']
        assert reopen['previous']==previous+'.r1' and reopen['balance']=='60' and reopen['rank']=='1' and reopen['hunt']=='1'
    canonical={}
    for label in sorted(expected):
        verified,=results['ACCOUNT_CAPTURE_VERIFIED'][label]
        receipt=json.loads((folder/f'account_shot_{label}.verified').read_text('ascii'))
        original=cap/receipt['png']
        details=png_details(original.read_bytes())
        assert details and not details['catchup_overlay'] and details['sha256']==receipt['sha256']==verified['sha256']
        assert details['bytes']==receipt['bytes']==int(verified['bytes'])
        asks=results['ACCOUNT_CAPTURE_REQUEST'][label]
        assert [int(a['attempt']) for a in asks]==list(range(1,len(asks)+1))
        accepted=next(a for a in asks if int(a['attempt'])==receipt['attempt'])
        assert accepted['state']==verified['state'] and accepted['file']==verified['file']==original.name
        canonical[label]=dict(png=original.name,state=verified['state'],requests=len(asks),**details)
    summary=dict(room=rid,suite=suite,log_sha256=hashlib.sha256(log.read_bytes()).hexdigest(),
                 completion=end,cases=cases,account_operations=results.get('ACCOUNT_OPERATION',[]),
                 handoff=results.get('ACCOUNT_HANDOFF'),reopen=results.get('ACCOUNT_REOPEN'),images=canonical)
    (HERE/(rid+'_实机截图核查.json')).write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(rid,end['cases'],len(canonical),sum(v['requests'] for v in canonical.values()))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room',type=Path)
    parser.add_argument('captures',type=Path)
    parser.add_argument('suite',choices=LABELS)
    parser.add_argument('--previous')
    args=parser.parse_args()
    verify(args.room,args.captures,args.suite,args.previous)
