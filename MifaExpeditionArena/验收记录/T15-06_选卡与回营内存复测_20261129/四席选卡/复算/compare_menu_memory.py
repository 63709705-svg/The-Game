"""Find the OS samples immediately before and after every real menu; keep their sampling bounds."""
import argparse
from bisect import bisect_left,bisect_right
from collections import defaultdict
import csv
from pathlib import Path

def compare(room,host,output):
    grouped=defaultdict(list)
    with host.open(encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):grouped[row['seat']].append(row)
    with (room/'FrameView/choice_windows.csv').open(encoding='utf-8-sig') as f,output.open('w',encoding='utf-8-sig',newline='') as result:
        writer=csv.writer(result)
        writer.writerow('seat tick submit_peak_ms open_qpc close_qpc os_before_qpc os_after_qpc private_delta_MiB ws_delta_MiB process_total_fault_delta'.split())
        for menu in csv.DictReader(f):
            seat=menu['seat'];arr=grouped[seat];t=[float(q['qpc_s']) for q in arr]
            left=float(menu['open_qpc']);right=float(menu['close_qpc'])
            i=bisect_right(t,left)-1;j=bisect_left(t,right)
            if i<0 or j>=len(t):continue
            before,after=arr[i],arr[j]
            delta=lambda k:int(after[k])-int(before[k])
            writer.writerow([seat,menu['tick'],menu['max_ms'],left,right,t[i],t[j],round(delta('private_B')/2**20,4),
                             round(delta('working_set_B')/2**20,4),delta('total_process_page_faults')])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('room','host','output'):p.add_argument(n,type=Path)
    a=p.parse_args();compare(a.room,a.host,a.output)
