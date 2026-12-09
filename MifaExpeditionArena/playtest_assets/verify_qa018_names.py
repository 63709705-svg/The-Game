"""QA_018: resolve source names, inspect design/game text, retain every match and its disposition."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
from html import unescape
import json
from pathlib import Path
import re
import sys
import unicodedata


PROJECT = Path(__file__).resolve().parents[1]
PACK = PROJECT.parent / "秘法远征_策划资料包_20261028"
URL = re.compile(r"""https?://[^\s<>"'）)，。；、|\]]+""", re.I)
WORD = re.compile(r"[A-Za-z0-9_.]+")
TRANSLATE = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "–": "-", "—": "-", "‑": "-", "‐": "-"})
SEP = re.compile(r"[\s_-]+")
MARKUP = re.compile(r'!?\[([^]\n]*)\]\((?:[^()\n]|\([^()\n]*\))*\)|</?[a-zA-Z][^<>\n]*>|\*{1,3}|__|(?<![A-Za-z0-9])_(?=\S)|(?<=\S)_(?![A-Za-z0-9])|~~|\x60+|&#?(?:\w+);')


def read(file):
    return file.read_text(encoding="utf-8-sig")


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def normalized(s):
    return unicodedata.normalize("NFKC", s).translate(TRANSLATE)


def key(s):
    return SEP.sub(" ", normalized(s)).casefold().strip()


def normalized_positions(s):
    """Keep match columns in the delivered text even for full-width or compatibility glyphs."""
    parts, offsets = [], []
    for n, char in enumerate(s):
        replacement = normalized(char)
        parts.append(replacement)
        offsets.extend([n] * len(replacement))
    return "".join(parts), offsets


def dictionary(pack):
    names = {}
    counts = Counter()

    def add(name, new_names, identity, source):
        if not name or "正式名称待核" in name:
            return
        rec = names.setdefault(key(name), {"term": name, "ids": set(), "project_names": set(), "sources": set(), "forms": set()})
        rec["forms"].add(name)
        if identity:
            rec["ids"].add(identity)
        rec["project_names"].update(n for n in new_names if n and n != "—")
        rec["sources"].add(source)

    def register(term, replacements, identity, source):
        if not term or "正式名称待核" in term:
            return
        counts[source.split("#")[0]] += 1
        add(term, replacements, identity, source)
        # The original source explicitly lists alternative names separated by a slash.
        if " / " in term:
            for part in term.split(" / "):
                add(part.strip(), replacements, identity, source)
        if identity.startswith("BS_") and "," in term:
            add(term.split(",", 1)[0].strip(), replacements, identity, source)

    table = pack / "参考资料/04_名称对照总表.md"
    for line_no, line in enumerate(read(table).splitlines(), 1):
        cols = [part.strip() for part in line.strip("|").split("|")]
        if line.startswith("|") and len(cols) >= 5 and re.fullmatch(r"(?:[A-Za-z]+_)+[A-Za-z0-9_]+", cols[0]):
            if cols[2] not in {"", "—", "－", "-", "无（原创）", "无"} and cols[4] != "D":
                register(cols[2], [cols[3]], cols[0], f"{table.name}#L{line_no}")
    data = pack / "数据"
    for filename, branch in [("combat_catalog", "items"), ("system_catalog", "entries"), ("world_catalog", "records"),
                             ("name_index", "records"), ("art_name_extensions", "records"), ("art_requirements", "source_mapping")]:
        rows = json.loads(read(data / (filename + ".json")))[branch]
        for idx, row in enumerate(rows):
            register(row.get("source_name"), row.get("plan_new_names", [row.get("new_name")]),
                     row.get("id") or row["source_id"], f"{filename}.json#/{branch}/{idx}/source_name")
    # Product titles have no gameplay entity ID. The Chinese title is the research bibliography title;
    # the English one is the original game's name, retained in the art/source metadata (with/without "The").
    register("咒语旅团", ["秘法远征"], "D_TITLE_001", "参考资料/01_公开资料来源与版本.md#L1")
    media = json.loads(read(data / "art_requirements.json"))["reference_media"]
    title_row = next(i for i, row in enumerate(media) if row["name"].startswith("The Spell Brigade - "))
    for name in ("The Spell Brigade", "Spell Brigade"):
        register(name, ["秘法远征"], "D_TITLE_001", f"art_requirements.json#/reference_media/{title_row}/name")
    assert all(len(names[key(n)]["sources"]) >= 1 for n in ("Reginald", "咒语旅团", "Bouncing Bomb", "Shield Crab", "Sol’phish"))
    return {k: {field: sorted(v) if isinstance(v, set) else v for field, v in row.items()}
            for k, row in sorted(names.items())}, dict(sorted(counts.items()))


