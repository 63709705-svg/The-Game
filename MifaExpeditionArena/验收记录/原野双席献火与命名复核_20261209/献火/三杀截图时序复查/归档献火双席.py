"""Archive a completed private run by its Y3 run ID, including original per-seat PNGs and logs."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_firerite import verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('logs', type=Path, help='private map script/.log/<run>')
    parser.add_argument('captures', type=Path, help='Y3 LocalData/MifaArenaCaptures')
    args = parser.parse_args()
    run = args.logs.name
    if not re.fullmatch('[0-9a-f]{32}', run):
        parser.error('a single Y3 run directory is required')
    evidence = verify(args.logs)
    cleanup = json.loads((args.logs / 'cleanup.json').read_text(encoding='utf-8'))
    if cleanup['run'] != run or cleanup['remaining'] != 0 or not cleanup['verified_after_supervisor_cleanup']:
        raise ValueError('missing native supervisor cleanup')
    files = [*sorted(args.logs.glob('lua_player*.log')), args.logs / 'cleanup.json', args.logs / 'playtest-supervisor.log']
    dimensions = {}
    for seat in (1, 2):
        for stage in ('open', 'three', 'three_hold', 'awards', 'after', 'restart'):
            png = args.captures / f'firerite_{run}_p{seat}_{stage}.png'
            data = png.read_bytes()
            if data[:8] != b'\x89PNG\r\n\x1a\n' or data[-8:] != b'IEND\xaeB\x60\x82':
                raise ValueError(f'incomplete screenshot: {png}')
            size = struct.unpack('>II',data[16:24])
            if min(size) <= 0:
                raise ValueError(f'wrong screenshot size: {size}')
            dimensions[png.name] = size
            files.append(png)
    dest = Path(__file__).resolve().parent / run
    dest.mkdir(exist_ok=True)
    for file in files:
        shutil.copy2(file, dest / file.name)
    evidence['captures'] = dimensions
    evidence['sha256'] = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    (dest / 'firerite_results.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
    print(dest)


if __name__=='__main__':
    main()
