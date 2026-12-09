"""Recompute clearance of the native positions actually present in a -CheckWalls log."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[2]
    layout = (project / 'maps/EntryMap/script/mifa_map_layout.lua').read_text('utf-8')
    outline = re.search(r'\bboundary\s*=\s*\{(.*?)\n\s*\},', layout, re.S)[1]
    vertices = [(int(a), int(b)) for a, b in re.findall(r'\{\s*(-?\d+)\s*,\s*(-?\d+)\s*\}', outline)]
    half = int(re.search(r'wall_thickness\s*=\s*(\d+)', layout)[1]) / 2
    edges = list(zip(vertices, vertices[1:] + vertices[:1]))

    def gap(x, y):
        # Winding by positive-X ray, with square-ended collision rectangles.
        winding = sum(a[0] > x and a[0] == b[0] and min(a[1], b[1]) <= y < max(a[1], b[1]) for a, b in edges)
        nearest = min(max(0, min(a[0],b[0])-x, x-max(a[0],b[0]), min(a[1],b[1])-y, y-max(a[1],b[1])) for a, b in edges)
        return round((nearest if winding % 2 else -nearest) - half, 2)

    raw = args.log.read_bytes()
    rows = [dict(re.findall(r'(\w+)=(\S+)', line.split('[MIFA] ', 1)[1]))
            for line in raw.decode('utf-8-sig').splitlines() if '[MIFA] ' in line]
    results = []
    for check in (row for row in rows if row['event'] == 'WALL_CHECK'):
        end = int(check['tick'])
        # Last 41 ticks are phase 79..119, after phase 78 issues the native move order.
        positions = [(int(row['tick']), float(row['x']), float(row['y'])) for row in rows
                     if row['event']=='STATE' and row['round']==check['round'] and end-40 <= int(row['tick']) <= end]
        samples = [dict(tick=t, x=x, y=y, gap_cm=gap(x,y)) for t,x,y in positions]
        result = dict(side=check['side'], original_reported_native_gap_cm=float(check['native_gap']),
                      pass_flag=int(check['pass']), position_samples=samples,
                      minimum_of_available_positions_cm=min(s['gap_cm'] for s in samples))
        if 'min_x' in check:
            x,y = float(check['min_x']),float(check['min_y'])
            actual = gap(x,y)
            assert abs(actual-float(check['native_gap'])) <= .02, (actual,check)
            ax,ay = float(check['axis_x']),float(check['axis_y'])
            result.update(recorded_minimum=dict(x=x,y=y,perimeter_gap_cm=actual,original_axis_gap_cm=float(check['min_axis'])),
                          recorded_axis_minimum=dict(x=ax,y=ay,original_axis_gap_cm=float(check['native_axis_gap']),perimeter_gap_cm=gap(ax,ay)))
        results.append(result)
    assert len(vertices)==52 and len(results)==4
    report = dict(run=rows[0]['run'], sha256=hashlib.sha256(raw).hexdigest(), wall_segments=len(vertices),
                  note='STATE positions are logged every ten ticks; only revised logs additionally identify the actual extrema.',
                  checks=results)
    output = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output: args.output.write_text(output+'\n', encoding='utf-8')
    print(output)


if __name__=='__main__':
    main()
