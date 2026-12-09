"""Prepare a private Y3 project and native slot 2 for the account-capacity playtest."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def prepare(*, empty=False, parent=None, restart_only=False):
    source = Path(__file__).resolve().parent.parent
    original_archive = source / "archive/archive_storage.json"
    # The Windows editor and the preparer may have different launch tokens.
    # Inherit the user's normal temp-directory access for this synthetic project.
    if parent is None:
        parent = Path(tempfile.gettempdir()).resolve() / ("MifaCapacity-" + uuid4().hex)
        parent.mkdir()
    project = parent / source.name
    skip_common = shutil.ignore_patterns(
        "archive_storage.json", "验收记录", ".log", "__pycache__", "lock",
        ".mifa-capacity-fixture.json", ".mifa-clean-playtest.json",
    )
    def ignore(folder, names):
        skipped = set(skip_common(folder, names))
        if restart_only:
            folder = Path(folder)
            if folder == source / "maps/EntryMap/script":
                skipped.update(n for n in names if n.endswith("_check.lua") and n != "mifa_restart_check.lua")
            if folder == source / "playtest_assets":
                skipped.update(n for n in names if n.startswith(("test_", "verify_"))
                               and n not in {"verify_restart_ten.py", "verify_round.py", "verify_account_storage.py"})
        return skipped
    shutil.copytree(source, project, ignore=ignore)
    portable_python = source.parent / "tools/python"
    if (portable_python / "python.exe").is_file():
        shutil.copytree(portable_python, parent / "tools/python")

    # Editor tests locate the archive by project path. Give this copy its own
    # project ID as well, so it cannot share a project identity with the source.
    header_path = project / "header.project"
    header = json.loads(header_path.read_text(encoding="utf-8-sig"))
    header["project_id"] = uuid4().int >> 2
    write_json(header_path, header)
    if empty:
        # Create the empty native table under the launcher's account. The
        # editor may run under a different Windows token when it saves.
        write_json(project / "archive/archive_storage.json", {
            "test_account1": {"archive": {"2": {"data_type": 4, "data_value": "{}"}},
                              "platform_prop": {}, "role_id": 1}
        })
        write_json(project / ".mifa-clean-playtest.json", {"project_id": header["project_id"]})
        return project
    fields = {f"MifaCapacitySeed{i:04d}": "fixture" for i in range(1, 361)}
    fields["MifaCapacityTestPermit"] = "isolated-slot2-v1"
    fixture = {"test_account1": {"archive": {"2": {
        "data_type": 4, "data_value": json.dumps(fields, separators=(",", ":")),
    }}, "platform_prop": {}, "role_id": 1}}
    write_json(project / "archive/archive_storage.json", fixture)
    write_json(project / ".mifa-capacity-fixture.json", {
        "project_id": header["project_id"], "slot": 2, "initial_fields": len(fields),
        "source_archive_sha256": hashlib.sha256(original_archive.read_bytes()).hexdigest(),
    })
    return project


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--empty", action="store_true", help="prepare an independent ordinary project with no seed transactions")
    print(prepare(empty=parser.parse_args().empty))
