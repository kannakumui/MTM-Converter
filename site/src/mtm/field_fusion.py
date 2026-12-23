"""Bind local & model observations before building billable units, not after pricing them."""

from collections import defaultdict
from typing import Literal
import re

from .fact_audit import EFFECTS, bind
from .models_base import Record
from .roles import events, nominal_context
from .semantic import HAND
from .sequence import refers
from .scope import state
from .ledger import Ledger, alias, MOVE, is_goal, REST, RESULT, can_continue, adjacent_reference


class Decision(Record):
    field: str
    source: str
    status: Literal["已采纳", "已纠正", "已拒绝", "存在冲突", "证据不足", "待人工确认"]
    value: str
    original: str
    reason: str
    applied: bool = False


def decision(k, raw, value, status, reason, applied=False):
    return Decision(
        field=k,
        original=raw or "",
        value=value or "",
        status=status,
        reason=reason,
        source="AI" if status == "已采纳" else "AI 提议，原文校验",
        applied=applied,
    ).model_dump()


def role_slot(e, field, value):
    q = e["actionEvidence"]["quote"]
    v = e["originalVerb"]
    k = e["actionConcept"]
    if not value or value not in q:
        return False
    if field == "hand":
        return k != "body" and bool(re.fullmatch(HAND, value))
    if field == "actor":
        return value in q[: q.find(v)]
    if field == "direction":
        return k in MOVE | {"force"} and bool(
            re.fullmatch(r"(?:[向朝往][前后上下左右内外]|[顺逆]时针)(?:方|侧)?", value)
        )
    if field == "quantity":
        from .roles import QTY

        return (
            bool(re.fullmatch(QTY, value)) and e["object"] and value + e["object"] in q
        )
    prefix = q.partition(value)[0]
    if field == "target":
        return bool(
            k in MOVE | {"body", "control", "transfer"}
            and re.search(r"(?:到|往|向|至|入|在|回|于|进|给)$", prefix)
            and v in prefix
            and not prefix.endswith("从")
        )
    if field == "origin":
        return prefix.endswith(("从", "由", "自"))
    if field == "tool":
        return prefix.endswith(("使用", "用", "借助", "利用", "通过"))
    if field == "object":
        return bool(
            k not in ("body", "process", "goal", "result")
            and value not in (e["targetLocation"], e["sourceLocation"], e["tool"])
            and not re.fullmatch(HAND, value)
            and (
                prefix.endswith(("将", "把", v))
                or q.startswith(value + v)
                or (e.get("quantity") and prefix.endswith(v + e["quantity"]))
            )
        )
    return False


