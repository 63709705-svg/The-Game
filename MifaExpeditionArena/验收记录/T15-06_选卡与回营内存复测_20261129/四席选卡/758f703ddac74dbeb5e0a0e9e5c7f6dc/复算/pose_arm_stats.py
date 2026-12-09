"""Recalculate the measured batch sizes and card/animation timings for both synchronized arms."""
import csv,json,statistics,sys
from pathlib import Path
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def dist(values):
    vals=list(values)
    return dict(min=min(vals),median=statistics.median(vals),max=max(vals))
def calc(room):
    folder=room/'原生动画定帧'
    menus=read(folder/'pose_native.csv');bands=read(folder/'pose_intervals.csv')
    stats={}
    for arm in ('immediate','delayed'):
        rows=[r for r in menus if r['arm']==arm]
        worlds=[r for r in rows if r['seat']=='1']
        vals=lambda key:[float(r[key]) for r in rows]
        stats[arm]=dict(world_batches=len(worlds),seat_batches=len(rows),real_rewards=sum(int(r['actual_rewards']) for r in rows),
                         native_open_sounds=sum(int(r['native_sounds']) for r in rows),distinct_player_count=sorted(set(int(r['players']) for r in rows)),
                         enemy_targets_per_batch=dist(int(r['enemies']) for r in worlds),enemy_targets_all_world_batches=sum(int(r['enemies']) for r in worlds),
                         native_add_state_calls_all_seats=sum(int(r['subjects']) for r in rows),already_posed_by_native=sum(int(r['posed_before']) for r in rows),
                         added_later=sum(int(r['late_units']) for r in rows),battle_control_steps=sorted(set(int(r['before_steps']) for r in rows)),
                         open_to_apply_ms=dist(vals('open_to_apply_ms')),apply_batch_ms=dist(vals('apply_ms')),
                         apply_from_world_open_ms=dist((int(r['apply_start'])-int(r['world_open']))/1e6 for r in rows),
                         world_to_card_visible_ms=dist(vals('world_to_visible_ms')),
                         world_to_native_request_ms=dist(vals('world_to_first_request_ms')),presents={})
        for source in ('dxgi','frameview'):
            selected=[b for b in bands if b['arm']==arm and b['source']==source and b['region']=='whole']
            assert len(selected)==len(rows)
            stats[arm]['presents'][source]=dict(starts=sum(int(b['starts']) for b in selected),max_started_ms=max(float(b['max_started_ms']) for b in selected if b['max_started_ms']),
                      over250=sum(int(b['started_over250']) for b in selected),over1000=sum(int(b['started_over1000']) for b in selected),
                      edge_inclusive_wall_coverage_pct=sum(float(b['coverage_ms']) for b in selected)*100/sum(float(b['duration_ms']) for b in selected))
    (folder/'pose_arm_stats.json').write_text(json.dumps(stats,indent=2),encoding='utf-8')
    print(json.dumps(stats,indent=1))
if __name__=='__main__':calc(Path(sys.argv[1]))