class Matcher:
    def __init__(self, terms):
        self.terms = terms
        latin, other = [], []
        self.lookup = {}
        for canonical, row in sorted(terms.items(), key=lambda pair: -len(pair[0])):
            # Slugs, case changes and closed compounds should still be found. Alphanumeric boundaries
            # keep Ice from matching Notice. Chinese characters directly adjoining English are allowed.
            parts = SEP.split(normalized(row["term"]).strip())
            expression = r"[\s_-]*".join(re.escape(p) for p in parts)
            (latin if row["term"][0].isascii() else other).append(expression)
            self.lookup.setdefault(SEP.sub("", canonical), canonical)
        self.pattern = re.compile(r"(?<![a-z0-9])(?:" + "|".join(latin) + r")(?![a-z0-9])|" + "|".join(other), re.I | re.ASCII)

    def matches(self, text):
        norm, offsets = normalized_positions(text)
        for match in self.pattern.finditer(norm):
            start, end = offsets[match.start()], offsets[match.end() - 1] + 1
            yield start, end, self.terms[self.lookup[SEP.sub("", match.group().casefold())]]


def strings(value, path=()):
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for name, child in value.items():
            yield from strings(child, (*path, name))
    elif isinstance(value, list):
        for idx, child in enumerate(value):
            yield from strings(child, (*path, str(idx)))


def markdown_text(lines):
    """Visible spans retain physical line/column. Table cells form independent text blocks."""
    chunks = []
    def render(parts):
        chars, coords = [], []
        for ln, column, raw in parts:
            if chars:
                chars.append(" "); coords.append((ln, column))
            cur = 0
            for token in MARKUP.finditer(raw):
                value = raw[cur:token.start()]
                chars.extend(value); coords.extend((ln, column+i) for i in range(cur, token.start()))
                if token.group(1) is not None:
                    # Recursively strip styling inside a link's visible label, while dropping its target.
                    label, positions = render([(ln, column+token.start(1), token.group(1))])
                    chars.extend(label); coords.extend(positions)
                elif token[0].startswith("&"):
                    value = unescape(token[0])
                    chars.extend(value); coords.extend([(ln, column+token.start())]*len(value))
                cur = token.end()
            chars.extend(raw[cur:]);coords.extend((ln, column+i) for i in range(cur, len(raw)))
        return "".join(chars), coords
    for ln, line in enumerate(lines, 1):
        stripped = line.strip()
        standalone = (not stripped or stripped.startswith(("#", "|", "- ", "> ", "* ")) or
                      re.match(r"\d+\.\s", stripped))
        if standalone and chunks:
            yield render(chunks)
            chunks = []
        if stripped.startswith("|"):
            for cell in re.finditer(r"(?<=\|)(?:\\\||[^|])+(?=\|)", line):
                yield render([(ln, cell.start(), cell[0])])
        elif standalone:
            if stripped:
                yield render([(ln, 0, line)])
        else:
            chunks.append((ln, 0, line))
    if chunks:
        yield render(chunks)


