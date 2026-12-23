"""Incremental cached lexical documents and sparse BM25 + industrial role retrieval."""

from collections import Counter
import re, math
from functools import lru_cache
from .roles import events
from . import lexicon

_templates = []


def configure(templates):
    global _templates
    if not isinstance(templates, list) or len(templates) > 400:
        raise ValueError("语法模板数量超限")
    if any(
        not isinstance(t, dict)
        or t.get("concept") not in lexicon.ontology()
        or not isinstance(t.get("pattern"), str)
        or not 1 <= len(t["pattern"]) <= 96
        or not re.fullmatch(r"[\w +→]+", t["pattern"])
        for t in templates
    ):
        raise ValueError("模板必须由动作概念及角色组成")
    for t in templates:
        name = lexicon.ontology()[t["concept"]]["name"]
        slots = [s.strip() for s in re.split("[+→]", t["pattern"])]
        allowed = {
            name,
            "来源",
            "目标",
            "工具",
            "对象",
            "手别",
            "数量",
            "方向",
            "属性",
            "条件",
            "重复",
        }
        if (
            set(slots) - allowed
            or slots.count(name) != 1
            or len(slots) != len(set(slots))
        ):
            raise ValueError(
                "模板需包含一次所选概念名称，其他项限来源、目标、工具、对象、手别、数量、方向、属性、条件、重复，以 + 分隔"
            )
    _templates = [
        t for t in templates if t.get("enabled") and t.get("status") == "已审核"
    ]
    features.cache_clear()
    _rank.cache_clear()


@lru_cache(maxsize=1536)
def features(text):
    t = re.sub(r"\s", "", text.casefold())
    terms = Counter(t[i : i + 2] for i in range(len(t) - 1))
    roles = set()
    for h in lexicon.match(text):
        if h["primary"]:
            terms[h["id"]] += 1
            if h["slot"] in ("VERB", "PROC"):
                roles.update("动作 " + c for c in h["concepts"])
            elif h["slot"] not in ("REL", "QTY"):
                roles.add(h["slot"] + " " + h["type"])
    for key, regex in [
        ("来源", "从|由"),
        ("目标", "到|入|至|向"),
        ("使用工具", "用|借助"),
        ("重复", "次|反复"),
    ]:
        if re.search(regex, text):
            roles.add(key)
    return terms, roles


def search(segments, examples, focus=(), limit=2, *, versions=()):
    from copy import deepcopy
    import json

    if not examples:
        return []
    # Include approval, scope, rules and complete query in cache identity.
    context = [
        {k: s.get(k, "") for k in ("text", "station", "equipment", "material")}
        for s in segments
    ]
    payload = json.dumps((context, examples), ensure_ascii=False, sort_keys=True)
    if len(payload) > 50000:
        return _search(context, examples, focus, limit)
    return deepcopy(_rank(payload, tuple(sorted(focus)), limit, versions))


@lru_cache(maxsize=24)
def _rank(payload, focus, limit, versions):
    import json

    segments, examples = json.loads(payload)
    return _search(segments, examples, focus, limit)


def _search(segments, examples, focus=(), limit=2):
    if not examples:
        return []
    text = " ".join(s["text"] for s in segments)
    q, qr = features(text[:4000])
    docs = []
    df = Counter()
    for x in examples:
        if x["scope"] == "工站" and not any(
            all(
                not x[k] or x[k] == s.get(k)
                for k in ("station", "material", "equipment")
            )
            for s in segments
        ):
            continue
        terms, roles = features((x["source"] + " " + x["standard"])[:1200])
        docs.append((x, terms, roles))
        df.update(terms.keys())
    n = len(docs)
    if not n:
        return []
    mean = max(1, sum(sum(t.values()) for _, t, _ in docs) / n)
    ranked = []
    for x, terms, roles in docs:
        words = q.keys() & terms.keys()
        common = qr & roles
        if not (
            len(words) >= 2
            or len(common) >= 2
            and any(k.startswith("动作") for k in common)
        ):
            continue
        length = sum(terms.values()) / mean
        score = sum(
            math.log(1 + (n - df[k] + 0.5) / (df[k] + 0.5))
            * terms[k]
            * 2.2
            / (terms[k] + 1.2 * (0.25 + 0.75 * length))
            for k in words
        )
        if x.get("reviewer") == "IE 审核":
            score += 1
        score += 3 * len(common) / max(1, len(qr | roles)) + 0.5 * (
            x["family"] in focus
        )
        item = {
            k: x[k]
            for k in (
                "scope",
                "source",
                "standard",
                "family",
                "boundaries",
                "rules",
                "rejected",
            )
        }
        for k in ("source", "standard", "boundaries", "rejected"):
            item[k] = item[k][:190]
        item.update(
            reviewer=x.get("reviewer", "人工修正"),
            similar=sorted(common)[:6] or sorted(words)[:3],
            different=sorted(qr ^ roles)[:6] or ["工序条件与数值仍须独立确认"],
        )
        ranked.append((score, item))
    return [s for _, s in sorted(ranked, key=lambda a: -a[0])[:limit]]


