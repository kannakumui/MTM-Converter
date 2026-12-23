"""Ground every request in the active operation card, even without lexical matches."""

import re
import json
from functools import lru_cache

from .policy import policy
from .prompt import PROMPT_VERSION
from .roles import events
from .retrieval import search as _cases, hints as industrial_hints
from . import lexicon


def _spans(text, word):
    """CJK words can be adjacent. Do not match a fragment of a Latin part number."""
    if len(word.strip()) < 2:
        return
    left = r"(?<![a-zA-Z0-9_])" if word[0].isascii() and word[0].isalnum() else ""
    right = r"(?![a-zA-Z0-9_])" if word[-1].isascii() and word[-1].isalnum() else ""
    for m in re.finditer(left + re.escape(word) + right, text):
        yield m.span()


def _vocabulary(text, vocab):
    # Rank occurrences, not dictionary rows. A longer object can include a verb or
    # a shorter part name. Preserve a second, stand-alone occurrence of that word.
    hits = []

    def collect(word, roles, identifier, alias=""):
        for start, end in _spans(text, word):
            hits.append((start, end, word, roles, identifier, alias))

    for entry in vocab["词条"]:
        roles = entry.get("角色提示", [])
        for word in entry["词"]:
            collect(word, roles, entry["id"])
        if not entry.get("各词独立") and len(entry["词"]) == 1:
            for word in entry.get("同义候选", []):
                collect(word, roles, entry["id"], entry["词"][0])
    for role, terms in vocab["补充词"].items():
        for word in terms:
            collect(word, ["对象" if role.endswith("对象") else role], "补充词")

    by_word = {}
    occupied = set()
    for start, end, word, roles, identifier, alias in sorted(
        hits, key=lambda h: (-len(h[2]), h[0], bool(h[5]))
    ):
        if all(i in occupied for i in range(start, end)):
            continue
        occupied.update(range(start, end))
        if word not in by_word:
            hit = dict(id=identifier, 词=word, 角色提示=roles)
            if alias and alias != word:
                hit["可能同义"] = alias
            by_word[word] = hit

    def rank(hit):
        roles = hit["角色提示"]
        return ("动作" not in roles and "过程线索" not in roles, -len(hit["词"]))

    return sorted(by_word.values(), key=rank)[:16]


def _profiles(segments, profiles, context, text):
    """Match explicit identifiers by scope. Keep only the longest name at each text span."""
    keys = {"工站": "station", "物料": "material", "设备": "equipment"}
    names = {scope: {s.get(k) for s in segments} for scope, k in keys.items()}
    if not context.get("interrupted"):
        names["物料"].update(context.get("held", {}).values())
        names["物料"].add(context.get("object"))
        names["设备"].add(context.get("tool"))
    for scope in ("物料", "设备"):
        terms = {p["name"] for p in profiles if p["scope"] == scope}
        occupied = set()
        for name in sorted(terms, key=len, reverse=True):
            for start, end in _spans(text, name):
                if not all(i in occupied for i in range(start, end)):
                    names[scope].add(name)
                    occupied.update(range(start, end))
    return [p for p in profiles if p["name"] in names[p["scope"]]]


# These are contrasts between the existing card entries, not additional encoding rules.
CONTRASTS = [
    (
        ("A", "P"),
        "取得控制并连续移放为 A。已有控制且新目标或中断后定位才单列 P，移动不等于松手。",
    ),
    (
        ("P", "B", "Z"),
        "调整空间位置看 P，独立施力或加工看 Z，只有操纵设备控制件才看 B。",
    ),
    (("H", "A", "P", "Z"), "取用且归还工具才构成 H。工具转场看 P，独立加工另判 Z。"),
    (("K", "A", "P"), "身体位移或姿态看 K，手臂移动不能代替步行。"),
    (("VA", "P"), "独立判断或读数才是 VA，随动作观察对准不另计。"),
]


def terms(t):
    return {
        t[i : i + 2] for i in range(len(t) - 1) if re.fullmatch(r"\w\w", t[i : i + 2])
    }


@lru_cache(maxsize=48)
def _cached_vocabulary(text, card, versions):
    # Pure lookup only. Never cache a model response or an inferred hand state.
    return _vocabulary(text, json.loads(card))


