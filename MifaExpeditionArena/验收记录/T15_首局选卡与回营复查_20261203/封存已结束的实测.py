"""Archive closed supervised game receipts, and verify copied bytes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parents[1]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def archive(room_id, unfinished=False, owner_cancelled=False, profile_exit_failed=False):
    if not re.fullmatch(r"[a-f0-9]{32}",room_id):
        raise ValueError("Invalid room ID")
    src = PROJECT/"maps/EntryMap/script/.log"/room_id
    dst = ROOT/room_id
    supervisor = (src/"playtest-supervisor.log").read_text(encoding="utf-8-sig")
    expected = "Supervised playtest failed." if unfinished else "Supervised playtest passed."
    if owner_cancelled:
        if "RuntimeError: The initiating Playtest.ps1 released its run lock. Playtest cancelled." not in supervisor:
            raise RuntimeError("Missing the original supervisor's owner cancellation")
    elif profile_exit_failed:
        if not all(line in supervisor for line in ("Playtest cleanup verified: 0 processes", "verify_target_tracy.py",
                "code_after_job_cleanup", "AssertionError")):
            raise RuntimeError("Missing terminal profiler exit verification failure")
    elif "Playtest cleanup verified: 0 processes" not in supervisor or expected not in supervisor:
        raise RuntimeError("Room has not closed with the requested result")
    receipt = json.loads((src/"performance/seat_exits.json").read_text(encoding="utf-8-sig"))
    assert receipt["run"] == room_id
    assert set(receipt["seats"]) == set("1234")
    clean = all(seat["code_before_job_cleanup"] == 0 and seat["code_after_job_cleanup"] == 0 for seat in receipt["seats"].values())
    if owner_cancelled:
        if not all(seat["code_before_job_cleanup"] == 259 and seat["code_after_job_cleanup"] == 1
                   for seat in receipt["seats"].values()):
            raise RuntimeError("Missing terminal cleanup codes for the four owned clients")
    elif profile_exit_failed:
        for seat, result in receipt["seats"].items():
            expected_codes = (259, 1) if seat == "1" else (0, 0)
            if (result["code_before_job_cleanup"], result["code_after_job_cleanup"]) != expected_codes:
                raise RuntimeError("Unexpected profile-room exit codes")
    else:
        assert clean != unfinished
    files = []
    for p in sorted(f for f in src.rglob("*") if f.is_file()):
        rel = p.relative_to(src)
        target = dst/rel
        target.parent.mkdir(exist_ok=True,parents=True)
        expected=digest(p)
        if not target.exists():
            shutil.copy2(p,target)
        if digest(target) != expected:
            raise ValueError(f"Archived copy differs at {rel}")
        files.append({"path":rel.as_posix(),"bytes":p.stat().st_size,"sha256":expected})
    result={"room":room_id,"completed_normally":clean,"files":files,"total_bytes":sum(f["bytes"] for f in files)}
    if owner_cancelled:
        result["termination"]="owner_cancelled_after_recording"
    if profile_exit_failed:
        result["termination"]="profiler_exit_verification_failed"
    (dst/"原件指纹.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(f"{room_id}: {len(files)} verified files, {result['total_bytes']} bytes")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room_id")
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--unfinished",action="store_true")
    mode.add_argument("--owner-cancelled",action="store_true")
    mode.add_argument("--profile-exit-failed",action="store_true")
    args=parser.parse_args()
    archive(args.room_id,args.unfinished,args.owner_cancelled,args.profile_exit_failed)
