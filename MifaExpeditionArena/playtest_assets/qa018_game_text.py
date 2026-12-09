"""Extract MP_001 player text and its provenance without executing map code.

Lua expressions that cannot be folded are source locations for a runtime check.
Unbound localization rows and editor object names are candidates, not a claim
that every imported SDK template appears in the expedition.
"""
from bisect import bisect_right
from collections import defaultdict
import json
from html.parser import HTMLParser
from pathlib import Path
import re
from typing import NamedTuple


def entry(source, location, category, text, certainty, reason):
    return dict(source=source, location=location, category=category, text=text,
                certainty=certainty, reason=reason)


class Token(NamedTuple):
    kind: str
    value: str
    offset: int


LEX = re.compile(
    r"--(?:\[(?P<ce>=*)\[.*?\](?P=ce)\]|[^\r\n]*)|"
    r"(?P<long>\[(?P<le>=*)\[.*?\](?P=le)\])|"
    r'''(?P<short>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|'''
    r"(?P<word>[a-zA-Z_]\w*)|(?P<number>\d+(?:\.\d+)?(?!\.))|"
    r"(?P<ws>\s+)|(?P<symbol>\.\.\.|\.\.|.)", re.S)
ESCAPE = re.compile(r"\\(?:z\s*|u\{[0-9a-fA-F]+\}|x[0-9a-fA-F]{2}|[0-9]{1,3}|\r\n|.)", re.S)
ESCAPES = dict(a="\a", b="\b", f="\f", n="\n", r="\r", t="\t", v="\v",
               **{"\r\n": "\n", "\r": "\n", "\n": "\n"})


def decode_short(raw):
    out = bytearray()
    pos = 1
    for m in ESCAPE.finditer(raw, 1, len(raw)-1):
        out.extend(raw[pos:m.start()].encode())
        code = m[0][1:]
        if code[0] == "x":
            out.append(int(code[1:], 16))
        elif code[0].isdigit():
            out.append(int(code))
        elif code.startswith("u{"):
            out.extend(chr(int(code[2:-1], 16)).encode())
        elif code[0] != "z":
            out.extend(ESCAPES.get(code, code).encode())
        pos = m.end()
    out.extend(raw[pos:-1].encode())
    # A Lua literal may contain arbitrary bytes; never drop valid neighbouring text.
    return out.decode("utf-8", errors="surrogateescape")


def lex(body):
    for m in LEX.finditer(body):
        raw = m[0]
        if raw.startswith("--") or m["ws"]:
            continue
        if m["short"]:
            yield Token("string", decode_short(raw), m.start())
        elif m["long"]:
            width = len(m["le"])+2
            yield Token("string", re.sub(r"^\r?\n", "", raw[width:-width]), m.start())
        else:
            yield Token("word" if m["word"] else "number" if m["number"] else "symbol", raw, m.start())


PAIRS = {"(": ")", "[": "]", "{": "}"}
SINKS = {"set_text": 0, "set_name": 0, "set_title": 0, "set_tooltip": 0,
         "set_placeholder": 0, "display_info": 0, "display_message": 1,
         "show_msg_to_role": 1, "show_tips_text": 1, "api_show_text": 2}
DISPLAY_FIELDS = {"name", "title", "description", "desc", "label", "note", "caption", "tooltip", "text"}
DEBUG_MODULE = re.compile(r"(?:^|_)(?:check|fixture|probe|study|test|pilot|capture)(?:_|$)")
TECH_VALUE = re.compile(r"(?:[A-Z]{2,6}_\d+(?:\.[\w.-]+)?|mifa_[\w.]+|GameHUD(?:\.[\w.]+)?|"
                        r"[\w/.-]+\.(?:lua|json|png|tga|fbx|wav|anim)|[0-9a-fA-F-]{32,36})\Z", re.I)
DIAGNOSTIC = {"record", "assert", "error", "require", "print", "info", "warn", "debug", "traceback"}