def new_predicate(unit, pool, unparsed=False):
    """Recover a previously unparsed predicate only within its literal argument slot."""
    q = unit["quote"]
    v = unit["verb"]
    obj = unit["object"]
    if (
        not v
        or len(v) < 2
        or not obj
        or v not in q
        or obj not in q
        or v in obj
        or unit["completion"] != "完成"
    ):
        return None
    if state(q) != "完成" or is_goal(q) or REST.fullmatch(q) or RESULT.fullmatch(q):
        return None
    # Allow a patient before its predicate as well as verb-object order.
    # In a causative construction it is the patient that undergoes the change.
    pos = q.partition(obj)[0]
    marked = pos.endswith(("使", "使得", "让", "令", "将", "把"))
    adjacent = marked and obj + v in q
    if q.count(v) != 1 or q.count(obj) != 1 or re.fullmatch(HAND, obj):
        return None

    def replaceable(e):
        if e["actionConcept"] == "unknown" and not e["originalVerb"]:
            return True
        # A dictionary match inside a nominal complement can create a spurious
        # custody record. A real, independently supported grip must survive.
        if not (
            unparsed
            and adjacent
            and len(pool) == 1
            and e["actionConcept"] == "hold"
            and not e["standalone"]
            and not e["parallelGroup"]
            and e["object"]
            and e["originalVerb"]
            and not e["contextEvidence"]
            and unit["relation"] not in ("同时", "中断")
        ):
            return False
        tail = q.partition(obj)[2]
        noun = e["originalVerb"] + e["object"]
        return (
            tail.endswith(noun)
            and len(tail) > len(noun)
            and not re.search(r"然后|同时|再|并|且|后|接着|左右手", tail)
            and not re.search(HAND, tail)
        )

    opt = [
        e
        for e in pool
        if replaceable(e)
        and e["executionStatus"] == "完成"
        and v in e["quote"]
        and obj in e["quote"]
        and e["quote"] in q
        and e["sourceText"].count(e["quote"]) == 1
    ]
    if len(opt) != 1:
        return None
    e = opt[0]
    part = e["quote"]
    if nominal_context(part, part.index(v), part.index(v) + len(v)) or not (
        v + obj in part or adjacent or "将" + obj in part or "把" + obj in part
    ):
        return None
    effect = (unit.get("motion") or {}).get("effect")
    # Do not assert acquisition or release on the basis of an unfamiliar term.
    concept = {
        "改变位置": "move",
        "改变姿态": "orient",
        "改变形态": "deform",
        "独立视觉判断": "inspect",
        "使用工具": "tool",
        "连接或固定": "assemble",
    }.get(effect, "unknown")
    if concept == "inspect" and not re.search("核|辨|验|查|审|视|看|读|检", v):
        return None
    if (
        concept == "unknown"
        and not (adjacent and unit.get("modelVerb") and v == unit["goal"])
    ) or (
        concept == "tool"
        and not role_slot(
            dict(e, originalVerb=v, actionConcept=concept), "tool", unit["tool"]
        )
    ):
        return None
    if e["actionConcept"] == "hold" and concept not in ("move", "orient", "unknown"):
        return None
    return e, dict(
        originalVerb=v,
        purpose=unit["goal"] if unit["goal"] in q else "",
        hypotheses=[concept],
        rolePattern="原文角色与模型物理变化待确认",
        object=obj,
        actionConcept=concept,
        confidence="待核实",
        linkBasis="原文谓词与对象可定位，物理含义由模型推断，需核实",
    )


ROLE_KEYS = {
    "object": "object",
    "hand": "hand",
    "origin": "sourceLocation",
    "target": "targetLocation",
    "tool": "tool",
    "actor": "actor",
    "quantity": "quantity",
    "direction": "direction",
}


