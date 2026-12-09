"""Compare original and candidate four-player windows without aligning different card draws."""
import argparse
import csv
import json
from pathlib import Path

SOURCES = ('DXGI', 'FrameView')
THRESHOLDS = (50, 200, 500, 1000)

def read_windows(room, source):
    with (room/source/'choice_windows.csv').open(encoding='utf-8-sig', newline='') as inp:
        rows = list(csv.DictReader(inp))
    keys = {(int(r['seat']), int(r['tick'])) for r in rows}
    if len(keys) != len(rows):
        raise ValueError(f'{room.name}/{source} contains duplicated seat/tick')
    return sorted(rows, key=lambda r:(int(r['tick']),int(r['seat'])))

def key(row):
    return (row['seat'], row['tick'], row['offers'], row['choices'])

def describe(rows):
    covered = [r for r in rows if int(r['frames']) > 0]
    maxima = [float(r['max_ms']) for r in covered]
    return {'windows':len(rows), 'windows_with_frames':len(covered),
            'frames':sum(int(r['frames']) for r in covered),
            'worst_wholly_in_window_ms':max(maxima, default=None),
            'windows_over_ms':{t:sum(x>t for x in maxima) for t in THRESHOLDS},
            'worst_including_boundary_ms':max((float(r['peak_including_edges']) for r in rows if r['peak_including_edges']), default=None)}

def compare(before, after):
    results = {}
    pairs = []
    for source in SOURCES:
        a, b = read_windows(before,source), read_windows(after,source)
        later = {key(r):r for r in b}
        comparable = []
        exact = 0
        for r in a:
            s = later.get(key(r))
            if s is None:
                continue
            exact += 1
            if int(r['frames']) == 0 or int(s['frames']) == 0:
                continue
            comparable.append((r,s))
            item = dict(source=source, seat=r['seat'], tick=r['tick'], offers=r['offers'], choices=r['choices'])
            for prefix, record in [('before',r),('after',s)]:
                for field in ('frames','coverage_pct','max_ms','peak_including_edges'):
                    item[prefix+'_'+field] = record[field]
            pairs.append(item)
        results[source] = {'all_before':describe(a),'all_after':describe(b),'exact_same_menu':exact,
                           'strict_before':describe([r for r,s in comparable]),
                           'strict_after':describe([s for r,s in comparable])}
    return {'before':before.name,'after':after.name,'strict_key':['seat','tick','ordered_offers','choices'],
            'sources':results}, pairs

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('before',type=Path)
    parser.add_argument('after',type=Path)
    parser.add_argument('--out',type=Path)
    args=parser.parse_args()
    report,pairs=compare(args.before,args.after)
    print(json.dumps(report,ensure_ascii=False))
    if args.out:
        (args.out/'原四人全场与同卡窗口对照.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        fields = ['source','seat','tick','offers','choices']+[p+'_'+f for p in ('before','after') for f in ('frames','coverage_pct','max_ms','peak_including_edges')]
        with (args.out/'原四人同卡窗口逐席对照.csv').open('w',encoding='utf-8-sig',newline='') as out:
            wr=csv.DictWriter(out,fieldnames=fields)
            wr.writeheader()
            wr.writerows(pairs)

if __name__ == '__main__':
    main()

