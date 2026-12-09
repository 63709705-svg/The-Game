"""Back up exact, archived single-player playtest namespaces. Never write the Y3 archive."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from shutil import copyfile

from verify_account_storage import checksum, contents


def need(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, obj):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(obj, stream, indent=2, ensure_ascii=False)


def packed(fields):
    return json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def native_digest(fields):
    # Byte lengths distinguish concatenation boundaries. Lua sorts these ASCII field names identically.
    return checksum("".join(f"{len(k.encode())}:{k}{len(v.encode())}:{v}" for k, v in sorted(fields.items())))


def raw_seats(storage):
    seats = {}
    for data in read(storage).values():
        role = data["role_id"]
        slot = data["archive"]["2"]
        need(slot["data_type"] == 4 and role not in seats, "Unexpected native slot type or duplicate role")
        seats[role] = json.loads(slot["data_value"]) if isinstance(slot["data_value"], str) else slot["data_value"]
    need(1 in seats, "Missing native P1")
    return seats


def field_for_run(name, run):
    return re.fullmatch(r"(?:C[AB][1-9][0-9]*K)?A33NT"+run+r"(?:H|M"+run+r"Zdr[1-9][0-9]*)", name) is not None


def create_plan(args):
    seats = raw_seats(args.storage)
    original = seats[1]
    chosen, archives = {}, {}
    for folder in args.archives:
        digest = read(folder / "原件SHA256.json")
        cleanup = read(folder / "cleanup.json")
        run = cleanup["run"]
        need(re.fullmatch(r"[0-9a-f]{32}", run) and run not in archives and cleanup["remaining"] == 0, "Invalid archived room")
        if isinstance(digest,list):
            digest={row["file"].replace("\\","/"):row["sha256"].lower() for row in digest}
        native_log, = folder.glob("lua_player*.log")
        need(native_log.name.startswith("lua_player01_"), "Only isolated archived single-player rooms are accepted")
        inputs=[native_log,folder/"cleanup.json",folder/"performance"/"target.json"]
        opts_path=folder/"performance"/"camp_options.json"
        if opts_path.exists():
            opts = read(opts_path)
            need(opts["run"] == run and opts["players"] == 1 and opts["suite"] == "campmemory", "Only archived P1 camp suites are accepted")
            inputs.append(opts_path)
        else:
            report=read(folder/"十局复核.json")
            need(report["run"]==run and report["gameplay"]["rounds"]==10 and len(report["camp_windows"])==11, "Missing archived camp validation")
        for path in inputs:
            need(sha(path.read_bytes()) == digest[path.relative_to(folder).as_posix()], "Raw archived evidence checksum mismatch")
        current = {k: v for k, v in original.items() if field_for_run(k, run)}
        need(current and all(isinstance(v, str) for v in current.values()), "No native fields in this exact test namespace")
        root = "A33NT"+run
        for k in current:
            if k.startswith(root):
                contents(current, k)
        head = contents(current, root+"H")[0]
        need(head["last"]["match_id"].startswith(run+".r"), "Native account head belongs to another room")
        archives[run] = {"path": str(folder.resolve()), "fields": len(current), "native_log_sha256": digest[native_log.name],
                         "revision": head["revision"], "balance": head["balance"]}
        chosen.update(current)
    others = {k: v for k, v in original.items() if k not in chosen}
    need(chosen and len(chosen) < len(original), "Invalid test field subset")
    plan = {"version": 1, "seat": 1, "slot": 2, "runs": sorted(archives), "fields": chosen,
            "foreign_count": len(others), "foreign_digest": native_digest(others), "foreign_sha256": sha(packed(others)),
            "fields_sha256": sha(packed(chosen)), "other_roles_sha256": {str(n): sha(packed(t)) for n,t in seats.items() if n != 1},
            "evidence": archives}
    args.dest.mkdir(parents=True, exist_ok=True)
    path = args.dest/"精确备份.json"
    save(path, plan)
    need(read(path) == plan, "Disk backup round trip failed")
    print(f"P1 slot2 {len(original)}, backup {len(chosen)}, retained {len(others)}; other roles {len(seats)-1}")


def validate(plan):
    need(plan["version"] == 1 and plan["seat"] == 1 and plan["slot"] == 2, "Only an isolated P1 slot-2 backup is supported")
    runs = plan["runs"]
    need(runs and len(runs) == len(set(runs)) and all(re.fullmatch(r"[0-9a-f]{32}", r) for r in runs), "Invalid scope")
    fields = plan["fields"]
    need(len(fields) > 0 and all(isinstance(v, str) and any(field_for_run(k, r) for r in runs) for k,v in fields.items()),
         "Backup includes fields outside the exact test namespaces")
    need(sha(packed(fields)) == plan["fields_sha256"], "Damaged exact-key backup")


def check_disk(plan, storage, present):
    seats = raw_seats(storage)
    selected = {k:v for k,v in seats[1].items() if any(field_for_run(k,r) for r in plan["runs"])}
    foreign = {k:v for k,v in seats[1].items() if k not in selected}
    need(selected == (plan["fields"] if present else {}), "Persisted allowlisted fields differ")
    need(len(foreign) == plan["foreign_count"] and sha(packed(foreign)) == plan["foreign_sha256"], "Other P1 fields changed")
    need({str(n):sha(packed(t)) for n,t in seats.items() if n!=1} == plan["other_roles_sha256"], "Other native role changed")


def prepare_launch(source, folder, mode):
    plan = read(source)
    validate(plan)
    if mode in ("reclaim", "restore"):
        proof = read(source.parent/"backup实机回执.json")
        need(proof["plan_sha256"] == sha(source.read_bytes()) and proof["mode"] == "backup", "Real native backup proof missing")
    copyfile(source, folder/"test_profile_plan.json")


def confirm(args):
    plan = read(args.plan)
    validate(plan)
    clean = read(args.log/"cleanup.json")
    need(clean["remaining"] == 0 and clean["run"] == args.log.name, "Native process cleanup incomplete")
    log, = args.log.glob("lua_player01_*.log")
    data = log.read_text(encoding="utf-8-sig")
    m = re.search(r"event=STORAGECARE_END mode="+args.mode+r" failures=0 run="+args.log.name+r"\b", data)
    need(m, "Native proof missing")
    if args.mode == "backup":
        rows = re.findall(r"event=STORAGECARE_FIELD key=(\w+) value=([0-9a-f]+) run="+args.log.name+r"\b", data)
        backed_up = {k:bytes.fromhex(v).decode() for k,v in rows}
        need(len(rows) == len(backed_up) and backed_up == plan["fields"], "Direct native backup does not match on-disk backup")
    check_disk(plan,args.storage,args.mode in ("backup","restore"))
    label = args.mode
    if (args.plan.parent/label).exists():
        label += "-"+args.log.name
    out = args.plan.parent/label
    out.mkdir()
    for p in [log,args.log/"cleanup.json"]:
        copyfile(p,out/p.name)
    receipt={"mode":args.mode,"run":args.log.name,"pid":clean["pid"],"remaining":0,"field_count":len(plan["fields"]),
             "plan_sha256":sha(args.plan.read_bytes()),"log_sha256":sha(log.read_bytes()),"foreign_sha256":plan["foreign_sha256"],
             "other_roles_sha256":plan["other_roles_sha256"]}
    save(args.plan.parent/(label+"实机回执.json"),receipt)
    print(f"{args.mode}: {len(plan['fields'])} exact target, {plan['foreign_count']} other P1, other roles unchanged, remaining=0")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(required=True)
    p=sub.add_parser("plan"); p.add_argument("storage",type=Path); p.add_argument("dest",type=Path); p.add_argument("archives",nargs="+",type=Path); p.set_defaults(action=create_plan)
    p=sub.add_parser("confirm"); p.add_argument("mode",choices=("backup","reclaim","verify","restore")); p.add_argument("storage",type=Path); p.add_argument("plan",type=Path); p.add_argument("log",type=Path); p.set_defaults(action=confirm)
    args=parser.parse_args(); args.action(args)