def integrate(segments, units, corroboration=()):
    base = Ledger(segments)
    # The independent action parser may already know a narrower, literal
    # patient than the ledger. Do not infer it from a substring alone.
    confirmed_spans = defaultdict(set)
    unparsed = set()
    grounded = set()
    for row in corroboration:
        if (not row.get("actionFamily") and not row.get("object")) or (
            row.get("analysisSource") == "AI 事实与原文联合审核"
            and row.get("evidence") == "inferred"
        ):
            unparsed.update(row.get("segmentIds", []))
        else:
            grounded.update(row.get("segmentIds", []))
        if (
            len(row.get("segmentIds", [])) == 1
            and row.get("object")
            and row.get("verb")
        ):
            confirmed_spans[row["segmentIds"][0], row["verb"]].add(row["object"])

    unparsed.difference_update(grounded)
    proposals = defaultdict(list)
    records = []
    amendments = defaultdict(dict)
    for index, u in enumerate(units):
        from .reconcile import clean

        u = {
            k: clean(v) if k in (*ROLE_KEYS, "goal") and isinstance(v, str) else v
            for k, v in u.items()
        }
        sid = u["segmentId"]
        pool = base.by_id.get(sid, [])
        hits = bind(u, pool)
        paraphrase = False
        # A normalized motion label does not prove a verb. An independently
        # located unique destination still supports a role in a single clause.
        if (
            not hits
            and u["target"]
            and u["quote"]
            and pool
            and pool[0]["sourceText"].count(u["quote"]) == 1
        ):
            roles = [
                e
                for e in pool
                if e.get("actionEvidence")
                and e["originalVerb"]
                and e["actionEvidence"]["quote"] in u["quote"]
                and role_slot(e, "target", u["target"])
            ]
            if (
                len(roles) == 1
                and roles[0]["executionStatus"] == u["completion"] == "完成"
            ):
                hits, paraphrase = roles, True
        if not hits and (recovery := new_predicate(u, pool, sid in unparsed)):
            e, extra = recovery
            amendments[e["eventId"]].update(extra)
            hits = [e]
        if not hits:
            records.append(
                dict(
                    segmentId=sid,
                    eventId="",
                    quote=u["quote"],
                    span=[],
                    verb=u["verb"],
                    index=index,
                    fields=[
                        decision(
                            "verb",
                            u["verb"],
                            "",
                            "已拒绝",
                            "原文谓词或位置未能独立定位，保留模型原始记录",
                        )
                    ],
                    effects=[],
                    contextEvidence=[],
                )
            )
            continue
        for e in hits:
            key = e["eventId"]
            replaced = e["originalVerb"] if key in amendments else ""
            if key in amendments:
                e = {**e, **amendments[key]}
            proof = e["actionEvidence"]
            q = proof["quote"]
            row = dict(
                segmentId=sid,
                eventId=key,
                quote=q,
                span=[proof["start"], proof["end"]],
                verb=e["originalVerb"],
                index=index,
                fields=[],
                effects=e["physicalChanges"],
                contextEvidence=e["contextEvidence"],
                newEvent=key in amendments,
            )
            proposals[key].append(row)
            records.append(row)
            fields = row["fields"]
            k = e["actionConcept"]
            fields.append(
                decision(
                    "verb",
                    u["verb"],
                    e["originalVerb"],
                    "已纠正" if paraphrase else "已采纳",
                    "只按唯一目标位置对齐，谓词另据原文"
                    if paraphrase
                    else "原文受事与谓词连续，局部匹配“"
                    + replaced
                    + "”可能是名词成分，控制状态待人工确认"
                    if replaced and replaced != e["originalVerb"]
                    else "谓词与原文位置吻合",
                    row["newEvent"],
                )
            )
            expected = e["executionStatus"]
            if expected == "伴随":
                expected = state(q)
            ok = expected == u["completion"]
            fields.append(
                decision(
                    "completion",
                    u["completion"],
                    expected,
                    "已采纳" if ok else "已纠正",
                    "执行状态按原文否定、计划和条件作用域判断",
                )
            )
            motion = u.get("motion") or {}
            # A destination misfiled as the patient must not erase a separate
            # literal reference to the item in transit. Custody is checked below.
            if k == "body" and ok and role_slot(e, "target", u["target"]):
                ref = motion.get("reference", "")
                if (
                    ref
                    and ref != u["object"]
                    and ref in q.partition(e["originalVerb"])[0]
                    and not refers(ref)
                ):
                    fields.append(
                        decision(
                            "carriedObject",
                            ref,
                            ref,
                            "待人工确认",
                            "从明确随行指代核实物料",
                            True,
                        )
                    )
            for f, attr in ROLE_KEYS.items():
                value = (motion if f in ("quantity", "direction") else u).get(f, "")
                if not value:
                    continue
                prior = e[attr]
                if f == "tool" and ok and not prior and e.get("toolObjectId"):
                    # Resolve only to a single live tool with a literal earlier acquisition.
                    antecedent = next(
                        (
                            prev
                            for prev in reversed(base.events[: e["order"]])
                            if prev.get("objectId") == e["toolObjectId"]
                            and prev["actionConcept"] == "acquire"
                            and prev.get("actionEvidence")
                            and prev["executionStatus"] == "完成"
                        ),
                        None,
                    )
                    if (
                        antecedent
                        and value in antecedent["quote"]
                        and alias(antecedent["objectName"], value)
                    ):
                        fields.append(
                            decision(
                                f,
                                value,
                                value,
                                "已采纳",
                                "前序取用工具与当前唯一持有工具一致，实际使用待核实",
                                True,
                            )
                        )
                        row["contextEvidence"] = [
                            *row["contextEvidence"],
                            antecedent["actionEvidence"],
                        ]
                        continue
                if f == "quantity" and role_slot(e, f, value):
                    fields.append(
                        decision(
                            f,
                            value,
                            value,
                            "已采纳",
                            "仅记录工件个数，执行次数另按操作方式核实",
                            not bool(prior),
                        )
                    )
                    continue
                # The prior role can be inherited. Its source is not this model.
                exact = (
                    prior == value
                    and value in q
                    and not (f == "object" and k == "body")
                )
                compatible = (
                    f == "object"
                    and prior
                    and alias(prior, value)
                    and value in q
                    and not refers(value)
                )
                if (
                    f == "object"
                    and k == "body"
                    and value != u["target"]
                    and value in q
                    and role_slot(e, "target", u["target"])
                    and value in q.split(e["originalVerb"])[0]
                    and ok
                ):
                    # Potential accompanying object. The second pass verifies actual
                    # custody at this exact point. Do not turn it into a new grasp.
                    fields.append(
                        decision(
                            "carriedObject",
                            value,
                            value,
                            "待人工确认",
                            "核对前序控制与伴随移动",
                            True,
                        )
                    )
                elif (
                    f == "hand"
                    and prior == value
                    and value in e["quote"]
                    and k != "body"
                    and len(set(re.findall(HAND, e["quote"]))) == 1
                ):
                    fields.append(
                        decision(
                            f, value, value, "已采纳", "同一分句的控制手适用于并列谓词"
                        )
                    )
                elif (
                    f == "object"
                    and expected == "完成"
                    and prior
                    and prior != value
                    and len(value) >= 2
                    and prior in q
                    and prior.startswith(value)
                    and q.count(value) == 1
                    and role_slot(e, f, value)
                    and confirmed_spans[sid, e["originalVerb"]] == {value}
                ):
                    fields.append(
                        decision(
                            f,
                            value,
                            value,
                            "已采纳",
                            "模型对象与独立动作解析一致，按唯一原文位置收窄对象范围",
                            True,
                        )
                    )
                elif (
                    f == "direction"
                    and prior in ("方向", "朝向")
                    and role_slot(e, f, value)
                ):
                    fields.append(
                        decision(
                            f,
                            value,
                            value,
                            "已采纳",
                            "依据实际方向短语替换笼统属性",
                            True,
                        )
                    )
                elif (
                    f == "object"
                    and prior
                    and prior != value
                    and role_slot(e, f, value)
                    and any(
                        other["originalVerb"]
                        and other["originalVerb"] in prior
                        and other["eventId"] != key
                        and other["quote"] == e["quote"]
                        for other in pool
                    )
                    and value in prior
                ):
                    fields.append(
                        decision(
                            f,
                            value,
                            value,
                            "已采纳",
                            "分离原角色中误含的相邻谓词",
                            True,
                        )
                    )
                elif (
                    f in ("object", "tool", "target")
                    and prior
                    and prior != value
                    and role_slot(e, f, value)
                    and ok
                    and expected == "完成"
                    and prior in q
                    and value in prior
                    and len(value) >= 2
                    and (
                        re.fullmatch(
                            r"(?:将|把|从|使用|用|再|然后|并|向[上下左右]|依次|逐个|分别)+",
                            prior.replace(value, "", 1),
                        )
                        or prior.endswith(value)
                        and prior[: -len(value)] in (e["sourceLocation"], e["tool"])
                    )
                ):
                    fields.append(
                        decision(
                            f,
                            value,
                            value,
                            "已采纳",
                            "依据原文语法位置移除误并入对象的角色词",
                            True,
                        )
                    )
                elif exact or compatible:
                    fields.append(
                        decision(
                            f,
                            value,
                            prior,
                            "已采纳",
                            "原文和角色一致，沿用完整名称"
                            if compatible
                            else "与动作级事实吻合",
                        )
                    )
                elif not prior and role_slot(e, f, value):
                    fields.append(
                        decision(
                            f, value, value, "已采纳", "补充原文中可核实的角色", True
                        )
                    )
                elif (
                    f == "object"
                    and value in (e.get("objectName"), e.get("object"))
                    and e["contextEvidence"]
                ):
                    fields.append(
                        decision(f, value, value, "已采纳", "由关联对象与控制证据核实")
                    )
                elif f == "object" and k == "body":
                    fields.append(
                        decision(
                            f,
                            value,
                            "",
                            "已拒绝",
                            "身体动作不能把主体或目的地当作操作对象",
                        )
                    )
                else:
                    fields.append(
                        decision(
                            f,
                            value,
                            prior,
                            "存在冲突" if prior else "证据不足",
                            "候选未定位到当前谓词的独立角色，不改写已核实信息",
                        )
                    )
            reference = clean(motion.get("reference", ""))
            if reference and (antecedent:=adjacent_reference(base,e,reference)):
                fields.append(
                    decision("reference",reference,reference,"已采纳",
                             "相邻原文对象唯一且连续，指代推断待核实",True)
                )
                row["contextEvidence"]=[antecedent["actionEvidence"]]
                reference=""
            if reference and (
                refers(e["object"]) or (e["contextEvidence"] and not e["object"])
            ):
                supported = bool(
                    e["objectId"]
                    and reference in base.catalog[e["objectId"]]["names"]
                    and any(reference in x["quote"] for x in e["contextEvidence"])
                )
                fields.append(
                    decision(
                        "reference",
                        reference,
                        e.get("objectName"),
                        "已采纳" if supported else "证据不足",
                        "核对同一对象的前序控制与原文名称",
                    )
                )
            if (
                e["repetition"]
                and e["repetition"] in q
                and e["repetition"] in (u["known"] + " " + motion.get("quantity", ""))
            ):
                fields.append(
                    decision(
                        "repetition",
                        e["repetition"],
                        e["repetition"],
                        "已采纳",
                        "原文次数和提取值一致，数量与频率仍由参数模块核验",
                    )
                )
            changes = [motion.get("effect"), *motion.get("changes", [])]
            for effect in dict.fromkeys(changes):
                if not effect or effect == "不明":
                    continue
                ok = effect in EFFECTS.get(k, ()) and expected == "完成"
                if effect == "保持控制" and k != "hold":
                    ok = ok and bool(
                        base.states.get(e["stateBefore"], {}).get("gripped")
                    )
                fields.append(
                    decision(
                        "effect",
                        effect,
                        effect if ok else "、".join(e["physicalChanges"]),
                        "已采纳" if ok else "已拒绝",
                        "依据当前物理行为校验，未明示松手不推断释放",
                    )
                )
            # Only the full contract asserts before/after state. No credit
            # for compact fields synthesized by the projection adapter.
            for name, snapshot in (
                ("controlBefore", "stateBefore"),
                ("controlAfter", "stateAfter"),
            ):
                claim = motion.get(name)
                if not claim or claim == "不明":
                    continue
                observation = base.states.get(e[snapshot], {})
                known = (
                    "已控制"
                    if observation.get("gripped") is True
                    else "已释放"
                    if observation.get("released") is True
                    else "未控制"
                    if observation.get("gripped") is False
                    else ""
                )
                fields.append(
                    decision(
                        name,
                        claim,
                        known,
                        "已采纳"
                        if known == claim
                        else "存在冲突"
                        if known
                        else "证据不足",
                        "逐项核对持有与实际释放证据，不据位置自动确认松手",
                    )
                )
            goal = u["goal"]
            if goal:
                # Do not let an inferred goal supply a missing predicate or measurement.
                related = any(
                    x and x in goal and x in q
                    for x in [e["originalVerb"], e["object"], e["targetLocation"]]
                )
                grounded = goal in q or (
                    related and all(t in q for t in re.findall(r"\d+(?:\.\d+)?", goal))
                )
                fields.append(
                    decision(
                        "goal",
                        goal,
                        goal if grounded else e["purpose"],
                        "已采纳"
                        if goal in q
                        else "待人工确认"
                        if grounded
                        else "证据不足",
                        "目的可供解释，不能作为独立计时或状态变化的证据",
                        goal in q and goal != e["purpose"],
                    )
                )
            if u["alternative"] and u["alternative"] != u["family"]:
                fields.append(
                    decision(
                        "alternative",
                        u["alternative"],
                        u["alternative"],
                        "待人工确认",
                        u["condition"] or "未给出独立成立条件",
                    )
                )
            if u["family"]:
                fields.append(
                    decision(
                        "family", u["family"], "", "待人工确认", "待核对专业进入条件"
                    )
                )
            fields.append(
                decision(
                    "relation",
                    u["relation"],
                    e["relation"],
                    "待人工确认",
                    "待核对独立目的及拆合",
                )
            )
    # Conflicting model observations do not win by order. Only grounded missing
    # roles enter the physical ledger. Billing has not started at this point.
    for key, rows in proposals.items():
        updates = defaultdict(list)
        for row in rows:
            for field in row["fields"]:
                if field["applied"] and field["field"] != "verb":
                    updates[field["field"]].append(field)
        for f, options in updates.items():
            if len({x["value"] for x in options}) > 1:
                for x in options:
                    x.update(
                        status="存在冲突",
                        applied=False,
                        reason="同一事件有多个不同候选",
                    )
            else:
                attr = ROLE_KEYS.get(
                    f,
                    {"carriedObject": "carriedObject", "reference": "object"}.get(
                        f, "purpose"
                    ),
                )
                if f == "reference":
                    amendments[key].update(
                        linkBasis=options[0]["reason"], confidence="待核实"
                    )
                amendments[key][attr] = options[0]["value"]
    if amendments:
        extracted = events(segments)
        for e in extracted:
            additions = amendments.get(e["actionId"], {})
            e.update(additions)
            e["provenance"].update({f: "AI 提议，原文核验" for f in additions})
        ledger = Ledger(segments, extracted)
    else:
        ledger = base
    for e in ledger.events:
        matches = proposals.get(e["eventId"], [])
        if matches:
            e["modelEvidence"] = matches
            for r in matches:
                r.update(
                    effects=e["physicalChanges"],
                    contextEvidence=e["contextEvidence"] or r["contextEvidence"],
                )
                for f in r["fields"]:
                    if f["field"] == "carriedObject" and f["applied"]:
                        supported = bool(
                            e.get("objectId")
                            and e.get("carriedObject") == f["value"]
                            and e["stateAfter"]
                        )
                        f.update(
                            status="已采纳" if supported else "证据不足",
                            applied=supported,
                            reason=e.get("controlBasis")
                            or "无唯一受控对象，不能推断携带",
                        )
                    if (
                        f["field"] == "reference"
                        and f["applied"]
                        and not e.get("objectId")
                    ):
                        f.update(
                            status="证据不足", applied=False, reason="对象身份仍有冲突"
                        )
                    if (
                        f["field"] == "relation"
                        and f["original"] == "合并前项"
                        and e["order"]
                        and e["objectId"]
                    ):
                        prev = ledger.events[e["order"] - 1]
                        u = units[r["index"]]
                        m = u.get("motion") or {}
                        if (
                            not any(
                                m.get(x)
                                for x in ("newTarget", "interrupted", "independentGoal")
                            )
                            and (
                                not m.get("antecedentId")
                                or m["antecedentId"]
                                in (prev["sourceSegmentId"], prev["objectId"])
                            )
                            and can_continue(prev,e)
                        ):
                            e["proposedContinuation"] = prev["eventId"]

    return ledger, records


