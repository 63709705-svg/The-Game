"""在项目根目录使用随包 Python 运行。可选 --live 复查 Steam 双语正文。"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import html
import json
from pathlib import Path
import re
import time
import unicodedata
from urllib.error import URLError
from urllib.request import urlopen


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
PREVIOUS = ROOT / "MifaExpeditionArena/验收记录/原野双席献火与命名复核_20261209/命名"
OLD = json.loads((PREVIOUS / "参照_官方英简专名.json").read_text(encoding="utf-8"))["records"]
REGISTER = json.loads((PREVIOUS / "逐项命名核对.json").read_text(encoding="utf-8"))["逐项"]
SPEC = json.loads((HERE / "新核名称与出处.json").read_text(encoding="utf-8"))
CATALOG = next(ROOT.glob("秘法远征_策划资料包*/数据"))


def write(name, data):
    (HERE / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def event_url(key, language):
    return ("https://store.steampowered.com/events/ajaxgetadjacentpartnerevents/"
            f"?appid=2904000&count_after=1&count_before=0&lang_list={language}&gidevent={key}")


def fetch(task):
    key, language = task
    for attempt in range(3):
        try:
            with urlopen(event_url(key, language), timeout=18) as response:
                entries = json.load(response)["events"]
            break
        except (URLError, TimeoutError, ConnectionError):
            if attempt == 2:
                raise
            time.sleep(attempt + 1)
    data = next(e["announcement_body"] for e in entries if e["gid"] == key)
    assert data["language"] == language, (key, language)
    return task, html.unescape(re.sub(r"\[[^\]]*\]", "", data["body"])).casefold()


def norm(text):
    return "".join(char for char in unicodedata.normalize("NFKC", text).casefold() if char.isalnum())


def dedup_key(row):
    return norm(row["en"]), norm(row["zh_cn"])


def main(live):
    current = dict(REGISTER)
    for name in ("name_index.json", "art_name_extensions.json"):
        for row in json.loads((CATALOG / name).read_text(encoding="utf-8"))["records"]:
            if row["id"] in current:
                current[row["id"]] = dict(current[row["id"]], 项目名=row["new_name"])
    new = []
    seen = {dedup_key(r) for r in OLD}
    event_keys = {r["event_gid"] for r in SPEC["官方逐条"] if "event_gid" in r}
    docs = {}
    if live:
        tasks = [(key, language) for key in event_keys for language in (0, 6)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            docs.update(pool.map(fetch, tasks))
    for row in SPEC["官方逐条"]:
        en, zh = row["en"], row["zh_cn"]
        key = row["event_gid"]
        if live:
            assert row.get("en_search",en).casefold() in docs[(key, 0)], (en, key)
            assert row.get("zh_search",zh).casefold() in docs[(key, 6)], (zh, key)
        r = {k: row[k] for k in ("en","zh_cn","type","project_ids","scope")}
        event = SPEC["公告"][key]
        prefix = "https://steamcommunity.com/games/2904000/announcements/detail/" + event["announcement_gid"]
        r.update(source="开发者官方双语公告", source_key=key,
                 source_url_en=prefix + "?l=english", source_url_zh=prefix + "?l=schinese")
        if dedup_key(r) not in seen:
            new.append(r)
            seen.add(dedup_key(r))
    assert len(new) == len(SPEC["官方逐条"])
    merged = OLD + new
    complete = {id for r in new if r["scope"] == "专名或系统术语" for id in r["project_ids"]}
    for alias in SPEC["已收录词的新增登记关联"]:
        id = alias["project_id"]
        assert current[id]["参考原名"] == alias["project_en"]
        assert (norm(alias["old_en"]),norm(alias["old_zh"])) in {dedup_key(row) for row in OLD}
        if live:
            for field, lang in (("anchor_en", 0), ("anchor_zh", 6)):
                assert alias[field].casefold() in docs[(alias["event_gid"], lang)]
        complete.add(id)
    previous_covered = {id for id, row in REGISTER.items() if row["同对象可对上的官中名"]}
    exact, part = [], []
    new_keys = {dedup_key(r) for r in new}
    for id, row in current.items():
        original = row["项目名"]
        look = norm(original)
        for r in merged:
            canonical = r["zh_cn"]
            target = norm(canonical)
            if look == target:
                exact.append([id, original, r["en"], canonical])
            elif dedup_key(r) in new_keys and min(len(look), len(target)) >= 2 and (target in look or look in target):
                part.append([id, original, r["en"], canonical])
    delta = sorted(complete - previous_covered)
    write("合并后官方英简参照.json", {"records":merged})
    write("净增与全登记名复扫.json", {
        "上一批官方英简记录":len(OLD),"新增官方英简记录":len(new),"合并官方英简记录":len(merged),
        "扫描登记名数":len(current),"新增可对应ID":delta,"新增可对应ID数":len(delta),
        "净增ID按旧表类别":dict(Counter(current[id]["类别"] for id in delta)),
        "旧表已有官中对应行":len(previous_covered),"已核登记行并集":len(previous_covered|complete),
        "全参照与全部登记名完全同名":exact,"新增词与全部登记双向包含（含普通术语）":part,
        "辅助项目":SPEC["辅助及未决"], "复核说明":"类别和项目行按上批逐项表，460个命名台账条目取当前原件，另含12个页面。系列名、作用说明和玩家资料均不算完整卡名。"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    main(parser.parse_args().live)
