import json
import posixpath
import re
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SOURCE = ROOT / "秘法远征_策划资料包_20261028"
MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def sheet_rows(book, title):
    sheets = ET.fromstring(book.read("xl/workbook.xml")).iter(MAIN + "sheet")
    key = next(s.attrib[RID] for s in sheets if s.get("name") == title)
    links = ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))
    target = next(link.attrib["Target"] for link in links if link.get("Id") == key)
    path = posixpath.normpath(posixpath.join("xl", target)).lstrip("/")
    strings = ["".join(t.text or "" for t in si.iter(MAIN + "t"))
               for si in ET.fromstring(book.read("xl/sharedStrings.xml"))]
    records = {}
    for row in ET.fromstring(book.read(path)).iter(MAIN + "row"):
        if int(row.get("r")) < 8:
            continue
        values = {}
        for cell in row.iter(MAIN + "c"):
            col = cell.attrib["r"].rstrip("0123456789")
            raw = cell.findtext(MAIN + "v", "")
            values[col] = strings[int(raw)] if raw and cell.get("t") == "s" else raw
        if not values.get("A"):
            continue
        assert values["A"] not in records, (title, values["A"])
        records[values["A"]] = values
    return records


def read_source(name):
    return json.loads((SOURCE / "数据" / name).read_text(encoding="utf-8-sig"))


def inspect():
    art = read_source("art_requirements.json")
    by_content = {}
    with ZipFile(SOURCE / "美术资源" / "秘法远征_策划与美术制作总表.xlsx") as book:
        needs = sheet_rows(book, "制作需求")
        delivery = sheet_rows(book, "进度交付")
        costumes = sheet_rows(book, "外观候选")
    assert set(needs) == set(delivery) == {r["requirement_id"] for r in art["requirements"]}
    assert len(needs) == len(art["requirements"]) == 347
    for item in art["requirements"]:
        key = item["requirement_id"]
        cols = {"B": "content_id", "D": "new_name", "E": "scope", "H": "asset_family",
                "I": "reuse", "M": "acceptance"}
        assert all(needs[key][c] == item[field] for c, field in cols.items()), key
        assert item["content_id"] not in by_content
        by_content[item["content_id"]] = item
    scope = Counter(r["scope"] for r in art["requirements"])
    assert scope == {"基线": 330, "候选": 17}
    skins = {r["id"]: r for r in art["skin_candidates"]}
    assert set(skins) == set(costumes) and len(skins) == len(art["skin_candidates"]) == 106
    assert not set(skins).intersection(by_content)
    for key, skin in skins.items():
        cols = {"B": "new_name", "C": "parent_id", "F": "asset_family", "K": "source_id"}
        assert all(costumes[key][c] == skin[field] for c, field in cols.items()), key
        assert by_content[skin["parent_id"]]["kind"] == "character"
    provenance = {r["id"]: r for r in read_source("combat_catalog.json")["items"]}
    provenance.update({r["id"]: r for r in read_source("world_catalog.json")["records"]})
    register = (HERE / "代表组与通过条件.md").read_text(encoding="utf8")
    selected = {}
    groups = {}
    for line in register.splitlines():
        if not line.startswith("| 16."):
            continue
        batch, items, reuse, values, acceptance = [c.strip() for c in line.strip("|").split("|")]
        ids = re.findall(r"\b[A-Z]{2}_\d{3}\b", items)
        assert batch not in groups and ids and all([reuse, values, acceptance])
        outputs = []
        for key in ids:
            assert key not in selected, (selected.get(key), batch, key)
            selected[key] = batch
            if key in skins:
                record = skins[key]
                outputs.append({name: record[name] for name in ("id","parent_id","new_name","asset_family","source_id")})
            else:
                record = by_content[key]
                entry = {k: record[k] for k in ("content_id","requirement_id","new_name","asset_family","reuse","dependencies")}
                assert all(dependency in by_content for dependency in entry["dependencies"]), key
                ref = provenance.get(key)
                if ref:
                    entry["目录数值"] = ref.get("known_values", {})
                    entry["目录缺值"] = ref.get("unknowns", [])
                outputs.append(entry)
        groups[batch] = {"主项": outputs, "复用及规则": reuse, "采用与待核": values, "通过条件": acceptance}
    assert sorted(k.split()[0] for k in groups) == [f"16.{i}" for i in range(1,8)]
    assert all((HERE / u).exists() for u in re.findall(r"\]\(([^)]+)\)", register) if u != "选组复核.json")
    return {"原需求合计": len(needs), "原需求分类": scope, "独立外观候选": len(skins),
            "本次选组独立编号数": len(selected), "代表组": groups}


if __name__ == "__main__":
    result = inspect()
    (HERE / "选组复核.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(result["原需求分类"], result["独立外观候选"], len(result["代表组"]), result["本次选组独立编号数"])
