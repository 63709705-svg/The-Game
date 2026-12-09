"""Tabulate process snapshots bracketing each local world pause; durations include the margins."""
import argparse,bisect,csv,json
from pathlib import Path
def csvrows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def calculate(room):
    rows=[]
    windows=csvrows(room/'DXGI/choice_windows.csv')
    for seat in '1234':
        points=csvrows(room/'performance'/('P'+seat)/'process.csv')
        times=[float(r['qpc_s']) for r in points]
        for w in windows:
            if w['seat']!=seat:continue
            a,b=float(w['open_qpc']),float(w['close_qpc'])
            i,j=bisect.bisect_right(times,a)-1,bisect.bisect_left(times,b)
            if i<0 or j>=len(points):raise ValueError('unbracketed observed menu')
            def delta(key):return round((int(points[j][key])-int(points[i][key]))/1048576,5)
            rows.append(dict(run=room.name,seat=seat,tick=int(w['tick']),menu_open_qpc=a,menu_close_qpc=b,
                             process_before_qpc=times[i],process_after_qpc=times[j],outer_s=round(times[j]-times[i],5),
                             process_samples=j-i+1,complete_menu_intervals=int(w['frames']),
                             dxgi_menu_max_ms=float(w['max_ms']),private_MiB=delta('private_B'),ws_MiB=delta('working_set_B')))
    return rows
def main():
    p=argparse.ArgumentParser()
    p.add_argument('first',type=Path);p.add_argument('second',type=Path);p.add_argument('out',type=Path)
    args=p.parse_args();rows=calculate(args.first)+calculate(args.second)
    with args.out.open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
    print(len(rows),'seat-world pause / process observation pairs')
if __name__=='__main__':main()
