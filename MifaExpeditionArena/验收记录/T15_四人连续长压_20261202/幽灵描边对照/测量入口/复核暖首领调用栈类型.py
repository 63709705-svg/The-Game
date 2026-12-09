"""Replay the existing PE type-reference inspector on representative measured C-room events."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    parser.add_argument("heap_report",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("inspector",type=Path,help="核对原生扩堆函数引用的资源名.py (Capstone)")
    parser.add_argument("--capstone-directory",type=Path,help="Optional parent of the local capstone package for embedded Python")
    args=parser.parse_args()
    report=json.loads(args.heap_report.read_text(encoding="utf-8"))
    if report["run"]!=args.room.name or args.room.name!="5707854b1277437ea52c8f065cac29ec":
        raise ValueError("This event selection belongs to the archived third room")
    selected={1,2,3,4,6,10,23,26,27,31}
    stacks=[dict(id=e["id"],frames=e["stack"]) for e in report["real_heap_events"]
            if e["id"] in selected and e["coverage"]=="exact"]
    if len(stacks)!=len(selected):
        raise ValueError("Some representative event stacks are unavailable")
    with TemporaryDirectory() as temporary:
        index=Path(temporary)/"frames.json"
        index.write_text(json.dumps(dict(run=report["run"],pid=report["pid"],
            real_pe_sha256=report["engine_sha256"],stacks=stacks)),encoding="utf-8")
        startup=[sys.executable,"-B"]
        if args.capstone_directory is not None:
            startup.extend(["-c","import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); "
                "sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0],run_name='__main__')",str(args.capstone_directory)])
        subprocess.run([*startup,str(args.inspector),str(args.room/"performance/solo-heap.json"),
                        str(index),str(args.output)],check=True)


if __name__=="__main__":
    main()
