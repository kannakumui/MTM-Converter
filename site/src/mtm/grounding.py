"""Evidence checks on a model-proposed event. No scanning for new events here."""

import re
from .semantic import (
    BODY,
    CHECK,
    CONTROL,
    HAND,
    PICK,
    PLACE,
    PRESS,
    REPOSITION,
    WAIT,
    Z,
)


def predicate_spans(unit):
    """A multi-part predicate may be separated by arguments. Each part must align in order."""
    verb = unit["verb"].strip()
    src = unit["quote"]
    if not verb:
        return []
    if verb in src:
        start = src.index(verb)
        return [(start, start + len(verb))]
    pieces = re.split(r"并且|然后|之后|随后|并|再|后|、|，", verb)
    if len(pieces) < 2 or not all(pieces):
        return []
    spans = []
    pos = 0
    for part in pieces:
        start = src.find(part, pos)
        if start < 0:
            return []
        pos = start + len(part)
        spans.append((start, pos))
    return spans


def endorsements(unit, rules):
    """Only use categories corroborated by both a grounded model verb and an observed purpose."""
    verb = unit["verb"].strip()
    obj = unit["object"].strip()
    src = unit["quote"]
    if (
        not predicate_spans(unit)
        or not obj
        or obj not in src
        or re.fullmatch(HAND, obj)
    ):
        return set()
    words = {
        w["id"]
        for w in rules["词汇"]["词条"]
        if verb in w["词"] + w.get("同义候选", [])
    }
    applicable = {
        f for f, info in rules["句型"].items() if words.intersection(info["词条线索"])
    }
    if re.search(PICK, verb):
        applicable.add("A")
    if re.search(PLACE + "|" + REPOSITION, verb):
        applicable.add("P")
    if re.search(Z, verb):
        applicable.add("Z")
    if re.search(PRESS, verb) and re.search(CONTROL, obj):
        applicable.add("B")
    if re.search(CHECK, verb):
        applicable.add("VA")
    return applicable


def recommend(unit, rules, previous):
    """Resolve disagreement among model fields only if the professional evidence is unique.
    A rule id or an isolated verb cannot override a primary class.
    """
    family = unit["family"]
    src = unit["quote"]
    if not family or unit["completion"] != "完成" or re.search(WAIT, src):
        return family, ""
    candidates = endorsements(unit, rules)
    # A pending acquisition followed by a displacement of the very same item
    # can continue across windows even if the model assigns an incompatible tool/body label.
    pending = previous.get("pending", {}).get("object", "")
    movement = bool(
        pending
        and pending == unit["object"]
        and pending in src
        and unit["verb"] in src
        and unit["verb"]
        and re.search(r"移|送|搬|运", unit["verb"])
        and not re.search(PICK, src)
        and unit["completion"] == "完成"
    )
    if movement:
        candidates.add("P")
    if family in candidates or not candidates:
        return family, ""
    impossible = (
        (
            family == "H"
            and not unit["tool"]
            and not re.search(r"放回|归位|归还|放还", src)
        )
        or (family == "K" and not re.search(BODY, src))
        or (family == "B" and not re.search(CONTROL, src))
        or (family == "A" and not re.search(PICK, src) and "P" in candidates)
        or (family == "P" and "A" in candidates and not re.search(PLACE, src))
    )
    if not impossible:
        return family, ""
    # Require a second, independent model field in addition to the observed predicate/patient.
    support = set()
    for f in candidates:
        name = rules["句型"][f]["名称"]
        kind = unit["kind"].strip()
        if kind in (f, name) or re.search(rf"\b{f}\d\d\b", unit["rules"]):
            support.add(f)
        if (
            f == "P"
            and not re.search(PICK, src)
            and (
                movement
                or (
                    unit["object"] in unit["goal"]
                    and unit["verb"] in unit["goal"]
                    and unit["goal"] in src
                    and re.search(PLACE + "|" + REPOSITION, unit["verb"])
                )
            )
        ):
            support.add(f)
        if (
            f == "P"
            and unit["target"]
            and unit["target"] != unit["object"]
            and unit["target"] in src
            and not re.search(PICK, src)
        ):
            support.add(f)
        if (
            f == "A"
            and unit["object"] in unit["goal"]
            and unit["verb"] in unit["goal"]
            and unit["goal"] in src
            and re.search(PICK, unit["verb"])
        ):
            support.add(f)
        if (
            f == "A"
            and unit["origin"]
            and unit["origin"] in src
            and re.search(PICK, unit["verb"])
        ):
            support.add(f)
    if (
        support == {"P", "Z"}
        and re.search(REPOSITION, verb := unit["verb"])
        and re.search(Z, verb)
        and not re.search(CONTROL, src)
    ):
        # Position is the only hypothesis with defaultable parameters. The cycle
        # stays conditional until its execution type is actually chosen.
        return (
            "P",
            f"AI 首选 {family} 不满足进入条件。定位与独立施力均有依据，请选择目的和执行方式",
        )
    if len(support) != 1:
        return family, ""
    chosen = support.pop()
    return (
        chosen,
        f"AI 首选 {family} 与进入条件不符，按模型提取的「{unit['verb']}」「{unit['object']}」及子型、规则或位置证据暂判 {chosen}，须人工核实",
    )