def split_top(tokens, delimiter):
    depth = start = 0
    for i, tok in enumerate(tokens):
        if tok.kind != "symbol":
            continue
        if tok.value in PAIRS:
            depth += 1
        elif tok.value in PAIRS.values():
            depth -= 1
        elif not depth and tok.value == delimiter:
            yield tokens[start:i]
            start = i+1
    yield tokens[start:]


def matching(tokens):
    ends, stack = {}, []
    for i, t in enumerate(tokens):
        if t.kind != "symbol":
            continue
        if t.value in PAIRS:
            stack.append((i, PAIRS[t.value]))
        elif stack and t.value == stack[-1][1]:
            left, _ = stack.pop()
            ends[left] = i
    return ends


def fold(tokens, constants):
    """Fold pure, constant display expressions only; partial templates retain an explicit marker."""
    if not tokens:
        return "{…}", False
    parts = list(split_top(tokens, ".."))
    if len(parts)>1:
        values = [fold(part, constants) for part in parts]
        return "".join(v for v, _ in values), all(ok for _, ok in values)
    if len(tokens)==1:
        t = tokens[0]
        if t.kind in ("string", "number"):
            return t.value, True
        if t.kind=="word" and t.value in constants:
            return constants[t.value], True
        return "{…}", False
    values = [t.value for t in tokens]
    pairs = matching(tokens)
    if tokens[0].kind=="symbol" and values[0]=="(" and pairs.get(0)==len(tokens)-1:
        return fold(tokens[1:-1], constants)
    if values[:4] == ["table",".","concat","("] and pairs.get(3)==len(tokens)-1:
        args = list(split_top(tokens[4:-1], ","))
        if 1 <= len(args) <= 2 and args[0] and args[0][0].value=="{" and args[0][-1].value=="}":
            sep, fixed = fold(args[1], constants) if len(args)==2 else ("", True)
            items = [fold(p, constants) for p in split_top(args[0][1:-1], ",") if p]
            return sep.join(v for v, _ in items), fixed and all(ok for _, ok in items)
    template = None
    if values[:4] == ["string",".","format","("] and pairs.get(3)==len(tokens)-1:
        args = list(split_top(tokens[4:-1], ","))
        template, args = args[0], args[1:]
    else:
        for i in range(1, len(values)-2):
            if values[i:i+3]==[":","format","("] and pairs.get(i+2)==len(tokens)-1:
                template=tokens[:i]
                args=list(split_top(tokens[i+3:-1], ",")) if tokens[i+3:-1] else []
                break
    if template is not None:
        fmt, fixed = fold(template, constants)
        if not fixed:
            return fmt, False
        substitutions = iter([fold(a, constants) for a in args])
        def fill(m):
            nonlocal fixed
            if m[0]=="%%":
                return "%"
            val, resolved=next(substitutions, ("{…}",False))
            if m[0]=="%s" and resolved:
                return val
            fixed=False
            return "{…}"
        return re.sub(r"%[-+ #0\d.]*[a-zA-Z%]",fill,fmt), fixed
    return "{…}", False


def printable(text):
    return text.encode("utf-8",errors="surrogateescape").decode("utf-8",errors="replace")


