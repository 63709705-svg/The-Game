"""Report pre-ten-round capacity from this project's native editor file without modifying it."""
import json
from pathlib import Path
import re
import sys


folder = Path(__file__).resolve().parent
project = next(p for p in folder.parents if (p/"header.project").is_file())
sys.path.insert(0,str(project/"playtest_assets"))
from test_profile_storage import field_for_run, raw_seats, read, sha


def count(fields, run):
    return sum(field_for_run(k,run) for k in fields)


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", help="Completed four-seat room before the final ten")
    args=parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{32}",args.room): raise ValueError("Expected four-seat run ID")
    logs=project/"maps"/"EntryMap"/"script"/".log"
    room=logs/args.room
    receipts={}
    for path in sorted(room.glob("lua_player*.log")):
        with path.open("rb") as f:
            end=next((line for line in f if b" event=NATURAL_END " in line and b" failures=0 " in line),None)
        if not end or ("run="+args.room).encode() not in end: raise ValueError("Missing native room end")
        receipts[path.name]=sha(end)
    if len(receipts)!=4: raise ValueError("Four native room endings required")
    current=raw_seats(project/"archive"/"archive_storage.json")
    backup=read(folder/"精确备份.json")
    native_read=read(folder/"verify实机回执.json")
    old="1f9492ffb41f4697b1bdc22b1060ed8d"
    host="e18454431d8840a6b1b5009453890b49"
    historical=[backup["evidence"][old]["fields"],count(current[1],host)]
    p1=len(current[1])
    wct=count(current[1],args.room)
    if p1!=backup["foreign_count"]+wct or wct<1: raise ValueError("Unexpected intervening P1 changes")
    result={"native_index_cap":500,"native_cold_check":native_read["run"],"p1_after_maintenance":backup["foreign_count"],
            "four_seat_room":args.room,"final_marker_sha256":receipts,"four_seat_actual_p1_fields":wct,
            "current_slot2_fields_by_role":{str(n):len(t) for n,t in current.items()},
            "previous_completed_ten_p1_fields":{old:historical[0],host:historical[1]},
            "available_before_ten":500-p1,"remaining_if_previous_max":500-p1-max(historical)}
    if 0 in historical or result["remaining_if_previous_max"]<0: raise ValueError("Insufficient observed capacity")
    with (folder/"十局启动前容量.json").open("x",encoding="utf-8") as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(f"P1 {p1}/500 after four-seat room (+{wct} keys). Free {500-p1}; ten previous max {max(historical)}; projected spare {result['remaining_if_previous_max']}.")


if __name__=="__main__":main()
