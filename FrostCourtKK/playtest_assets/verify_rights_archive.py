"""Compare a native archive writer and a cold reader, including their cleanup receipts."""
import json
from pathlib import Path
from verify_build import load
from verify_imprint import events, one, require


def verify(writer, reader, token):
    phases = {}
    states = {}
    for phase, folder in (("write", writer), ("read", reader)):
        logs = list(folder.glob("lua_player01_*.log"))
        require(len(logs) == 1, f"{phase}: one native seat required")
        rows = load(logs[0], "RIGHTS_ARCHIVE")
        end = one(rows, "RIGHTS_ARCHIVE_END", phase=phase, failures=0, token=token)
        cases = events(rows, "RIGHTS_ARCHIVE_CASE", **{"pass": 1})
        require(len(cases) == int(end["cases"]) and end["run"] == folder.name, "fixture count or room mismatch")
        cleanup = json.loads((folder / "cleanup.json").read_text(encoding="utf-8"))
        require(cleanup["run"] == folder.name and cleanup["remaining"] == 0 and cleanup["verified_after_supervisor_cleanup"],
                f"unclean {phase} exit")
        phases[phase] = {"run": folder.name, "pid": cleanup["pid"], "remaining": cleanup["remaining"],
                         "closed_qpc": cleanup["qpc_s"], "cases": [r["name"] for r in cases]}
        for r in events(rows, "RIGHTS_ARCHIVE_STATE"):
            require(r["label"] not in states and r["ns"] == "T"+token and r["slot"] == "1", "wrong native profile")
            require((r["balance"],r["rank"],r["hunt"]) == ("186","2","1"), "old assets changed")
            states[r["label"]] = [r[k] for k in ("status","revision","a","b","owns","grants")]
    require(states == {
        "legacy": ["migrated","0","0","0","0","-"], "granted": ["submitted","1","1","1","1","RL_015"],
        "reopened": ["loaded","1","1","1","1","-"], "duplicate": ["already_present","1","1","1","1","RL_015"],
        "other_receipt": ["unchanged","1","1","1","1","-"]}, f"unexpected account transitions: {states}")
    require(phases["write"]["pid"] != phases["read"]["pid"] and writer.name != reader.name
            and phases["write"]["closed_qpc"] < phases["read"]["closed_qpc"], "writer/reader process identity")
    require("native_v1_backup_preserved" in phases["read"]["cases"], "missing original v1 backup")
    return {"passed": True, "namespace": "T"+token, "slot": 1, "processes": phases,
            "balance": 186, "rank": 2, "hunt": True, "states": states}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("writer", type=Path)
    parser.add_argument("reader", type=Path)
    folders = parser.parse_args()
    writer_log, = folders.writer.glob("lua_player01_*.log")
    token = one(load(writer_log, "RIGHTS_ARCHIVE"), "RIGHTS_ARCHIVE_END", phase="write")["token"]
    print(json.dumps(verify(folders.writer, folders.reader, token), indent=2))
