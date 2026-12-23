"""Two independent gates surrounding ZEN. Rebuild expectations from source on every edit."""

import hashlib
import json
import re
from collections import Counter, defaultdict

from .events import event_key
from .language import standardize
from .lexicon import match
from .policy import card_row, policy
from .professional import evidence_text
from .scope import state
from .semantic import (
    BODY,
    CHECK,
    CONTROL,
    HAND,
    JOIN,
    PICK,
    PLACE,
    PRESS,
    REPOSITION,
    WAIT,
    WALK,
    Z,
)
from .semantic_facts import apply_facts, number
from .timing import TMU

PASS = "已通过审核"
MISSING = "缺少必要参数"
AMBIG = "语义存在歧义"
RULE = "规则冲突"
CATEGORY = "类别冲突"
HUMAN = "需要人工审核"
CONFIRMED = "已人工确认"


def fingerprint(data):
    # Browser JSON serialization normalizes integer-valued floats (e.g. 2.0 to 2).
    def canonical(value):
        if isinstance(value, dict):
            return {k: canonical(v) for k, v in value.items()}
        if isinstance(value, (tuple, list)):
            return [canonical(v) for v in value]
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value

    return hashlib.sha256(
        json.dumps(
            canonical(data), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


def signature(a):
    return (
        tuple(a["segmentIds"]),
        (tuple(map(tuple, a["fragments"])), event_key(a)),
        a.get("repeatRole", ""),
    )


_PREDICATES = {
    "A": PICK,
    "P": PLACE + "|" + REPOSITION,
    "K": BODY,
    "B": PRESS,
    "Z": Z,
    "VA": CHECK,
    "PROC": WAIT,
}


def _claims(a, trace):
    """Charge an operation at its source predicate, not its surrounding punctuation.

    Different targets can share a predicate. The same verb and object quoted with
    or without a hand prefix, however, must not create a second billable event.
    """
    if not a["actionFamily"] or a["actionFamily"] == "PROC":
        return
    if a["aiUnits"] and not a["boundary"]:
        for sid, spans, _, obj, target in event_key(a):
            for start, end in spans:
                for i in range(start, end):
                    yield (sid, i, a["repeatRole"]), (obj, target)
        return
    verb = a["verb"]
    fallback = _PREDICATES.get(a["actionFamily"])
    for e in trace["events"]:
        q = e["quote"]
        # A single pickup includes the placement. Both parts are occupied.
        pattern = fallback
        if a["actionFamily"] == "A":
            pattern = PICK + "|" + PLACE
        if verb and verb in q and a["actionFamily"] != "A":
            pattern = re.escape(verb)
        if not pattern:
            continue
        patient = tuple(a[k] if a[k] in q else "" for k in ("object", "target"))
        for m in re.finditer(pattern, q):
            for i in range(m.start(), m.end()):
                yield (e["segmentId"], e["start"] + i, a["repeatRole"]), patient


def _distinct_patients(x, y):
    # A shortened name for an object is not independent evidence.
    return any(a and b and a not in b and b not in a for a, b in zip(x, y))


class EvidenceIndex:
    def __init__(self, refs, actions, traces, excluded):
        self.exact = {}
        self.sources = defaultdict(list)
        self.excluded = defaultdict(list)
        self.duplicates = set()
        billed = defaultdict(dict)
        self.pairs = defaultdict(list)
        # Two normalized acquisitions with distinct verbs can still describe
        # only one grab. Independent targets or explicit repetition are separate.
        acquisitions = {}
        for x in excluded:
            self.excluded[x["segmentId"]].append(x)
        for ref in refs:
            self.exact[signature(ref)] = ref
            self.sources[tuple(ref["segmentIds"])].append(ref)
        for a, trace in zip(actions, traces):
            if trace["events"] and a["segmentIds"]:
                if (
                    a["actionFamily"] == "A"
                    and a["object"]
                    and not a["target"]
                    and a["aiUnits"]
                ):
                    for sid in a["segmentIds"]:
                        tag = (sid, a["hand"], a["object"])
                        if tag in acquisitions and not re.search(
                            r"再次|重新|另取|分别|依次|逐一|松手|放下", a["sourceText"]
                        ):
                            self.duplicates.update((acquisitions[tag], id(trace)))
                        acquisitions[tag] = id(trace)
                claims = set(_claims(a, trace))
                if not claims:
                    key = (
                        tuple(e["id"] for e in trace["events"]),
                        event_key(a),
                        a["repeatRole"],
                    )
                    claims.add((key, ("", "")))
                for key, roles in claims:
                    for prior, previous in billed[key].items():
                        if previous != id(trace) and not _distinct_patients(
                            prior, roles
                        ):
                            self.duplicates.update((previous, id(trace)))
                    billed[key][roles] = id(trace)
            if a["repeatRole"]:
                self.pairs[signature(a)[:2]].append(a)

    def lookup(self, a, trace):
        key = signature(a)
        expected = self.exact.get(key)
        # Manual split operations may lose fragment boundaries. Never assume there
        # was only one goal when a source admits several.
        if expected is None:
            matches = self.sources[key[0]]
            if len(matches) == 1:
                expected = matches[0]
        duplicate = id(trace) in self.duplicates
        forbidden = any(
            e["start"] < x["end"] and x["start"] < e["end"]
            for e in trace["events"]
            for x in self.excluded[e["segmentId"]]
            if not x.get("stateOnly")
        )
        return expected, duplicate, forbidden


def phrase_family(text):
    from .semantic import _TOOL
    from .scope import execution_scope

    from .intent import intent
    physical = intent(text.rstrip("。"))
    if physical and physical[0] == "body":
        return {"K"}
    if physical and physical[0] == "process":
        return {"PROC"}
    if physical and physical[0] == "orient":
        return {"Z", "P"}
    text = execution_scope(text)
    # A completed relative clause describes the patient, not a fresh grasp.
    text = re.sub(r"(?:" + PICK + r")(?:过|好|了)?的(?=[^，。；])", "", text)
    if re.search(WAIT, text) and not re.search(PICK + "|" + PRESS, text):
        return {"PROC"}
    if (
        re.search(PICK, text)
        and re.search(r"放回|归位|归还", text)
        and re.search(_TOOL + "|使用|对准|刀|枪|锤|工具|钳|钻", text)
    ):
        return {"H", "A"}
    if re.search(PICK, text):
        return {"A"}
    if re.search(PRESS, text) and re.search(CONTROL, text):
        return {"B", "Z"}
    if re.search(BODY, text):
        return {"K"}
    if re.search(CHECK, text):
        return {"VA"}
    if re.search(REPOSITION, text):
        return {"P", "Z"} if re.search(Z, text) else {"P"}
    if re.search(PLACE, text):
        return {"P"}
    if re.search(Z, text):
        return {"Z"}
    return set()


def expected_fields(a, decision=None):
    f, p = a["actionFamily"], a["parameters"]
    required = []
    if f in ("A", "P", "H", "B") or (f == "Z" and p.get("类型") != "固定或松开"):
        if "距离cm" not in p:
            required.append("距离档")
    if f == "A":
        if "重量kg" not in p:
            required.append("重量档")
        if (decision or a)["parameters"].get("重量档") == "轻":
            required.append("抓取")
    if f in ("A", "P", "H"):
        required.append("放置")
    if f in ("K", "B", "Z", "VA"):
        required.append("类型")
    missing = [k for k in required if k not in p]
    if f and f != "PROC":
        if a["quantity"] is None:
            missing.append("数量")
        if a["frequency"] is None:
            missing.append("频率")
    return missing


def before(a, desc, trace, index, rules, defaults, manual_ref=None, events=()):
    issues = []

    def block(kind, msg):
        if msg and not any(r["message"] == msg for r in issues):
            issues.append(dict(stage="编码前", status=kind, message=msg))

    ref, duplicate, forbidden = (
        index.lookup(a, trace) if a["segmentIds"] else (manual_ref, False, False)
    )
    f, p = a["actionFamily"], a["parameters"]
    src = evidence_text(ref or a)
    # Category evidence belongs to the selected event. A neighbouring
    # acquisition, machine button or inspection cannot veto this predicate.
    scoped = [
        e
        for e in events
        if e.get("actionEvidence") and e["standalone"] and e["originalVerb"]
    ]
    if len(scoped) == 1 and not a["boundary"]:
        proof = scoped[0]["actionEvidence"]["quote"]
        if proof and proof in src:
            src = proof
    claimed = phrase_family(desc)
    manual = set(a["manualFields"])
    model = bool(a["aiUnits"] and not a["boundary"])
    auto_model = model and "standardDescription" not in manual
    alternatives = {x["family"] for x in (ref or a).get("suggestions", ())}
    change = bool(ref and ref["actionFamily"] != f and "actionFamily" in manual)
    selected = change and (f in alternatives or f in phrase_family(src))
    if change and len(scoped) == 1 and not a["repeatRole"]:
        from .fact_audit import COMPATIBLE

        concept = scoped[0]["actionConcept"]
        if (
            concept in COMPATIBLE
            and f not in COMPATIBLE[concept]
            and f not in alternatives
        ):
            block(
                CATEGORY, "人工类别与该动作的物理行为冲突，请核对手别、对象及操作目的"
            )
    if model or change or a["boundary"]:
        # Check genuinely incompatible evidence; an absent verb in our vocabulary is not a veto.
        supported = phrase_family(src)
        if supported and f and f not in supported and not a["repeatRole"]:
            if supported == {"K"} and f in ("A", "P") and re.search(PLACE, src):
                pass
            elif not (f == "Z" and re.search(Z, src) and not re.search(CONTROL, src)):
                block(CATEGORY, "动作与原文中的明确类别证据冲突")
        if (
            f == "B"
            and not re.search(CONTROL, src)
            and not re.search("控制件|调节件|操纵装置", src)
        ):
            block(CATEGORY, "B01 缺少操纵控制件的证据，不能将工件按压作为启动")
        if (
            f == "Z"
            and not a["repeatRole"]
            and re.search(CONTROL, src)
            and re.search(PRESS, src)
        ):
            block(RULE, "B01 首次控制件操作不能直接判为后续周期")
        # The predicate is independently aligned in unit_action. A noun hit alone
        # never licenses an invented verb, nor is dictionary membership required.
        if model and not (
            ref and ref["verb"] and any(o["verb"] for o in ref["observations"])
        ):
            block(AMBIG, "模型动作没有可核对的原文动作证据")
        if model and f == "A" and not re.search(PICK, src) and re.search(PLACE, src):
            block(CATEGORY, "A01 只有放置证据，需确认是否取得控制")
    if change and not selected and model and not phrase_family(src) and not claimed:
        block(CATEGORY, "人工类别缺少可核对的依据")
    if f and (
        (claimed and f not in claimed and not auto_model)
        or (ref and ref["actionFamily"] and f != ref["actionFamily"] and not selected)
    ):
        block(CATEGORY, "原文、标准动作与所选类别不一致，请核实类别")
    if not a["sourceText"].strip() or not desc.strip(" 。") or not trace["events"]:
        block(MISSING, "缺少原始动作证据或有效描述")
    if (
        forbidden
        or state(src) not in ("完成", "不确定")
        or state(desc) not in ("完成", "不确定")
    ):
        block(RULE, "N01 否定、未完成、条件或附带动作不可计码")
    if not ref:
        block(HUMAN, "原文不支持当前拆合边界，需核对动作来源、顺序和独立目的")
    elif ref.get("repeatRole", "") != a["repeatRole"]:
        block(RULE, "B01 重复动作必须保留首次和后续两行")
    if duplicate:
        block(RULE, "同一原文证据重复计码，请核对拆分和数量")
    # One unsupported change of control cannot by itself establish an
    # independent placement or a body movement. Keep the raw alternative.
    if auto_model and not selected and len(a["aiUnits"]) == 1:
        proposed = a["aiUnits"][0]
        effect = (proposed.get("motion") or {}).get("effect")
        if proposed["family"] == f and effect == "取得控制":
            if f == "P" and not a["heldConfirmed"] and not a["target"]:
                block(
                    CATEGORY,
                    "模型同时主张取得控制和已持物定位，缺少独立定位依据，请核对控制状态及动作目的",
                )
            if f == "K":
                block(
                    CATEGORY, "模型将取得物体控制权与身体动作混淆，请核对独立身体动作"
                )
    if model and a["hand"] in ("左手", "右手") and a["object"] and a["verb"]:
        clauses = re.split(r"[，,。；;\n]", a["sourceText"])
        anchored = {
            h
            for q in clauses
            if a["object"] in q and a["verb"] in q
            for h in re.findall(r"左手|右手", q)
        }
        if len(anchored) == 1 and a["hand"] not in anchored:
            block(RULE, "模型手别与对象、动作所在原文分句不一致")
    if (
        model
        and a["inputMode"] == "视频观察记录"
        and any(o["completion"] != "完成" for o in (ref or a)["observations"])
    ):
        block(HUMAN, "视频未证实动作完成")
    if not f:
        if not events or all(not e.get("originalVerb") for e in events):
            block(AMBIG, "语义提取失败，请说明实际执行的动作和对象")
        elif not any(e.get("object") or e.get("objectName") for e in events):
            block(AMBIG, "对象识别失败，请明确物料、工具或控制件")
        else:
            block(AMBIG, "现有证据不满足工序卡进入条件，请说明操作目的和结果")
    if (
        f
        and not claimed
        and not auto_model
        and a["standardDescription"]
        and ref
        and not any(v and v in desc for v in (ref["verb"], src))
    ):
        block(AMBIG, "标准动作与原文动作缺少可核对的对应关系")
    if (
        a["evidence"] not in ("explicit", "inferred")
        or state(desc) == "不确定"
        or (ref and ref["evidence"] not in ("explicit", "inferred"))
    ):
        block(AMBIG, "动作发生情况、对象或必要条件尚未证实")
    if ref:
        if ref["actor"] and ref["actor"] != a["actor"]:
            block(RULE, "动作主体与原文不一致")
        if ref["hand"] and a["hand"] != ref["hand"]:
            block(RULE, "动作手别与原文不一致")
        if (
            f not in ("VA", "K", "PROC")
            and a["hand"]
            and (hand := re.search(HAND, desc))
            # Multi-phase statements can start with the acquiring hand and end
            # in a two-hand placement. Require the exact ordered source phases.
            and not (
                f == "A"
                and len(scoped) > 1
                and a["hand"] == "双手"
                and len({e["hand"] for e in scoped if e["hand"]}) > 1
                and desc.rstrip("。") == evidence_text(ref).rstrip("。")
            )
            and hand[0].replace("两手", "双手") != a["hand"].replace("两手", "双手")
        ):
            block(RULE, "标准动作手别与原文不一致")
        for key, label in (
            ("object", "对象"),
            ("origin", "起点"),
            ("target", "目标"),
            ("tool", "工具"),
        ):
            value = ref[key]
            if value and (
                a[key] != value
                or (
                    key != "origin"
                    and not auto_model
                    and value not in desc
                    and f not in ("PROC", "")
                    and value not in (ref["method"],)
                )
            ):
                block(RULE, f"{label}与原文不一致或在标准动作中丢失，请核实“{value}”")
            if a[key] and a[key] != value and a[key] not in src:
                block(RULE, f"原文中无法核实{label}")
        if ref["parallelGroup"] != a["parallelGroup"]:
            block(RULE, "并行关系发生变化，请重新核对控制条件")
        # User corrections may replace a recorded measurement, never the physical
        # limits, control-cycle split or a hard constraint from the execution card.
        given = ref["parameters"]
        for measure, band, ranges in [
            ("重量kg", "重量档", "重量公斤"),
            ("距离cm", "距离档", "距离厘米"),
        ]:
            if measure in given and (
                given[measure] != p.get(measure) or given.get(band) != p.get(band)
            ):
                grade = next(
                    (
                        g
                        for _, hi, g in rules["参数"][ranges]
                        if 0 <= given[measure] <= hi
                    ),
                    None,
                )
                if grade is None or given.get(band, grade) != grade:
                    block(RULE, f"原文{measure}超出范围或与{band}矛盾")
        if not change and given.get("类型") and given.get("类型") != p.get("类型"):
            block(RULE, "动作类型与原文或专业规则不一致")
        for k, label in (("quantity", "数量"), ("frequency", "频率")):
            if ref[k] is not None and (
                ref[k] <= 0
                or (
                    a[k] != ref[k]
                    and (
                        a["repeatRole"]
                        or "Z02" in ref["ruleHints"]
                        or (f == "K" and k == "quantity" and a["verb"] != "行走")
                    )
                )
            ):
                block(RULE, label + "与原始次数、分摊或动作规则不一致")
    check_conditions(a, ref, index, rules, defaults, block)
    if a["standardDescription"] and f and not auto_model:
        check_description(a, ref, src, desc, rules, block)
    for issue in dict.fromkeys([a["issue"], ref["issue"] if ref else ""]):
        for msg in filter(None, issue.split("；")):
            if (
                msg == "取物后的目标位置或独立目的需核实"
                and f == "A"
                and ref
                and ref["object"]
                and not ref["tool"]
            ):
                continue
            if (
                msg == "请确认此前是否已持有对象，或应与拿取合并"
                and f == "P"
                and a["heldConfirmed"]
            ):
                continue
            if (
                msg == "请确认逐字书写的字符数"
                and "quantity" in a["manualFields"]
                and a["quantity"]
                and a["quantity"] > 0
            ):
                continue
            if (
                msg in ("需要实际行走米数", "核实台阶步数")
                and f == "K"
                and a["quantity"]
                and a["quantity"] > 0
            ):
                continue
            if msg == "需要实际行走米数" and f == "K" and not a["quantity"]:
                continue
            invalid = any(
                word in msg
                for word in (
                    "冲突",
                    "矛盾",
                    "必须为正数",
                    "不一致",
                    "需明确正整数",
                    "超出范围",
                )
            )
            block(RULE if invalid else MISSING if "需要实际" in msg else HUMAN, msg)
    return issues, ref


def check_conditions(a, ref, index, rules, defaults, block):
    f, p = a["actionFamily"], a["parameters"]
    if f in ("A", "P", "B", "H") and not (
        a["object"] or a["tool"] or "L02" in a["ruleHints"]
    ):
        block(MISSING, "缺少可核对的动作对象或工具")
    if (
        f == "A"
        and not a["target"]
        and not (ref and (ref["object"] or "L02" in ref["ruleHints"]))
    ):
        block(MISSING, "缺少可核对的取物对象或独立目的")
    if f == "H" and not re.search("放回|归位|归还|放还|挂回|插回|归架", evidence_text(ref or a)):
        block(RULE, "H01 缺少工具放回证据")
    if f == "H" and a.get("aiUnits") and not re.search(PICK, evidence_text(ref or a)):
        block(RULE, "H01 缺少完整工具取用过程，单独移动或加工须另判")
    if f == "Z" and not a["object"] and not a["tool"]:
        block(MISSING, "缺少可核对的独立执行对象")
    if f == "VA" and not p.get("类型"):
        block(MISSING, "缺少独立视力判断依据")
    if f == "VA" and not a["object"]:
        block(MISSING, "缺少独立判断对象")
    if f == "K" and p.get("类型") == WALK and a["quantity"] is None:
        block(MISSING, "请填写行走米数、独立转身次数或台阶数")
    if f in ("K", "Z") and not p.get("类型"):
        block(
            MISSING,
            policy(rules)["B01"]["未明"]
            if a["repeatRole"] == "following"
            else "缺少必要动作类型",
        )
    config = policy(rules)
    extra = set(p) - set(config["参数字段"].get(f, []))
    if extra or (p.get("类型") == "固定或松开" and ("距离档" in p or "距离cm" in p)):
        block(RULE, "存在当前类别不适用的参数")
    if f and f != "PROC":
        for k, v in p.items():
            if k in ("重量档", "距离档", "抓取", "放置"):
                allowed = (
                    {1, 2, 3}
                    if k == "距离档"
                    else {
                        c["条件"][k] for c in rules["编码"]["条件表"] if k in c["条件"]
                    }
                )
                if v not in allowed:
                    block(RULE, k + "不符合工序卡")
    if (
        f == "B"
        and a["quantity"] is not None
        and a["quantity"] != config["B01"]["首次数量"]
    ):
        block(RULE, "B01 首次启动只计一次，重复执行需单独判 Z")
    if a["repeatRole"]:
        pair = index.pairs[signature(a)[:2]]
        expected = index.exact.get((*signature(a)[:2], "following"))
        if (
            [(k["repeatRole"], k["actionFamily"]) for k in pair]
            != [("first", "B"), ("following", "Z")]
            or not expected
            or pair[0]["quantity"] != 1
            or pair[1]["quantity"] != expected["quantity"]
            or (pair[0]["frequency"] or defaults["频率"])
            != (pair[1]["frequency"] or defaults["频率"])
        ):
            block(RULE, "B01 首次和后续行缺失、顺序、类别、数量或分摊不一致")
        if (
            f == "Z"
            and p.get("类型")
            and p["类型"] not in {r["类型"] for r in config["B01"]["后续"]}
        ):
            block(RULE, "Z01 控制件重复操作缺少工具移回或施力固定的依据")
    for k in ("quantity", "frequency"):
        if a[k] is not None and a[k] <= 0:
            block(RULE, "数量和频率须为正数")
    if f and f != "PROC":
        for field, ranges, band in (
            ("重量kg", "重量公斤", "重量档"),
            ("距离cm", "距离厘米", "距离档"),
        ):
            if field in p:
                level = next(
                    (
                        val
                        for lo, hi, val in rules["参数"][ranges]
                        if 0 <= p[field] <= hi
                    ),
                    None,
                )
                if level is None or p.get(band, level) != level:
                    block(RULE, f"{field}超出范围或与{band}矛盾")
        if p.get("类型") and not any(
            row["类别"] == f and row["条件"].get("类型") == p["类型"]
            for row in rules["编码"]["条件表"]
        ):
            block(RULE, "类型与工序卡不符")


# Independent audit of edits. Classifying only the first verb does not detect
# appended actions, repeated operations or newly introduced placement goals.
_CLAIM = re.compile(
    "|".join(f"(?P<{key}>{pattern})" for key, pattern in _PREDICATES.items())
)


def _claim_counts(text, ref):
    for key in ("object", "origin", "target", "tool"):
        if ref[key]:
            text = text.replace(ref[key], " ")
    counts = Counter(m.lastgroup for m in _CLAIM.finditer(text))
    # A new concept after a connector is a review signal, never an MTM class.
    concepts = {
        c
        for hit in match(text)
        if hit["primary"] and hit["slot"] == "VERB"
        for c in hit["concepts"]
    }
    return counts, concepts


def check_description(a, ref, src, desc, rules, block):
    f, p = a["actionFamily"], a["parameters"]
    config = policy(rules)
    if ref:
        # A normalized verb may differ from the source spelling. Allow both
        # representations, but do not sum their action counts.
        original, source_concepts = _claim_counts(src, ref)
        canonical, normalized_concepts = _claim_counts(standardize(ref), ref)
        proposed, concepts = _claim_counts(desc, ref)
        if proposed - (original | canonical):
            block(RULE, "人工标准描述增加了无原文依据的动作或重复次数，请核实动作边界")
        elif concepts - (source_concepts | normalized_concepts) and re.search(
            JOIN + "|[，,；;]", desc
        ):
            block(HUMAN, "改写引入其他动作概念，请对照原文核实操作目的和拆合")
    if ref and f in ("A", "P", "B", "Z", "VA"):
        if ref["origin"] and ref["origin"] not in desc:
            block(RULE, "标准动作缺少原文中的来源位置")
        if f == "A" and ref["target"] and not re.search(PLACE, desc):
            block(RULE, "标准动作缺少明确的放置关系")
        if f in ("B", "Z") and ref["verb"] and ref["verb"] not in desc:
            block(RULE, "执行方式与原文不同")

    if (
        f in ("B", "Z")
        and re.search(CONTROL, desc)
        and a["object"]
        and not re.search(
            r"(?:按下|按动|按压|按|踩下|踩踏|扳动|转动|旋转|触发|拉动|拨动|推动|松开)"
            + re.escape(a["object"]),
            desc,
        )
    ):
        block(RULE, "控制件名称或操作方式与原文不一致")
    if (
        f == "B"
        and any(w in desc for w in config["B01"]["组合信号"])
        and p.get("类型") != "组合"
    ):
        block(RULE, "描述中的组合启动条件与类型不符")
    if f == "Z" and a["repeatRole"] == "following":
        if re.search("往复|双向|按下并松开", desc) and p.get("类型") != "动作次序":
            block(RULE, "双向动作与所选周期类型不符")
    if f == "K":
        if (
            ref
            and ref["verb"]
            and ref["verb"] not in desc
            and not (ref["verb"] == "行走" and re.search("走|步行", desc))
        ):
            block(RULE, "身体动作与原文不一致")
    if (
        f in ("A", "P", "H")
        and re.search("拧紧|按下|检查|等待", desc)
        and not re.search("拧紧|按下|检查|等待", src)
    ):
        block(RULE, "标准描述新增了未证实的独立目的")
    verify = dict(
        actionFamily=f,
        parameters={},
        ruleHints=[],
        issue="",
        quantity=None,
        frequency=None,
    )
    apply_facts(verify, desc)
    for k, v in verify["parameters"].items():
        if p.get(k) != v:
            block(RULE, f"标准描述中的{k}与参数不一致")
    if verify["quantity"] is not None and verify["quantity"] != a["quantity"]:
        block(RULE, "标准描述与动作次数不一致")
    if verify["issue"]:
        block(RULE, verify["issue"])
    if (
        f == "K"
        and (m := re.search(r"行走(\d+(?:\.\d+)?)米", desc))
        and number(m[1]) != a["quantity"]
    ):
        block(RULE, "标准描述的行走米数与数量不一致")


def after(a, desc, d, rules, defaults):
    """Check the actual ZEN output via an independent inverse table lookup."""
    code = d["code"]
    f = a["actionFamily"]
    if f == "PROC" and not code:
        return []

    def error(msg):
        return [dict(stage="编码后", status=RULE, message=msg)]

    if not code:
        return error(d["reviewReason"] or "未唯一匹配允许的工序码")
    if (
        code not in rules["编码"]["允许清单"]
        or a["evidence"] not in ("explicit", "inferred")
        or state(desc) != "完成"
    ):
        return error("动作状态或代码不符合工序卡")
    if not TMU.get(code) or TMU[code] <= 0:
        return error("代码缺少有效的标准时值")
    matched = [r for r in rules["编码"]["条件表"] if r["基础码"] == code[:2]]
    if (
        len(matched) != 1
        or matched[0]["类别"] != f
        or (
            phrase_family(desc)
            and f not in phrase_family(desc)
            and not (
                a.get("aiUnits") and "standardDescription" not in a["manualFields"]
            )
        )
    ):
        return error("代码与标准动作或工序类别不一致")
    row = matched[0]
    original = card_row(code[:2])
    if (
        not original
        or row["条件"] != original["条件"]
        or row["类别"] != original["类别"]
        or row["需距离后缀"] != original["需距离后缀"]
    ):
        return error("决策表与 P1 工序卡的定义不一致")
    params = d["parameters"]
    if row["需距离后缀"] and "距离档" not in params:
        return error("缺少实际距离档")
    for key, measure, ranges in (
        ("重量档", "重量kg", "重量公斤"),
        ("距离档", "距离cm", "距离厘米"),
    ):
        if key not in params:
            continue
        level = a["parameters"].get(key, defaults[key])
        if measure in a["parameters"]:
            level = next(
                (
                    grade
                    for _, upper, grade in rules["参数"][ranges]
                    if a["parameters"][measure] <= upper
                ),
                None,
            )
        if key == "重量档" and a["parameters"].get("难搬"):
            level = {"轻": "中", "中": "重"}.get(level)
        if level != params[key]:
            return error(key + "与原始实测值或适用规则不一致")
    if any(params.get(k) != v for k, v in row["条件"].items()):
        return error("代码条件与实际参数不一致")
    if code[2:] != (str(params.get("距离档")) if row["需距离后缀"] else ""):
        return error("距离后缀与选用档位不一致")
    for k, label in (("quantity", "数量"), ("frequency", "频率")):
        fallback = (
            policy(rules)["B01"]["首次数量"]
            if f == "B" and k == "quantity"
            else defaults[label]
        )
        if d[k] != (a[k] if a[k] is not None else fallback) or d[k] <= 0:
            return error("编码后的数量或频率已改变")
    if f == "B" and d["quantity"] != 1 or (a["repeatRole"] == "following" and f != "Z"):
        return error("重复操作违反 B01")
    if (
        f == "Z"
        and a["repeatRole"] == "following"
        and code[:2] not in {r["基础码"] for r in policy(rules)["B01"]["后续"]}
    ):
        return error("后续动作类型与 B01 不符")
    for k, val in params.items():
        if k == "重量档" and params.get("难搬"):
            continue
        if (
            k in ("距离档", "重量档")
            and ("距离cm" if k == "距离档" else "重量kg") in a["parameters"]
        ):
            continue
        default_key = "B类型" if k == "类型" and f == "B" else k
        if val != a["parameters"].get(k, defaults.get(default_key)):
            return error(f"{k}未按原文或允许的默认值处理")
    return []