def boundaries(observed, context, focus):
    """Use evidence roles to choose a comparison before ranking lexical matches."""
    roles = {e["actionConcept"] for e in observed}
    families = set(focus)
    topics, rules, contrasts = [], [], []

    def need(topic, ids, comparison):
        topics.append(topic)
        rules.extend(ids)
        contrasts.append(comparison)

    if roles & {
        "move",
        "place",
        "assemble",
        "orient",
        "force",
        "deform",
        "control",
    } or families & {"P", "B", "Z"}:
        need("定位与独立施力", ["P01", "Z01"], CONTRASTS[1][1])
    if roles & {"move", "orient", "place", "assemble"} and len(observed) > 1:
        need(
            "定向与连续放置",
            ["N02", "P01"],
            "定向、移送、装入、精调可服务同一目标。核实独立目标、工序中断和施力后再拆合。",
        )
    if roles & {"place", "assemble", "release"}:
        need(
            "装入与释放", ["P01"], "到达或装入不证明松手。普通松手与独立松脱工件分开。"
        )
    if (
        roles & {"acquire", "hold", "transfer", "place", "move"}
        or "A" in families
        or context.get("held")
    ):
        need(
            "取得与保持控制", ["A01", "P01"], "保持握持不等于新取物。" + CONTRASTS[0][1]
        )
    if "inspect" in roles or "VA" in families:
        need("独立检查与视觉引导", ["V01"], CONTRASTS[4][1])
    if "body" in roles or "K" in families:
        need("身体移动与姿态", ["D01"], CONTRASTS[3][1])
    if any(e["parallelGroup"] for e in observed) or {"左手", "右手"} <= {
        e["hand"] for e in observed
    }:
        need(
            "双手并行",
            ["A03"],
            "两手不同对象分别提取。确认同时或先后，支撑手不重复计时。",
        )
    if any(
        e["repetition"]
        or e["quantity"]
        and e["actionConcept"] in ("force", "assemble", "control")
        for e in observed
    ):
        need(
            "重复与分摊",
            ["N02"],
            "区分重复次数、件数和分摊。控制件第一次与后续操作分开核实。",
        )
    if "tool" in roles or "H" in families or any(e["tool"] for e in observed):
        need("工具处理与加工", ["H01"], CONTRASTS[2][1])
    return topics, list(dict.fromkeys(rules)), contrasts


