"""Extract the original issuing thread's two snapshots beside the busy worker in each stall."""
import argparse
import json
from pathlib import Path

cli = argparse.ArgumentParser(description=__doc__)
cli.add_argument('output', type=Path)
cli.add_argument('captures', type=Path, nargs='+')
args = cli.parse_args()
rows = []
for capture in args.captures:
    for raw in capture.read_text(encoding='utf-8-sig').splitlines():
        record = json.loads(raw)
        sample = record['sample']
        threads = sample['threads']
        presenter, = [t for t in threads if t['tid'] == record['presenter_tid']]
        main, = [t for t in threads if t['role'] == 'initial_thread']
        hot = [t for t in threads if t['role'] == 'game_dispatch_entry' and
               t['first_pc'].get('rva','').lower() == '0x329e6b9' and t['second_pc'].get('rva','').lower() == '0x329e6b9']
        def obs(t):
            return {'tid':t['tid'], 'role':t['role'], 'stack_status':t['stack_status'],
                    'first':t['first_pc'], 'second':t['second_pc'],
                    'cpu_change_ms':((t['second_kernel_100ns'] - t['first_kernel_100ns']) +
                                     (t['second_user_100ns'] - t['first_user_100ns'])) / 10000,
                    'frames': [[f['module'], f['rva']] for f in t['frames']]}
        rows.append({'run':record['run'], 'seat':record['seat'], 'tick':record['tick'], 'presenter':obs(presenter),
                     'initial_thread':obs(main), 'texture_workers':[obs(t) for t in hot]})
if not rows:
    raise ValueError('No samples.')
args.output.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
print([(r['run'][:4], r['tick'], len(r['texture_workers']), r['presenter']['stack_status']) for r in rows])