def statement_ok(proposed, action, src):
    # Reject added operations, locations, inferred holdings and dimensions in a model sentence.
    f = action["actionFamily"]
    if not proposed or any(
        action[k] and action[k] not in proposed
        for k in ("object", "origin", "target", "tool")
    ):
        return False
    if re.search(r"\b[A-Z]{1,3}\d|TMU", proposed):
        return False
    if any(
        v not in src
        for v in re.findall(r"[-+]?\d+(?:\.\d+)?(?:kg|cm|mm|米|次|克)?", proposed)
    ):
        return False
    for pattern in (CHECK, CONTROL, BODY, WAIT, PRESS, Z, HAND, "已持|手持|放回|归位"):
        if re.search(pattern, proposed) and not re.search(pattern, src):
            return False
    if f in ("A", "P"):
        if (f == "A") != bool(re.search(PICK, proposed)):
            return False
        if (
            not action["target"]
            and re.search(PLACE, proposed)
            and not re.search(PLACE, src)
        ):
            return False
    # Retain role-preserving professional synonyms, reject ungrounded new nouns.
    fields = [
        action[k]
        for k in ("hand", "actor", "object", "origin", "target", "tool", "verb")
        if action[k]
    ]
    residue = proposed
    for value in sorted(fields, key=len, reverse=True):
        residue = residue.replace(value, "")
    residue = re.sub(
        rf"{PICK}|{PLACE}|{CHECK}|{REPOSITION}|[将把从向至于在到并且的和后中上内用、，。 ]",
        "",
        residue,
    )
    if not residue or residue in src:
        return True
    # The model can normalize a predicate. Require grounded roles, matching intent and
    # professional effect; new tools, operations and locations were rejected above.
    units = action.get("aiUnits", [])
    if len(units) != 1 or not action["object"] or not predicate_spans(units[0]):
        return False
    u = units[0]
    motion = u.get("motion") or {}
    if (
        u.get("reviewFlags")
        or u["family"] != f
        or not u["goal"]
        or not motion.get("effect")
    ):
        return False
    if re.search(r"再|随后|并|然后|同时|[，。；]", residue):
        return False
    return len(residue) <= 6 and residue in (motion.get("result", "") + u["goal"])


def align_role(unit):
    """Bind a normalized predicate only to a unique compatible verb in its own quote.

    Never split, invent a category, or supply an object in this adapter. A compound
    predicate, unanchored argument or conflicting physical role remains unresolved.
    """
    if predicate_spans(unit) or not unit.get("motion"):
        return unit
    q = unit["quote"]
    motion = unit["motion"]
    f = unit["family"]
    if not any(unit[k] and unit[k] in q for k in ("object", "target", "tool")):
        return unit
    if re.search("[，；,;。].+", q):
        return unit
    # A normalized displacement may be grounded without knowing its verb.
    # Require disposal syntax, unique endpoint and patient, and a single
    # resultative predicate immediately bounded by those explicit arguments.
    obj = unit["object"]
    target = unit["target"]
    if (
        f == "P"
        and motion["effect"] in ("改变位置", "释放", "改变姿态")
        and obj
        and target
        and obj != target
        and q.count(obj) == q.count(target) == 1
    ):
        link = re.search(
            r"(?:将|把)(?:[^把将并后，。]{1,14}的)?"
            + re.escape(obj)
            + r"([一-鿿]{1,3}(?:进|入|到|至|在|向|回|上))"
            + re.escape(target),
            q,
        )
        if link and not re.search(
            r"然后|再|并|同时|不|没|未|待|尝试|计划|准备|请勿|禁止", q
        ):
            return {
                **unit,
                "modelVerb": unit["verb"] or "缺失",
                "verb": link[1],
                "reviewFlags": [
                    x
                    for x in unit.get("reviewFlags", [])
                    if x != "动作词与原文事实未对齐"
                ],
            }
    if not unit["verb"]:
        return unit
    patterns = {
        ("A", "取得控制"): PICK,
        ("A", "改变位置"): PICK,
        ("P", "改变位置"): PLACE + "|" + REPOSITION,
        ("P", "改变姿态"): REPOSITION + "|" + PLACE,
        ("VA", "独立视觉判断"): CHECK,
        ("K", "身体动作"): BODY,
        ("Z", "连接或固定"): Z,
        ("Z", "改变形态"): Z,
        ("B", "操纵控制件"): PRESS,
        ("PROC", "设备过程"): WAIT,
    }
    pattern = patterns.get((f, motion["effect"]))
    if motion["effect"] == "保持控制":
        # Holding is a state. Exclude the possibility that the hand has a separate goal here.
        from .sequence import GRIP

        if re.search(PICK + "|" + PLACE + "|" + CHECK + "|" + PRESS + "|" + Z, q):
            return unit
        pattern = GRIP
    if not pattern:
        return unit
    hits = list(re.finditer(pattern, q))
    if len(hits) != 1:
        return unit
    actual = hits[0][0]
    if actual in unit["object"] and q.count(actual) == unit["object"].count(actual):
        return unit
    return {
        **unit,
        "modelVerb": unit["verb"],
        "verb": actual,
        "reviewFlags": [
            x for x in unit.get("reviewFlags", []) if x != "动作词与原文事实未对齐"
        ],
    }
