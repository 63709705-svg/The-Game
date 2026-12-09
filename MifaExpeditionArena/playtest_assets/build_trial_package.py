"""Package the offline Y3 editor playtest with a clean, distinct project identity."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import uuid
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
PROJECT_DIRS = {"archive", "custom", "editor_table", "global_script", "global_trigger",
                "maps", "playtest_assets", "plugins", "store_all"}
SKIP_DIRS = {"__pycache__", ".log", ".git", "lock"}


def members():
    for path in sorted(ROOT.iterdir()):
        if path.is_file():
            if path.name in {"Playtest.ps1", "开始单人试玩.cmd", "header.project"} or path.suffix in {".json", ".py"}:
                yield path
        elif path.name in PROJECT_DIRS:
            for current, dirs, files in os.walk(path):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
                for name in sorted(files):
                    if not name.startswith(".") and name != "archive_storage.json" and not name.endswith((".pyc", ".log")):
                        yield Path(current) / name


def build(output):
    output.parent.mkdir(parents=True, exist_ok=True)
    source_header = json.loads((ROOT / "header.project").read_text(encoding="utf-8-sig"))
    # A consistent preview identity keeps saves across updates at the same path.
    seed = "mifa-local-trial/" + str(source_header["project_id"])
    header = dict(source_header, project_id=uuid.uuid5(uuid.NAMESPACE_OID, seed).int >> 2)
    readme = ("苔灯原野 · 本机单人试玩候选（占位资源）\n\n"
              "需要已安装 Y3 2.0 的 Windows 电脑。完整解压到可写目录，进入 MifaExpeditionArena，双击「开始单人试玩.cmd」。\n"
              "在营地选角色后点「开始远征」。WASD 或右键移动，术式自动施放。升级时点选卡牌，结算后返回营地。\n"
              "本项目的账号进度保存在解压后的工程。继续上次进度时从同一目录启动。\n"
              "非标准安装可将 Y3_GAME_DIR 设置为 Y3 游戏目录。\n")
    manifest = {}
    # Create alongside the delivery file to inherit its directory's read ACL.
    candidate = output.with_name(f".trial-{uuid.uuid4().hex}.zip")
    try:
        with ZipFile(candidate, "x", compression=ZIP_DEFLATED, compresslevel=4) as z:
            z.writestr("试玩说明.txt", readme.encode("utf-8-sig"))
            for path in members():
                rel = (Path(ROOT.name) / path.relative_to(ROOT)).as_posix()
                data = path.read_bytes()
                if path == ROOT / "header.project":
                    data = (json.dumps(header, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                z.writestr(rel, data)
                manifest[rel] = hashlib.sha256(data).hexdigest()
            z.writestr("资源与文件清单.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        with ZipFile(candidate) as z:
            if z.testzip() is not None:
                raise ValueError("ZIP integrity check failed")
        os.replace(candidate, output)
    finally:
        candidate.unlink(missing_ok=True)
    return len(manifest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(f"{args.output} ({build(args.output)} project files)")