def hints(segments, small=False, observed=None):
    out = []
    seen = set()
    for ev in observed if observed is not None else events(segments):
        sid = ev["sourceSegmentId"]
        item = {
            "段": sid,
            "动词": ev["originalVerb"],
            "概念": ev["purpose"],
            "角色": {
                k: ev[k][:70]
                for k in ("object", "sourceLocation", "targetLocation", "tool", "hand")
                if ev[k]
            },
            "语法": ev["rolePattern"],
            "疑问": ev["unresolvedFields"],
        }
        if sid not in seen:
            item["词形"] = [
                h["text"] + "→" + h["name"]
                for h in lexicon.match(ev["sourceText"])
                if h["primary"] and h["slot"] not in ("REL", "QTY")
            ][: 4 if small else 9]
        seen.add(sid)
        if ev["linkBasis"]:
            item["推断"] = ev["linkBasis"]
        if len(ev["hypotheses"]) > 1:
            item["备选概念"] = [
                lexicon.ontology()[k]["name"]
                for k in ev["hypotheses"][1:]
                if k in lexicon.ontology()
            ]
        templates = [
            t["pattern"] for t in _templates if t["concept"] == ev["actionConcept"]
        ]
        if templates:
            item["人工审核语法"] = templates[:2]
        if small:
            item = {
                key: value
                for key, value in item.items()
                if value and key in ("段", "动词", "角色", "人工审核语法", "推断")
            }
        out.append(item)
    # Preserve at least one clue per segment, even for long multiverb windows.
    first, rest, seen = [], [], set()
    for item in out:
        (rest if item["段"] in seen else first).append(item)
        seen.add(item["段"])
    size = max(len(first), 12 if small else 32)
    if len(out) > size:
        selected = {id(item) for item in first + rest[: size - len(first)]}
        return [item for item in out if id(item) in selected]
    return out


def mine(rows):
    if not isinstance(rows, list) or len(rows) > 400:
        raise ValueError("每批最多 400 个语料单元")
    acc = {}
    for row in rows:
        text = row.get("text", "")[:3000]
        if not text:
            continue
        verbs = []
        hands = []

        def add(kind, value, concept=""):
            if not value or len(value) > 110:
                return
            a = acc.setdefault(
                (kind, value, concept),
                dict(
                    kind=kind,
                    value=value,
                    concept=concept,
                    count=0,
                    source=row["source"][:350],
                    sample=text[:180],
                ),
            )
            a["count"] += 1

        for hit in lexicon.match(text):
            if hit["primary"] and hit["slot"] in (
                "VERB",
                "OBJ",
                "TOOL",
                "SRC",
                "DST",
                "EQP",
            ):
                add(
                    {
                        "VERB": "工业动词",
                        "TOOL": "工具工装",
                        "DST": "工位与目标",
                        "EQP": "设备",
                        "SRC": "来源",
                    }.get(hit["slot"], "工业名词"),
                    hit["text"],
                    next(iter(hit["concepts"]), ""),
                )
        for e in events([dict(id="corpus", text=text, hand=row.get("hand", ""))]):
            k = e["actionConcept"]
            if k == "unknown":
                if len(e["quote"]) < 36:
                    add("未解析片段", e["quote"])
                continue
            verbs.append(e["purpose"])
            if e["hand"]:
                hands.append(e["hand"])
            add("句型", e["rolePattern"], k)
            if e["object"]:
                add("动宾搭配", e["originalVerb"] + " + " + e["object"], k)
            if e["sourceLocation"] or e["targetLocation"]:
                add(
                    "来源与目标",
                    (e["sourceLocation"] or "未明")
                    + " → "
                    + (e["targetLocation"] or "未明"),
                    k,
                )
            if e["repetition"] or row.get("repetition"):
                add("重复执行", e["rolePattern"], k)
            if e["condition"] or row.get("condition"):
                add("条件分支", e["rolePattern"], k)
            if row.get("periodic") or row.get("frequency"):
                add("周期工作", e["rolePattern"], k)
            if k == "transfer":
                add("手别交接", e["rolePattern"], k)
        if len(verbs) > 1:
            add("复合顺序", " → ".join(verbs))
        if len(set(hands)) > 1:
            add("双手关系", " → ".join(hands))
    return sorted(acc.values(), key=lambda a: -a["count"])