def design_text(pack):
    for file in sorted(pack.rglob("*")):
        if not file.is_file():
            continue
        rel = file.relative_to(pack)
        source = f"{pack.name}/{rel.as_posix()}"
        if file.suffix in {".md", ".txt"}:
            category = "reference" if rel.parts[0] == "参考资料" else "design_doc"
            lines = read(file).splitlines()
            for n, line in enumerate(lines, 1):
                if line:
                    yield {"source": source, "location": f"L{n}", "category": category, "text": line}
            if category == "design_doc":
                for text, coords in markdown_text(lines):
                    if coords and (coords[0][0] != coords[-1][0] or
                                   lines[coords[0][0]-1][coords[0][1]:coords[-1][1]+1] != text):
                        yield {"source": source, "location": f"L{coords[0][0]}", "category": "design_rendered",
                               "text": text, "_coords": coords, "_lines": lines}
        elif rel.parts[0] == "数据" and file.suffix == ".json":
            for path, value in strings(json.loads(read(file))):
                if value:
                    pointer = "/" + "/".join(p.replace("~", "~0").replace("/", "~1") for p in path)
                    yield {"source": source, "location": pointer, "category": "design_data", "text": value}


def data_context(record):
    filename = Path(record["source"]).name
    path = record["location"].split("/")[1:]
    if not path:
        return None
    field = next((p for p in reversed(path) if not p.isdigit()), "")
    if field in {"source_name", "source_parent_name", "starter_spell_source", "original_path"}:
        return "source_mapping", "原名或原始来源字段，供内容追溯"
    if field in {"id", "parent_id", "source_id", "requirement_id", "asset_family", "content_id", "content_ids",
                 "plan_ids", "parent_plan_ids", "dependencies", "requirement_ids", "parent_requirement_ids"}:
        return "technical", "稳定的内部标识字段"
    if "known_values" in path and field in {"stat", "rarity_order", "effect_key", "wizard_unlock_route", "affects"}:
        return "technical", "来源目录中的统计键、内部枚举或参考效果标签"
    if filename == "art_requirements.json":
        if path[0] == "reference_media" and field in {"name", "source_values", "source_headers", "note", "links", "source_sheet", "source_status"}:
            return "source_mapping", "原始参考媒体索引中的引文或来源列"
        if path[0] == "source_mapping" and field in {"source_values", "source_headers", "source_sheet", "reason", "row_semantics"}:
            return "source_mapping", "原始美术资料的逐行摘录或匹配说明"
    if field in {"unknowns", "blockers", "action"} and re.search(r"历史|源表|来源|同义|关系|是否为同一|继承的具体迁移规则", record["text"]):
        return "source_mapping", "内部来源交叉核对中明确标记的历史别名或待核关系"
    return None


def docs_technical(record, start, end):
    text = record["text"]
    token = next((m.group() for m in WORD.finditer(text) if m.start() <= start and m.end() >= end), "")
    if token in {"total_damage_multiplier", "damage_split_count", "damage_ticks_per_second", "armor_function", "negative_armor_rule",
                 "damage_floor", "armor_cap", "required_gold", "current_gold", "missing_gold", "UI_LOBBY", "REQ_UI_LOBBY",
                 "lobby.ready", "lobby.wait", "lobby.rule_changed", "upgrade.reroll", "revive.ready"}:
        return "technical", "当地行引用技术字段、稳定页面 ID 或文案键"
    if text[start:end].lower() == "armor" and any(m.start() <= start and end <= m.end() for m in re.finditer(r"armor/\(armor\+常数\)", text)):
        return "technical", "护甲算式中的变量"
    if text[max(0, start-1):end+1] == "{damage}":
        return "technical", "模板会将该占位符替换为伤害数值"
    if token == "Spells" and "Spells/术式ID" in text and "路径" in text:
        return "technical", "资源目录路径"
    if token == "Lobby" and "关卡状态依次为 Lobby、Loading、Ready" in text:
        return "technical", "关卡状态机的内部英文枚举"
    return None


