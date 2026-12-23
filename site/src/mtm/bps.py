"""Versioned BPS6 lexical evidence. Offsets always refer to the caller's text."""
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata

_INDEX = json.loads((Path(__file__).resolve().parent.parent / "industrial" / "bps_index.json").read_text("utf8"))
VERSION = "BPS6/" + _INDEX["version"]
# Content words that may serve as the head of a compound industrial name.
# They delimit spans only. No code, weight, distance or category is attached.
NOUN_HEADS = frozenset(
    r["word"] for r in _INDEX["records"]
    if r["kind"] in ("noun", "tool") and str(r["source"]).startswith("BPS6/") and len(r["word"]) >= 2
)
COMPONENTS = _INDEX["components"]
MODIFIER = re.compile("|".join(map(re.escape, sorted(_INDEX["modifiers"], key=len, reverse=True))))
_TOOL = {"手工具", "量具检具"}
INSTRUMENTS = tuple(r["word"] for r in _INDEX["records"] if r.get("group") in _TOOL)
_NOUN = re.compile(r"孔|工位|台|机构|状态|工艺|流程|工序|精度|难度|装置|枪|头")
_CONTROL = re.compile(r"按钮|开关|[按确启]键|手柄|手轮|扳机|踏板|控制杆|面板|阀门|旋钮|控制器")
_EXCEPTION = re.compile(r"取(?:消|得|料后)|拿(?:着|在手)|按[钮键]|看(?:不|到)|放(?:心|开手)|走(?:线|向图)|(?:确认|启动|停止|复位)(?:按钮|键)")


def _is_latin(c):
    return c.isascii() and c.isalpha()


def _active(text, at, end, row):
    if row["kind"] != "verb":
        return True
    if not row["concepts"] or MODIFIER.match(text, at):
        return False
    word = row["word"]
    if len(word) == 1:
        if _EXCEPTION.match(text, at):
            return False
        if word == "取" and at and text[at - 1] in "选读获采收抽领争存夺截提":
            return False
    if word in ("确认", "启动", "停止", "复位") and _EXCEPTION.match(text, at):
        return False
    if _NOUN.match(text, end) and not word.endswith(("入", "出", "至", "到", "于", "向", "进", "在")):
        return False
    return True


@lru_cache(maxsize=512)
def _match(text):
    chars, origins = [], []
    for p, c in enumerate(text):
        for sub in unicodedata.normalize("NFKC", c).casefold():
            if not sub.isspace():
                chars.append(sub)
                origins.append(p)
    found = []
    occupied = 0
    for i, char in enumerate(chars):
        if i and (origins[i] == origins[i-1] or (_is_latin(char) and _is_latin(chars[i-1]))):
            continue
        node = _INDEX["trie"]
        at = origins[i]
        variants = []
        for j in range(i, len(chars)):
            node = node.get(chars[j])
            if not node:
                break
            if "" not in node or (j+1 < len(chars) and (
                origins[j+1] == origins[j] or _is_latin(chars[j]) and _is_latin(chars[j+1])
            )):
                continue
            for idx in node[""]:
                variants.append((origins[j]+1, _INDEX["records"][idx]))
        variants.sort(key=lambda x: (-x[0], not x[1]["supplied"], x[1]["source"] == "扩展同义词",
                                     -int(x[1].get("frequency") or 0)))
        for end, row in variants:
            active = at >= occupied and _active(text, at, end, row)
            if active:
                occupied = end
            mapped = bool(row["supplied"])
            origin = row["source"]
            if row["kind"] == "verb" and origin.startswith("BPS6/"):
                origin += " · 原表归类" if mapped else " · 语义推断"
            # Do not reorder the original mapping. Context selects a preference
            # separately, scoped to this operation, never to a distant sentence.
            families = row["families"]
            preferred = families[0] if families else ""
            if len(families) > 1:
                context = re.split("[，,。；;！？\n]", text[max(0, at-14):at])[-1]
                context += re.split("[，,。；;！？\n]", text[end:end+16])[0]
                if "B" in families and _CONTROL.search(context):
                    preferred = "B"
                elif "P" in families and re.search("已持|握住|手持|将其|把它|目标|方向|角度|朝向|到位", context):
                    preferred = "P"
            found.append(dict(id=row["id"], word=row["word"], start=at, end=end,
                              kind=row["kind"], source=origin, primary=active,
                              supplied=row["supplied"], families=families, preferred=preferred,
                              group=row.get("group", ""), frequency=row.get("frequency") or 0, concepts=row["concepts"]))
    return found


def scan(text):
    rows = _match(text) if len(text) <= 512 else _match.__wrapped__(text)
    return [dict(r, supplied=r["supplied"][:], families=r["families"][:], concepts=r["concepts"][:])
            for r in rows]


def overlay(text, legacy):
    """Share the winning spans with the role and segmentation passes.
    Existing vocabulary and all nested hits remain available as evidence.
    """
    spans = scan(text)
    active = [r for r in spans if r["primary"]]
    if not active and not MODIFIER.search(text):
        return legacy
    for r in active:
        kind = r["kind"]
        group = r["group"]
        slot = "VERB" if kind == "verb" else (
            "TOOL" if group in _TOOL else "EQP" if group == "设备" else "OBJ"
        )
        legacy.append(dict(
            id=r["id"], name=r["word"], slot=slot, also=[], type=group or "BPS6",
            status="已审核" if r["supplied"] else "待确认", frequency=r["frequency"],
            priority=85 if r["source"].startswith("BPS6/") else 55,
            source=r["source"], version=VERSION, concepts=r["concepts"],
            requiresReview=not r["supplied"] or len(r["supplied"]) > 1,
            start=r["start"], end=r["end"], text=text[r["start"]:r["end"]],
            primary=True, ambiguous=len(r["families"]) > 1,
        ))
    legacy.sort(key=lambda h:(h["start"], -h["end"], -h["priority"]))
    occupied = 0
    for h in legacy:
        if not h["primary"]:
            continue
        if h["start"] < occupied or (h["slot"] == "VERB" and MODIFIER.match(text, h["start"])):
            h["primary"] = False
        else:
            occupied = h["end"]
    return legacy


_GLUE = re.compile(
    r"操作人员|操作者|操作员|员工|工人|右手|左手|双手|两手|工作人员|右脚|左脚|同时|随后|然后|并且|"
    r"依次|逐个|分别|接着|最后|已经?|上述|该件|其中|剩下|再将|之后|完成后|直到|之间|一边|另一边|"
    r"开始|完成|进行|使用|用力|向[上下左右前后]|朝[上下左右前后]|继续|正在|没有|无需|不再|是否|"
    r"(?:(?:[零一二两三四五六七八九十]+|\d+(?:\.\d+)?)\s*(?:个|件|枚|只|片|颗|条|次|遍|把|步|米|厘米|毫米|千克|公斤|秒|分钟|kg|cm|mm|g|m)?)|"
    r"[将把被从至用与和其它该的了向再按并在内里中上往由先后到所就也或不未]"
)


def unmatched(text, matches):
    """Uncovered spans, not necessarily unknown actions. Keep factual offsets."""
    from . import lexicon

    covered = list(text)
    for h in (*matches, *lexicon.match(text)):
        if h["primary"]:
            i, j = h["start"], h["end"]
            covered[i:j] = " " * (j - i)
    working = "".join(covered)
    for rx in (MODIFIER, _GLUE):
        working = rx.sub(lambda m: " " * len(m[0]), working)
    return [dict(word=m[0], start=m.start(), end=m.end())
            for m in re.finditer(r"[\w-]+", working) if m[0] != "-"]
