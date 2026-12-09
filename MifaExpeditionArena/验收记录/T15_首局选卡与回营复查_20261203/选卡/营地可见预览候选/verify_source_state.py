"""Read the five tracked project paths and verify an installed trial or the restored F source state."""
import argparse
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[3]


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def check(mode):
    before=json.loads((HERE/'F底版还原核验基准.json').read_text(encoding='utf8'))
    out={}
    for rel,base in before.items():
        want=base['sha256']
        if mode=='trial':
            name=Path(rel).name
            if name in ('mifa_choice_view.lua','mifa_progression.lua','mifa_choice_camp_preview.lua'):
                want=digest(HERE/name)
                assert want
            if name=='Playtest.ps1':
                want=digest(HERE/'Playtest_含暖局和飘字分层.ps1')
                assert want
        observed=digest(PROJECT/rel)
        out[rel]=dict(expected_sha256=want,actual_sha256=observed,match=(observed==want))
    return out


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode',choices=('trial','restored'))
    ap.add_argument('output',type=Path)
    a=ap.parse_args()
    checks=check(a.mode)
    a.output.write_text(json.dumps(dict(mode=a.mode,paths=checks),indent=2),encoding='utf8')
    if not all(r['match'] for r in checks.values()):
        raise SystemExit('One or more tracked paths differ, see evidence receipt.')
    print('Checked F project paths',len(checks),a.mode)