def verdict(record, start, end, term, urls):
    category = record["category"]
    if any(a <= start and end <= b for a, b in urls):
        return "url", "原名仅位于链接地址内"
    if "runtime_input" in record:
        return "unresolved", "原生采样的实际显示文本命中"
    if category == "reference":
        return "source_mapping", "参考资料的考据、引文或名称对照"
    if category == "design_data":
        allowed = data_context(record)
        if allowed:
            return allowed
    if category in {"design_doc", "design_rendered"}:
        allowed = docs_technical(record, start, end)
        if allowed:
            return allowed
    if category in {"lua_internal", "eca_literal"} and record.get("certainty") == "technical":
        return "technical", "提取器按真实参数或字段用途确定其内部使用：" + record["reason"]
    if category in {"lua_candidate", "lua_debug"} and record.get("_review"):
        return "technical", record["_review"]
    return "unresolved", "潜在可见原名，需要核实文本用途"


def scan(records, matcher, destination):
    counts, statuses, files = Counter(), Counter(), set()
    per_category = defaultdict(Counter)
    with destination.open("w", encoding="utf-8", newline="\n") as out, destination.with_name("动态模板.jsonl").open("w", encoding="utf-8", newline="\n") as dynamic:
        for record in records:
            text, category = record["text"], record["category"]
            counts[category] += 1
            files.add(record["source"])
            urls = [m.span() for m in URL.finditer(text)]
            if record.get("certainty") == "dynamic":
                dynamic.write(json.dumps(record, ensure_ascii=False) + "\n")
            for start, end, term in matcher.matches(text):
                coords = record.get("_coords")
                location = record["location"]
                if coords:
                    a, b = coords[start], coords[end-1]
                    if a[0] == b[0] and record["_lines"][a[0]-1][a[1]:b[1]+1] == text[start:end]:
                        continue  # Exactly this source occurrence was already scanned on its own physical line.
                    location = f"L{a[0]}:{a[1]+1}..L{b[0]}:{b[1]+1}"
                status, reason = verdict(record, start, end, term, urls)
                statuses[status] += 1
                per_category[category][status] += 1
                loc = {k: v for k, v in record.items() if k != "text" and not k.startswith("_")}
                if record.get("reason"):
                    loc["extraction_reason"] = record["reason"]
                loc.update(location=location, offset=start + 1, matched=text[start:end], term=term["term"], ids=term["ids"],
                           project_names=term["project_names"], status=status, reason=reason,
                           context=text[max(0, start-90):end+90])
                out.write(json.dumps(loc, ensure_ascii=False) + "\n")
    return {"files": sorted(files), "text_counts": dict(sorted(counts.items())), "dispositions": dict(sorted(statuses.items())),
            "by_category": {k: dict(sorted(v.items())) for k, v in sorted(per_category.items())}}


def probes(matcher):
    def outcomes(text, category="design_doc", location="L1"):
        row = {"source": "probe", "location": location, "category": category, "text": text}
        urls = [m.span() for m in URL.finditer(text)]
        return [verdict(row, a, b, term, urls)[0] for a, b, term in matcher.matches(text)]
    assert outcomes("见[来源](https://example.org/Magic_Missile)，此处叫 Reginald。") == ["url", "unresolved"]
    assert outcomes("技能“咒语旅团”") == ["unresolved"]
    assert outcomes("Ｓｏｌ’ｐｈｉｓｈ") == ["unresolved"]
    assert outcomes("The SPELL Brigade / magicmissile") == ["unresolved", "unresolved"]
    assert outcomes("Reginald", "design_data", "/items/0/source_name") == ["source_mapping"]
    assert outcomes("Reginald", "design_data", "/items/0/new_name") == ["unresolved"]
    assert outcomes("notice") == []
    paragraphs = ["[Re**gi**](https://example.org)nal<span>d</span>", "", "Magic", "Missile", "| Magic | Missile |"]
    texts = [s for s, _ in markdown_text(paragraphs)]
    assert [t["term"] for s in texts for _, _, t in matcher.matches(s)] == ["Reginald", "Magic Missile"]