def retrieve(
    segments, rules, context, profiles, examples, small=False, focus=(), *, model=""
):
    from .semantic import BODY, CONTROL, CHECK, REPOSITION, PRESS, Z, WAIT

    text = "\n".join(s["text"] for s in segments)
    selected = _profiles(segments, profiles, context, text)
    strategy = policy(rules)
    observed = events(segments)
    topics, topic_rules, targeted = boundaries(observed, context, focus)
    versions = (
        model,
        PROMPT_VERSION,
        lexicon._data("vocabulary")["version"],
        rules["版本"],
    )
    card = json.dumps(rules["词汇"], ensure_ascii=False, sort_keys=True)
    vocab = _cached_vocabulary(text, card, versions)
    hints = {
        k for k, terms_ in strategy["检索"].items() if any(t in text for t in terms_)
    }
    scores = {f: 0 for f in rules["句型"]}

    def add(f, n):
        scores[f] += n

    for f in focus:
        if f in scores:
            add(f, 6)
    for f, info in rules["句型"].items():
        add(f, sum(2 for v in vocab if v["id"] in info.get("词条线索", [])))
    if context.get("pending") or context.get("held"):
        add("P", 4)
        add("A", 3)
    if context.get("tool") or any("工具" in x["角色提示"] for x in vocab):
        add("H", 6)
    for pattern, key in (
        (BODY, "K"),
        (CONTROL, "B"),
        (CHECK, "VA"),
        (WAIT, "PROC"),
        (REPOSITION, "P"),
        (Z, "Z"),
    ):
        if re.search(pattern, text):
            add(key, 4)
    if re.search(PRESS, text) or re.search(REPOSITION, text):
        for k in ("P", "B", "Z"):
            add(k, 4)
    if "双手并行" not in topics:
        hints.discard("A03")
    if "定位与独立施力" in topics:
        for k in ("P", "Z", "B"):
            add(k, 4)
    for letter in hints:
        if letter[0] in scores:
            add(letter[0], 2)
    core = {f for f, v in scores.items() if v} or {"A", "P", "Z"}
    ranked = sorted(
        CONTRASTS, key=lambda pair: -sum(scores[f] for f in pair[0]) / len(pair[0])
    )
    contrasts = (
        targeted
        or [line for keys, line in ranked if set(keys) & core][: 2 if small else 4]
    )
    from .progress import stage

    with stage("cases", "检索已授权的审核案例" if examples else "本次未启用案例"):
        cases = _cases(
            segments,
            [x for x in examples if x.get("reviewer") == "IE 审核"],
            core,
            versions=versions,
        )
    entries = {f: i["进入条件"] for f, i in rules["句型"].items()}
    priority = hints | set(topic_rules) | {"N02"}
    if core & {"P", "A"}:
        priority.update(("A01", "P01"))
    if core & {"P", "Z", "B"}:
        priority.update(("B01", "Z01"))
    selected_rules = sorted(
        [x for x in rules["拆分与例外"] if x["id"] in priority or x["id"] == "N01"],
        key=lambda x: (
            topic_rules.index(x["id"]) if x["id"] in topic_rules else len(topic_rules),
            -int(x["id"] in hints),
            -sum(scores.get(f, 0) for f in x.get("关联类别", []))
            / max(1, len(x.get("关联类别", []))),
        ),
    )
    facts = [dict(id=f, text=t) for f, t in entries.items()]
    if small:
        # In compact mode spend context on discriminating physical intent. ZEN holds the card.
        special = {
            r["id"]: r["处理"]
            for r in selected_rules
            if r["id"] in topic_rules or r["id"] in hints
        }
        # Keep complementary evidence in mixed windows: the contrasts already
        # cover ordinary A/P. Prefer distinct safety and event-boundary rules.
        priority_ids = [
            *(
                [k for k in ("Z01", "P01", "N02") if k in special]
                if "定向与连续放置" in topics
                else []
            ),
            *(k for k in ("V01", "A03", "D01", "H01", "B01", "N01") if k in special),
            *special,
        ]
        special = {k: special[k] for k in list(dict.fromkeys(priority_ids))[:5]}
        knowledge = dict(
            entries=entries,
            comparisons=contrasts,
            exceptions=special,
            confirmedExamples=cases,
        )
    else:
        split, exceptions = {}, {}
        for r in selected_rules:
            part = (
                split if r["id"] in ("N02", "A01", "P01", "H01", "A03") else exceptions
            )
            part[r["id"]] = r["当"] + "：" + r["处理"]
        special = {**split, **exceptions}
        definitions = {
            f: {k: i[k] for k in ("名称", "进入条件", "距离依据", "句型")}
            for f, i in rules["句型"].items()
        }
        params = rules["参数"]
        limits = {
            k: params[k]
            for k in ("距离厘米", "重量公斤", "区间", "抓取提示", "放置提示", "标注")
            if k in params
        }
        limits.update(
            适用字段=strategy["参数字段"],
            禁止默认=["未知动作", "行走米数", "Z类型", "独立视觉判断"],
            B首次数量=strategy["B01"]["首次数量"],
            B后续待核实=strategy["B01"]["未明"],
        )
        card = rules["编码"]
        knowledge = dict(
            basicOperationDefinitions=definitions,
            distinctions=contrasts,
            codingConditions=[
                {k: row[k] for k in ("类别", "基础码", "条件", "需距离后缀")}
                for row in card["条件表"]
                if row["类别"] in core
            ],
            parameterRules=limits,
            splitMergeRules=split,
            exceptionRules={
                k: t
                for k, t in exceptions.items()
                if k in priority or k in ("N01", "A03")
            },
            relevantVocabulary=vocab,
            confirmedExamples=cases,
        )
        facts.extend(
            dict(id=h["id"], text=h["词"] + " · " + "、".join(h["角色提示"]))
            for h in vocab
        )
    facts.extend(dict(id="类别对比", text=t) for t in contrasts)
    facts.extend(dict(id=k, text=t) for k, t in special.items())
    knowledge["clues"] = observed
    knowledge["industrialEvidence"] = industrial_hints(segments, small, observed)
    knowledge["boundaries"] = topics
    knowledge["caseStatus"] = (
        "已匹配 IE 审核案例"
        if cases
        else ("无匹配 IE 审核案例" if examples else "无匹配（未启用或无授权 IE 案例）")
    )
    return facts, selected, cases, knowledge