def enrich_action(action, hits):
    """Put accepted roles into the semantic assembly before boundary and parameter decisions."""
    active = [
        e
        for e in hits
        if e.get("modelEvidence") and e["executionStatus"] == "完成" and e["standalone"]
    ]
    if not active:
        return
    if len(active) == 1 and action["actionFamily"] in ("P", "Z"):
        e = active[0]
        for r in e["modelEvidence"]:
            if not any(
                f["field"] == "effect" and f["status"] == "已采纳" for f in r["fields"]
            ):
                continue
            for f in r["fields"]:
                if (
                    f["field"] != "alternative"
                    or f["original"] not in ("P", "Z")
                    or f["original"] == action["actionFamily"]
                ):
                    continue
                if (
                    not e["objectName"]
                    or not e["objectId"]
                    or e["actionConcept"]
                    not in ("orient", "force", "assemble", "deform")
                ):
                    continue
                if (
                    f["original"] == "P"
                    and not e["targetLocation"]
                    and not e["direction"]
                ):
                    continue
                if f["original"] == "Z" and not e["force"]:
                    continue
                if not any(x["family"] == f["original"] for x in action["suggestions"]):
                    action["suggestions"].append(
                        dict(
                            family=f["original"],
                            reason="AI 提出第二种解释，成立条件须另核实",
                            condition="若主要目的是空间定位"
                            if f["original"] == "P"
                            else "若有独立施力或执行周期",
                            parameters={},
                        )
                    )
    for key in ("object", "target", "origin", "hand", "tool", "actor"):
        if key in action.get("manualFields", []):
            continue
        if action.get(key) and not any(
            f["field"] == key
            and f["applied"]
            and f["status"] == "已采纳"
            and f["value"]
            and f["value"] in action[key]
            for e in active
            for r in e["modelEvidence"]
            for f in r["fields"]
        ):
            continue
        if action["actionFamily"] in ("K", "PROC") and key != "target":
            continue
        role = ROLE_KEYS[key]
        facts = {
            e[role]
            for e in active
            if e[role]
            and e[role] in e["quote"]
            and any(
                f["field"] == key and f["status"] == "已采纳" and f["value"] == e[role]
                for rec in e["modelEvidence"]
                for f in rec["fields"]
            )
        }
        if len(facts) == 1:
            value = next(iter(facts))
            if value in (
                action["object"],
                action["target"],
                action["origin"],
            ) or not any(value in q for _, q in action["fragments"]):
                continue
            if (
                key == "target"
                and action["actionFamily"] == "K"
                and not any(e["actionConcept"] == "body" for e in active)
            ):
                continue
            action[key] = value
            action["linkBasis"] = "AI 补充" + key + "，按谓词及原文角色核验"
    if len(active) == 1 and action["actionFamily"] in ("P", "A", "Z"):
        e = active[0]
        if (
            any(
                f["field"] == "direction" and f["status"] == "已采纳" and f["applied"]
                for rec in e["modelEvidence"]
                for f in rec["fields"]
            )
            and e["direction"] not in action["method"]
            and not action.get("manualFields")
        ):
            action["method"] = "、".join(
                filter(None, [action["method"], e["direction"]])
            )
    if (
        len(active) == 1
        and not action["actionFamily"]
        and any(r.get("newEvent") for r in active[0]["modelEvidence"])
    ):
        e = active[0]
        if action["issue"] and re.search("矛盾|冲突|无效|超出|禁止", action["issue"]):
            return
        if not action["object"] and e["object"] and e["object"] in e["quote"]:
            action["object"] = e["object"]
        family = {
            "move": "P",
            "orient": "P",
            "deform": "Z",
            "assemble": "Z",
            "inspect": "VA",
        }.get(e["actionConcept"])
        if (
            not family
            or not action["object"]
            or (e["actionConcept"] == "move" and not action["target"])
        ):
            return
        action.update(
            verb=e["originalVerb"],
            actionFamily=family,
            ruleHints=["V01" if family == "VA" else family + "01"],
            evidence="inferred",
            issue="",
        )
        if family == "VA":
            action["parameters"]["类型"] = "独立视力控制"
        if family == "P" and not action["target"]:
            action["method"] = e["originalVerb"]
        action["assumptions"].append(
            "AI 提议的物理事件与原文角色匹配，请核实控制、操作方式和独立目的"
        )