def compare_fixes(manifest, workspace, matcher):
    results = []
    for example in json.loads(read(manifest)):
        source = workspace / example["source"]
        locator = example["location"]
        if locator.startswith("/"):
            current = json.loads(read(source))
            for part in locator[1:].split("/"):
                part = part.replace("~1", "/").replace("~0", "~")
                current = current[int(part)] if isinstance(current, list) else current[part]
        else:
            current = read(source).splitlines()[int(locator.removeprefix("L")) - 1]
        record = {k: example[k] for k in ("source", "location", "category")}
        item = dict(record, old_evidence=example["old_evidence"], before=example["before"], after=current)
        for label in ("before", "after"):
            text = item[label]
            spans = [m.span() for m in URL.finditer(text)]
            dispositions = []
            for a, b, term in matcher.matches(text):
                status, reason = verdict(dict(record, text=text), a, b, term, spans)
                dispositions.append({"term": term["term"], "matched": text[a:b], "ids": term["ids"],
                                     "status": status, "reason": reason})
            item[label + "_hits"] = dispositions
        item["pass"] = any(hit["status"] == "unresolved" for hit in item["before_hits"]) and not any(
            hit["status"] == "unresolved" for hit in item["after_hits"])
        results.append(item)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--project", type=Path, default=PROJECT)
    parser.add_argument("--pack", type=Path, default=PACK)
    parser.add_argument("--design-only", action="store_true")
    parser.add_argument("--runtime-text", action="append", default=[], type=Path,
                        help="UTF-8 JSONL of source/location/category/text fields from an observed game UI")
    parser.add_argument("--compare-fixes", type=Path, help="strictly rescan preserved old values and their current source fields")
    args = parser.parse_args()
    terms, origins = dictionary(args.pack)
    matcher = Matcher(terms)
    probes(matcher)
    project = args.project.resolve()
    reviewed = json.loads(read(Path(__file__).with_name("qa018_reviewed_literals.json")))
    @lru_cache(maxsize=256)
    def lines(source):
        return read(project / source).splitlines()

    def inputs():
        yield from design_text(args.pack)
        if not args.design_only:
            from qa018_game_text import iter_game_text, self_test
            self_test()
            for item in iter_game_text(project):
                rel = item["source"]
                if item["category"] in {"lua_candidate", "lua_debug"} and rel.startswith("maps/EntryMap/script/"):
                    n, col = map(int, item["location"].split(":"))
                    raw = lines(rel)[n-1].strip() + "\n" + str(col) + "\n" + item["text"]
                    digest = hashlib.sha256(raw.encode()).hexdigest()
                    match = reviewed["files"].get(rel.removeprefix("maps/EntryMap/script/"), {}).get(digest)
                    if match:
                        item = dict(item, _review=reviewed["reasons"][match[1]])
                yield dict(item, source=project.name + "/" + rel)
        for raw in args.runtime_text:
            for n, line in enumerate(read(raw).splitlines(), 1):
                if line.strip():
                    row = json.loads(line)
                    if not all(isinstance(row.get(k), str) for k in ["source", "location", "category", "text"]):
                        raise ValueError(f"{raw}:{n}: missing text/source/location/category")
                    yield dict(row, runtime_input=raw.name)
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "词典.json", {"source_record_counts": origins, "unique_terms": len(terms), "terms": list(terms.values())})
    result = scan(inputs(), matcher, args.output / "逐项命中.jsonl")
    result.update(unique_terms=len(terms), source_record_counts=origins, runtime_inputs=[p.name for p in args.runtime_text],
                  design_only=args.design_only, self_checks="passed")
    result["pass"] = not result["dispositions"].get("unresolved")
    if args.compare_fixes:
        fixes = compare_fixes(args.compare_fixes, project.parent, matcher)
        write_json(args.output / "修复对照.json", fixes)
        result["fix_comparisons"] = len(fixes)
        result["pass"] = result["pass"] and bool(fixes) and all(fix["pass"] for fix in fixes)
    write_json(args.output / "扫描汇总.json", result)
    print(json.dumps({"pass": result["pass"], "files": len(result["files"]), "terms": len(terms),
                      "units": sum(result["text_counts"].values()), "hits": result["dispositions"]}, ensure_ascii=False))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