def iter_lua_text(source, body):
    tokens=list(lex(body))
    ends=matching(tokens)
    starts={end:begin for begin,end in ends.items()}
    newlines=[m.start() for m in re.finditer("\n",body)]
    source=str(source).replace("\\","/")
    debug=bool(DEBUG_MODULE.search(Path(source).stem))
    def item(t,category,text,certainty,why):
        line=bisect_right(newlines,t.offset)
        col=t.offset-(newlines[line-1] if line else -1)
        if debug and certainty!="technical":
            category,certainty,why="lua_debug","candidate","development/test module; "+why
        text=printable(text)
        return entry(source,f"{line+1}:{col}",category,
                     text if certainty=="technical" else displayed(text),certainty,why)
    # Only immutable, unambiguous scalar locals can be substituted into sinks.
    assignments=defaultdict(list)
    for i,t in enumerate(tokens[:-2]):
        if t.kind=="word" and tokens[i+1].value=="=" and (not i or tokens[i-1].value not in (".",":")):
            assignments[t.value].append(i)
    constants={}
    consumed=set()
    internal=set()
    for i,t in enumerate(tokens):
        if t.kind=="word" and t.value in SINKS and i+1 in ends and tokens[i+1].value=="(":
            args=list(split_top(tokens[i+2:ends[i+1]],","))
            arg=SINKS[t.value]
            if t.value=="display_message" and i and tokens[i-1].value==":":
                arg=0
            if arg<len(args):
                expr=args[arg]
                value,fixed=fold(expr,constants)
                if value.strip():
                    yield item(t,"lua_ui" if fixed else "lua_dynamic",value,"visible" if fixed else "dynamic",
                               f"{t.value} argument {arg+1}"+("" if fixed else "; runtime substitution"))
                if fixed:
                    consumed.update(q.offset for q in expr if q.kind=="string")
        if t.kind=="word" and t.value in DIAGNOSTIC and i+1 in ends and tokens[i+1].value=="(":
            internal.update(q.offset for q in tokens[i+2:ends[i+1]] if q.kind=="string")
        if (i and tokens[i-1].value=="local" and assignments.get(t.value)==[i] and
                i+2<len(tokens) and (tokens[i+2].kind=="string" or tokens[i+2].value in constants)):
            j=i+3
            while j+1<len(tokens) and tokens[j].value==".." and (tokens[j+1].kind=="string" or tokens[j+1].value in constants):
                j+=2
            if j==len(tokens) or tokens[j].value not in ("..",":","[",".","(", "+", "-", "*", "/", "%", "^","and","or"):
                constants[t.value]=fold(tokens[i+2:j],constants)[0]
        # Text builders can return their result to a UI wrapper in another
        # function; keep constant compositions even outside a known sink.
        if t.value in ("format","concat") and i>=2 and i+1 in ends:
            before=tokens[i-1].value
            start=starts.get(i-2,i-2) if before==":" else i-2
            if before==":" or (before=="." and tokens[start].value in ("string","table")):
                expr=tokens[start:ends[i+1]+1]
                value,fixed=fold(expr,constants)
                parts={x.offset for x in expr if x.kind=="string"}
                if fixed and parts and not parts.issubset(consumed) and value.strip():
                    tech=parts.issubset(internal)
                    yield item(t,"lua_internal" if tech else "lua_candidate",value,
                               "technical" if tech else "candidate","folded constant "+t.value+" expression")
        if t.kind=="word" and t.value in constants and i+2<len(tokens) and tokens[i+1].value=="..":
            j=i+1
            while j+1<len(tokens) and tokens[j].value==".." and (tokens[j+1].kind=="string" or tokens[j+1].value in constants):
                j+=2
            if j>i+1:
                value,_=fold(tokens[i:j],constants)
                parts={x.offset for x in tokens[i:j] if x.kind=="string"}
                if value.strip() and not (parts and parts.issubset(consumed)):
                    tech=bool(parts) and parts.issubset(internal)
                    yield item(t,"lua_internal" if tech else "lua_candidate",value,
                               "technical" if tech else "candidate","folded local string concatenation")
        if t.kind!="string" or t.offset in consumed:
            continue
        if i>=2 and tokens[i-1].value==".." and tokens[i-2].kind=="string":
            continue
        j=i+1
        # Reassemble literal bytes before UTF-8 decoding, even across two tokens.
        while j+1<len(tokens) and tokens[j].value==".." and (tokens[j+1].kind=="string" or tokens[j+1].value in constants):
            j+=2
        value=fold(tokens[i:j],constants)[0]
        if not value.strip():
            continue
        field=tokens[i-2].value if i>=2 and tokens[i-1].value=="=" else ""
        if t.offset in internal or TECH_VALUE.fullmatch(value) or field in {"source_url","source_version","evidence"}:
            yield item(t,"lua_internal",value,"technical","diagnostic, dependency, resource ID or provenance")
        elif field in DISPLAY_FIELDS:
            yield item(t,"lua_catalog",value,"candidate",f"display data field {field}; path can depend on build")
        else:
            yield item(t,"lua_candidate",value,"candidate","literal; display reachability requires review")


class VisibleHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[]

    def handle_data(self,data):
        self.parts.append(data)

    def handle_endtag(self,tag):
        if tag.lower() in ("p","li","div","tr"):
            self.parts.append("\n")

    def handle_starttag(self,tag,attrs):
        if tag.lower()=="br":
            self.parts.append("\n")


def displayed(value):
    if re.search(r"</?(?:html|body|br|p|span|b|i|font|div|a)\b",value,re.I):
        parser=VisibleHTML()
        parser.feed(value)
        parser.close()
        return "".join(parser.parts).strip()
    return value


def walk(obj, path=""):
    yield path,obj
    if isinstance(obj,dict):
        for key,val in obj.items():
            key=key.replace("~","~0").replace("/","~1")
            yield from walk(val,path+"/"+key)
    elif isinstance(obj,list):
        for i,val in enumerate(obj):
            yield from walk(val,f"{path}/{i}")


UI_FIELDS={"text","normal_text","press_text","disabled_text","suspend_text","hover_text",
           "placeholder","placeholder_text","tooltip","tip_text","title","caption"}
LABEL_FIELDS={"name","description","desc","brief","title","tooltip","tip","display_name","publish_name"}
ACTOR_TABLES={"editorunit","editoritem","editordestructible","abilityall","technologyall","modifierall","storeall","stateall"}
ECA_DIRS={"global_trigger","ui_trigger","unit","ability","state","projectile","modifier","item","physics_entity","destructible","store","custom_eca"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def eca_text(node):
    if not isinstance(node,dict):
        return "{…}",False
    kind,args=node.get("sub_type"),node.get("args_list",[])
    if kind==1 and node.get("arg_type")==100003 and len(args)==1 and isinstance(args[0],str):
        return args[0],True
    if kind=="STR_JOIN":
        parts=[eca_text(arg) for arg in args]
        return "".join(text for text,_ in parts),all(fixed for _,fixed in parts)
    return "{…}",False


ECA_DISPLAYS={"SET_UI_COMP_TEXT":2, "PRINT_MESSAGE_ACTION_TO_DIALOG":1}
# Only these literal argument positions are technical. The same string passed
# to a display action must remain eligible for a finding.
ECA_INTERNAL_ARGS={"GET_FLOAT_KV":(1,"entity numeric property key"),
                   "SET_ENTITY_KV":(1,"entity property key"),
                   "CREATE_SFX_ON_UNIT":(2,"model attachment point")}


def eca_entries(source,tree):
    internal={}
    disabled=set()
    for loc,node in walk(tree):
        if not isinstance(node,dict):
            continue
        if node.get("enabled") is False or node.get("enable") is False:
            disabled.add(loc)
        op=node.get("action_type") or node.get("sub_type")
        args=node.get("args_list",[])
        if op in ECA_INTERNAL_ARGS:
            index,kind=ECA_INTERNAL_ARGS[op]
            internal[f"{loc}/args_list/{index}"]=f"{op} argument {index+1}: {kind}"
        if op in ECA_DISPLAYS and len(args)>ECA_DISPLAYS[op]:
            index=ECA_DISPLAYS[op]
            val,ok=eca_text(args[index])
            if val.strip():
                active=not any(loc==path or loc.startswith(path+"/") for path in disabled)
                why="native text expression" if active else "text expression under disabled trigger/action"
                yield entry(source,f"{loc}/args_list/{index}","eca_ui",displayed(val),
                            ("visible" if active else "candidate") if ok else "dynamic",f"{op}; {why}")
        if node.get("sub_type")==1 and node.get("arg_type")==100003 and len(args)==1 and isinstance(args[0],str) and args[0].strip():
            why=internal.get(loc)
            yield entry(source,loc+"/args_list/0","eca_literal",displayed(args[0]),"technical" if why else "candidate",
                        why or "trigger string literal; may be a key or a player message")


def map_entries(project, mapdir):
    languages={}
    referenced=set()
    def source(p):
        return p.relative_to(project).as_posix()
    for p in sorted(mapdir.glob("*language.json")):
        data=read_json(p)
        if p.name=="userlanguage.json" and isinstance(data,list):
            data=data[0] if data else {}
        languages[p]=data
    def labels(p,loc,key,category,certainty,reason):
        if type(key) is int or isinstance(key,str) and any(key in d for d in languages.values() if isinstance(d,dict)):
            resolved=False
            empty=[]
            for lang,d in languages.items():
                lang_id=str(key)
                if not isinstance(d,dict) or lang_id not in d:
                    continue
                referenced.add((lang,lang_id))
                value=d[lang_id]
                if isinstance(value,str) and not value.strip():
                    empty.append(source(lang))
                if isinstance(value,str) and value.strip():
                    resolved=True
                    text=displayed(value)
                    if text:
                        yield entry(source(p),loc,category,text,certainty,
                                    f"{reason}; {source(lang)} key {lang_id}")
            if not resolved and empty:
                yield entry(source(p),loc,category,"","technical",
                            f"explicit empty localization key {key} in "+", ".join(empty))
            elif not resolved:
                yield entry(source(p),loc,category,"{…}","dynamic",f"unresolved localization key {key}")
        elif isinstance(key,str) and key.strip():
            yield entry(source(p),loc,category,displayed(key),certainty,reason)

    for p in sorted((mapdir/"ui").rglob("*.json")):
        for loc,node in walk(read_json(p)):
            if not isinstance(node,dict):
                continue
            for key in sorted(UI_FIELDS & node.keys()):
                val=node[key]
                field=loc+"/"+key
                if isinstance(val,dict) and val.get("__tuple__") and val.get("items"):
                    val=val["items"][0]
                    field+="/items/0"
                yield from labels(p,field,val,"native_ui","visible","authored control text; activation/visibility depends on the panel")

    # Stored object templates are read by native tooltip ECA at runtime. Sound/
    # model IDs and editor labels are not rendered by that lookup.
    for base in [mapdir/"editor_table",project/"editor_table"]:
        for p in sorted(base.glob("**/*.json")):
            data=read_json(p)
            if not isinstance(data,dict):
                continue
            is_actor=p.parent.name in ACTOR_TABLES
            for key in sorted(LABEL_FIELDS & data.keys()):
                yield from labels(p,"/"+key,data[key],"object_text" if is_actor else "resource_metadata",
                                  "candidate" if is_actor else "technical",
                                  "object template; reachable if spawned/selected" if is_actor else "editor resource label")

    for p in sorted((mapdir/"tables").rglob("*")):
        if p.is_file() and p.suffix.lower() in (".json",".ltable"):
            for loc,v in walk(read_json(p)):
                if isinstance(v,str) and v.strip():
                    yield entry(source(p),loc,"map_table",displayed(v),"candidate","map data table; consumer determines visibility")

    # Native map triggers express strings as typed ECA trees, including nested
    # joins. IDs, variable names and trigger captions are not display literals.
    for folder in sorted(ECA_DIRS):
        for p in sorted((mapdir/folder).rglob("*.json")):
            yield from eca_entries(source(p),read_json(p))

    # These are serialized display fields, not SDK/editor property names.
    for p in sorted({mapdir/n for n in ("desc.json","unit.json","item.json","destructible.json","attr.json")} |
                    {project/n for n in ("campinfo.json","gamemode.json","steam_product.json","attr.json","dungeon.json")}):
        if not p.exists():
            continue
        for loc,node in walk(read_json(p)):
            if isinstance(node,dict):
                fields={"d"} if p.name=="attr.json" else LABEL_FIELDS
                for key in sorted(fields & node.keys()):
                    yield from labels(p,loc+"/"+key,node[key],"native_map","candidate","map/roster/placed object display field")

    for p,data in languages.items():
        if not isinstance(data,dict):
            continue
        for key,value in data.items():
            if isinstance(value,str) and value.strip():
                text=displayed(value)
                if text:
                    bound=(p,key) in referenced
                    yield entry(source(p),"/"+key.replace("~","~0").replace("/","~1"),"localization",text,
                                "candidate","referenced by native field; see link at field" if bound else
                                "language catalogue; active reference not established")


def iter_game_text(project):
    project=Path(project)
    header=project/"header.project"
    if header.is_file():
        name=read_json(header).get("project_name")
        if isinstance(name,str) and name:
            yield entry("header.project","/project_name","native_map",name,"candidate","project title; may appear in map selection")
    for p in sorted((project/"global_trigger").rglob("*.json")):
        yield from eca_entries(p.relative_to(project).as_posix(),read_json(p))
    # Manifests mostly contain cache paths, hashes, alias keys and numeric IDs.
    # Inspect every bundle for separately authored display labels.
    for p in sorted((project/"playtest_assets").glob("*/manifest.json")):
        for loc,node in walk(read_json(p)):
            if isinstance(node,dict):
                for field in sorted(LABEL_FIELDS & node.keys()):
                    if isinstance(node[field],str) and node[field].strip():
                        yield entry(p.relative_to(project).as_posix(),loc+"/"+field,"resource_metadata",
                                    displayed(node[field]),"candidate","bundle label; consumer determines visibility")
    for p in sorted((project/"global_script").rglob("*.lua")):
        yield from iter_lua_text(p.relative_to(project).as_posix(),p.read_text(encoding="utf-8-sig"))
    for mapdir in sorted((project/"maps").iterdir()):
        if not mapdir.is_dir():
            continue
        scripts=mapdir/"script"
        for p in sorted(scripts.rglob("*.lua")):
            if {"y3",".log"} & set(p.relative_to(scripts).parts):
                continue
            yield from iter_lua_text(p.relative_to(project).as_posix(),p.read_text(encoding="utf-8-sig"))
        yield from map_entries(project,mapdir)


def self_test():
    lua=(r"""-- ui:set_text('ignored')
        local first='Regi'
        ui:set_text(first ..
                    [=[nald]=])
        ui:set_text('\x52\101\u{67}inald')
        ui:set_text('\230\151\167'..'\xE5\x90\x8D')
        ui:set_text('\xe6'..'\x97\xa7')
        ui:set_text(('Reg%s'):format('inald'))
        ui:set_text(table.concat({'Re','gi','nald'}))
        player:display_message('Reg<b>i</b>nald',false)
        y3.ui.display_message(player,'Reginald',2)
        local prefix=first..'n'
        local function from_helper() return string.format('%s%s', prefix, 'ald') end
        ui:set_text('角色 '..current_name)
        log.info('engine diagnostic')
        """)
    rows=list(iter_lua_text("script/source.lua",lua))
    visible=[r["text"] for r in rows if r["certainty"]=="visible"]
    assert visible.count("Reginald")==6 and "旧名" in visible and "旧" in visible, visible
    assert any(r["text"]=="Reginald" and r["certainty"]=="candidate" for r in rows)
    assert any(r["certainty"]=="dynamic" and r["text"]=="角色 {…}" for r in rows)
    assert not any(r["text"]=="ignored" for r in rows)
    assert any(r["text"]=="engine diagnostic" and r["certainty"]=="technical" for r in rows)
    assert displayed("<p>Reg<b>i</b>nald</p>")=="Reginald"
    lit={"arg_type":100003,"sub_type":1,"args_list":["Damage"]}
    native=[{"sub_type":"GET_FLOAT_KV","args_list":[None,lit]},
            {"action_type":"SET_UI_COMP_TEXT","args_list":[None,None,lit]}]
    eca=list(eca_entries("native.json",native))
    assert any(row["text"]=="Damage" and row["certainty"]=="visible" and row["category"]=="eca_ui" for row in eca)
    assert [row["location"] for row in eca if row["certainty"]=="technical"]==["/0/args_list/1/args_list/0"]
    return True
