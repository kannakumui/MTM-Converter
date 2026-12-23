"""Audit physical facts independently before unit composition and ZEN."""

from collections import defaultdict
from copy import deepcopy
from .roles import SemanticAction
from . import lexicon
from .models import Worksheet
from .grounding import predicate_spans

FIELDS = (
    "actionFamily",
    "verb",
    "hand",
    "object",
    "target",
    "origin",
    "tool",
    "quantity",
    "frequency",
    "repeatRole",
)


def bundles(segments, rows):
    order = {s["id"]: i for i, s in enumerate(segments)}
    ends = list(range(len(order)))
    for r in rows:
        ix = [order[s] for s in r["input"]["segmentIds"]]
        if ix:
            ends[min(ix)] = max(ends[min(ix)], max(ix))
    start = end = 0
    for i, k in enumerate(ends):
        end = max(end, k)
        if end == i:
            yield [s["id"] for s in segments[start : i + 1]]
            start = i + 1


def route(local, segments):
    """Only skip semantic inference after checking the complete physical chain."""
    from .fast_path import classify_segment
    from .sequence import identity

    events, rows = defaultdict(list), defaultdict(list)
    for event in local["semanticActions"]:
        events[event["sourceSegmentId"]].append(event)
    for row in local["rows"]:
        rows[row["input"]["segmentIds"][0]].append(row)

    # Resolve cross-segment dependencies *before* recording any local shortcut.
    reasons, seen = {}, {}
    for seg in segments:
        sid = seg["id"]
        for event in events[sid]:
            for oid in (event.get("objectId"), event.get("toolObjectId")):
                if not oid:
                    continue
                key = identity(seg), oid
                prior = seen.get(key)
                if prior and prior != sid:
                    reasons[prior] = "跨段操作的前序控制"
                    reasons[sid] = "同一物料或工具跨段操作"
                seen[key] = sid
    for ids in bundles(segments, local["rows"]):
        if len(ids) > 1:
            for sid in ids:
                reasons.setdefault(sid, "跨段连续计码单元")
    details = {}
    for seg in segments:
        sid = seg["id"]
        detail = {"level": 1, "reason": "非执行或附带证据，保留原文核对"}
        if sid not in reasons:
            why = classify_segment(
                seg, events[sid], rows[sid], local.get("objectStates", {}), decision=detail
            )
            if why:
                reasons[sid] = why
        if sid in reasons:
            detail.update(level=3, reason=reasons[sid])
        details[sid] = detail
    local["routeDetails"] = details
    return reasons


def summary(rows):
    return [
        dict(
            **{k: r["input"][k] for k in FIELDS},
            ids=r["input"]["segmentIds"],
            sentence=r["standardDescription"],
            code=r["code"],
            status=r["reviewLevel"],
            issues=[i["message"] for i in r["audit"]["issues"]],
        )
        for r in rows
    ]


def projections(d, segments, *, prefix="model"):
    # The provider may paraphrase purpose, never rewrite the raw quotation.
    indices = {s["id"]: s["text"] for s in segments}
    result = []
    for batch in d["batches"]:
        for i, u in enumerate(batch.get("output", [])):
            sid = u["segmentId"]
            q = u["quote"]
            src = indices.get(sid, "")
            start = u.get("offset", 0)
            if not isinstance(start, int) or not src.startswith(q, start):
                start = src.find(q)
            if not q or start < 0:
                continue
            m = u.get("motion") or {}
            concept = {
                "取得控制": "acquire",
                "保持控制": "hold",
                "改变位置": "move",
                "改变姿态": "orient",
                "改变形态": "deform",
                "连接或固定": "assemble",
                "操纵控制件": "control",
                "使用工具": "tool",
                "独立视觉判断": "inspect",
                "身体动作": "body",
                "设备过程": "process",
                "释放": "release",
                "交接": "transfer",
            }.get(m.get("effect"), "unknown")
            if u["family"] == "P" and u["target"] and concept in ("release", "move"):
                concept = "place"
            props = dict(
                actor=u["actor"],
                hand=u["hand"],
                actionConcept=concept,
                originalVerb=u["verb"] if u["verb"] in q else "",
                object=u["object"],
                sourceLocation=u["origin"],
                targetLocation=u["target"],
                tool=u["tool"],
                quantity=m.get("quantity", "") if m.get("quantity", "") in q else "",
                direction=m.get("direction", "") if m.get("direction", "") in q else "",
                force="",
                precision="",
                purpose=u["goal"],
                executionStatus=u["completion"],
                condition=u["condition"],
                repetition=u["known"] if u["known"] in q else "",
                parallelGroup=sid if u["relation"] == "同时" else "",
            )
            prov = {
                k: ("缺少证据" if not v else "原文明确描述" if v in q else "AI 推断")
                for k, v in props.items()
            }
            ev = SemanticAction(
                **props,
                actionId=f"{sid}:{prefix}:{i}",
                sourceSegmentId=sid,
                sourceText=src,
                evidenceSpan=(start, start + len(q)),
                quote=q,
                precedingActionIds=[result[-1]["actionId"]]
                if result and u["relation"] == "合并前项"
                else [],
                confidence="待核实" if u["reviewFlags"] else "推断",
                unresolvedFields=u["reviewFlags"]
                + ([u["missing"]] if u["missing"] else []),
                provenance=prov,
                hypotheses=[concept],
                lexemes=[h["id"] for h in lexicon.match(q) if h["primary"]],
                rolePattern=u["relation"],
                linkBasis=m.get("linkBasis", ""),
            )
            result.append(ev.model_dump())
    return result


def verified_units(batches):
    """Keep raw provider responses in the logs. De-duplicate only identical observations."""
    from .review import fingerprint

    seen = set()
    for batch in batches:
        if not batch["success"]:
            continue
        for u in batch["output"]:
            if u["segmentId"] not in batch["ids"]:
                continue
            stamp = fingerprint(u)
            if stamp not in seen:
                seen.add(stamp)
                yield u


def persist(segments, inputs):
    """Recheck imported suggestions against the current evidence before every re-encode."""
    from .field_fusion import integrate
    from .review import fingerprint

    seen = {}
    attached = {sid for a in inputs for sid in a.segmentIds}
    source = {s["id"]: s["text"] for s in segments}
    for a in inputs:
        for unit in a.evidenceUnits:
            if (
                (unit.segmentId in a.segmentIds or unit.segmentId not in attached)
                and unit.quote
                and unit.quote in source.get(unit.segmentId, "")
            ):
                u = unit.model_dump()
                seen.setdefault(fingerprint(u), u)
    if not seen:
        return None
    anchors = (
        a.model_dump(
            include={
                "segmentIds",
                "object",
                "verb",
                "actionFamily",
                "analysisSource",
                "evidence",
            }
        )
        for a in inputs
        if not ({"verb", "object"} & set(a.manualFields))
    )
    return integrate(segments, list(seen.values()), anchors)[0]


def _mapped(rows):
    result = defaultdict(list)
    for r in rows:
        for key in r["semanticActionIds"]:
            result[key].append(r)
    return result


def _resolve_status(ledger, rows):
    """Record the disposition of each professional suggestion against its own event."""
    from .fact_audit import COMPATIBLE

    mapped = _mapped(rows)
    by_id = {e["eventId"]: e for e in ledger.events}
    for e in ledger.events:
        key = e["eventId"]
        linked = mapped.get(key, [])
        families = {r["actionFamily"] for r in linked if r["reviewLevel"] != "已阻断"}
        active = e["executionStatus"] == "完成" and e["standalone"]
        joined = any(
            any(
                k != key and k in mapped and ":accepted:" not in k
                for k in r["semanticActionIds"]
            )
            for r in linked
        )
        for rec in e.get("modelEvidence", []):
            for f in rec["fields"]:
                proposed = f["original"]
                if f["field"] == "family":
                    ok = (
                        active
                        and proposed in families
                        and proposed in COMPATIBLE.get(e["actionConcept"], families)
                    )
                    f.update(
                        status="已采纳"
                        if ok
                        else "存在冲突"
                        if families
                        else "已拒绝"
                        if not active
                        else "待人工确认",
                        value=" / ".join(sorted(families)),
                        reason="已由专业规则独立复核"
                        if ok
                        else "保留已核实事实，类别按对应计码单元独立审核",
                        source="AI 与专业规则" if ok else "专业审核",
                    )
                if f["field"] == "alternative":
                    options = [
                        x
                        for row in linked
                        for x in row["alternatives"]
                        if x["family"] == proposed
                    ]
                    if options:
                        f.update(
                            status="待人工确认",
                            value=" / ".join(o["code"] for o in options),
                            reason="、".join(o["condition"] for o in options),
                            source="AI 与条件候选审核",
                        )
                    elif proposed not in COMPATIBLE.get(e["actionConcept"], set()):
                        f.update(
                            status="已拒绝",
                            value="",
                            reason="备选不符合该物理行为的进入条件",
                        )
                    else:
                        f.update(
                            status="证据不足",
                            value="",
                            reason="未验证为独立条件候选，不额外计时",
                        )
                if f["field"] != "relation":
                    continue
                pred = ledger.events[e["order"] - 1] if e["order"] else None
                merged = joined and any(
                    any(
                        other["order"] < e["order"]
                        and other["eventId"] in r["semanticActionIds"]
                        and (
                            other["objectId"] == e["objectId"]
                            or e["actionConcept"] == "body"
                        )
                        for other in (
                            by_id[k] for k in r["semanticActionIds"] if k in by_id
                        )
                    )
                    for r in linked
                )
                supported = {
                    "独立": active
                    and not merged
                    and not e["parallelGroup"]
                    and bool(linked),
                    "同时": bool(e["parallelGroup"]),
                    "合并前项": merged,
                    "附带": not e["standalone"]
                    and e["executionStatus"] in ("完成", "伴随"),
                    "中断": e["relation"] == "独立动作"
                    and bool(pred and pred["objectId"]),
                    "拆分": bool(
                        active
                        and pred
                        and linked
                        and not merged
                        and mapped.get(pred["eventId"])
                        and not {x["stepId"] for x in mapped[pred["eventId"]]}
                        & {r["stepId"] for r in linked}
                    ),
                }
                ok = supported.get(proposed, False)
                if ok and proposed == "合并前项" and e.get("proposedContinuation"):
                    ref = e["proposedContinuation"]
                    if ref not in e["precedingActionIds"]:
                        e["precedingActionIds"].append(ref)
                        f["applied"] = True
                    if e.get("continuationUsed"):
                        f["applied"] = True
                f.update(
                    status="已采纳" if ok else "存在冲突" if linked else "待人工确认",
                    value="合并前项" if merged else e["relation"],
                    reason="对象、目的和实际拆合关系吻合"
                    if ok
                    else "未证实建议边界，按独立目标、并行及控制关系复核",
                    source="AI 与拆合规则" if ok else "拆合审核",
                )
        if linked:
            e["codingAudit"] = [
                dict(
                    stepId=r["stepId"],
                    category=r["audit"]["checks"]["类别"],
                    parameters=r["audit"]["parameterStatus"],
                    coding=r["reviewLevel"],
                    boundary=r["codingUnit"]["decision"],
                )
                for r in linked
            ]
    for row in rows:
        unit = row["codingUnit"]
        linked = sorted(
            (by_id[k] for k in row["semanticActionIds"] if k in by_id),
            key=lambda e: e["order"],
        )
        if linked:
            row["semanticActionIds"] = [e["eventId"] for e in linked] + [
                k for k in row["semanticActionIds"] if k not in by_id
            ]
            unit["sourceActionIds"] = row["semanticActionIds"]
        unit["physicalEvents"] = [
            {
                k: e.get(k)
                for k in (
                    "eventId",
                    "order",
                    "actionEvidence",
                    "contextEvidence",
                    "objectId",
                    "objectName",
                    "toolObjectId",
                    "tool",
                    "hand",
                    "stateBefore",
                    "stateAfter",
                    "physicalChanges",
                    "relation",
                    "sourceSegmentId",
                    "targetLocation",
                    "direction",
                    "precedingActionIds",
                    "controlBasis",
                )
            }
            for e in linked
        ]
        unit["relations"] = [
            dict(eventId=e["eventId"], **f)
            for e in linked
            for rec in e.get("modelEvidence", [])
            for f in rec["fields"]
            if f["field"] == "relation"
        ]
        checks = row["audit"]["checks"]
        checks["语义角色"] = (
            "需核对"
            if any(e["unresolvedFields"] for e in linked)
            else "已定位"
            if linked
            else "缺少证据"
        )
        checks["物理状态"] = (
            "、".join(
                dict.fromkeys(v for e in linked for v in e.get("physicalChanges", []))
            )
            or "待核对"
        )
        checks["动作关系"] = (
            "、".join(dict.fromkeys(e["relation"] for e in linked)) or "待核对"
        )
        if any(x["status"] != "已采纳" for x in unit["relations"]):
            checks["动作关系"] += "（模型建议有分歧）"
    return mapped


def _report(result, local, remote, ledger, d, records, criteria):
    from .fact_audit import check_batch
    from .progress import stage
    from .field_fusion import ROLE_KEYS
    from collections import Counter

    rows = result["rows"]
    with stage("audit", "判定事实、专业建议及编码影响"):
        checked = set(d["checkedIds"])
        d["omissions"] = []
        units = list(verified_units(d["batches"]))
        issues = check_batch(
            [s for s in result["segments"] if s["id"] in checked], units, index=ledger
        )
        for sid, items in issues.items():
            for event in items:
                if event["field"] != "event":
                    continue
                d["omissions"].append(
                    dict(
                        **event,
                        segmentId=sid,
                        impact="模型未覆盖该事件，保留原文及独立拆合审核",
                        needed="核对状态、独立目的和控制手",
                    )
                )
        d["coverage"] = []
        for e in ledger.events:
            d["coverage"].append(
                dict(
                    segmentId=e["sourceSegmentId"],
                    eventId=e["eventId"],
                    evidence=e.get("actionEvidence", e["sourceEvidence"]),
                    concept=e["actionConcept"],
                    status=e["executionStatus"],
                    condition=e["condition"],
                    repetition=e["repetition"],
                    parallel=e["parallelGroup"],
                    model=bool(e.get("modelEvidence")),
                    codingUnits=e.get("codingUnitIds", []),
                    relation=e["relation"],
                )
            )
            if e["sourceSegmentId"] in checked and e.get("actionEvidence"):
                claims = e.get("modelEvidence", [])
                for name, necessary, explanation in (
                    ("relation", e["parallelGroup"], "双手或并行关系未核实"),
                    ("completion", e["condition"], "条件与执行范围未核实"),
                    ("repetition", e["repetition"], "重复次数或频率需复核"),
                    (
                        "effect",
                        e.get("physicalChanges") and claims and e["standalone"],
                        "物理变化未由模型有效描述",
                    ),
                ):
                    if not necessary:
                        continue
                    fields = [
                        f
                        for rec in claims
                        for f in rec["fields"]
                        if f["field"] == name and f["status"] == "已采纳"
                    ]
                    if name == "relation":
                        fields = [f for f in fields if f["original"] == "同时"]
                    if not fields:
                        d["omissions"].append(
                            dict(
                                field=name,
                                segmentId=e["sourceSegmentId"],
                                eventId=e["eventId"],
                                quote=e["actionEvidence"]["quote"],
                                verb=e["originalVerb"],
                                issue=explanation,
                                impact="影响控制、边界或计时条件",
                                needed="复核原文证据，保留未证实关系，不增加计时",
                            )
                        )
            if (
                not e.get("codingUnitIds")
                and e["standalone"]
                and e["executionStatus"] == "完成"
            ):
                d["omissions"].append(
                    dict(
                        segmentId=e["sourceSegmentId"],
                        quote=e["quote"],
                        verb=e["originalVerb"],
                        issue="未关联计码单元",
                        impact="可能漏计",
                        needed="核对动作边界与计码条件",
                    )
                )
        before = _mapped(local["rows"])
        proposed = _mapped(remote["rows"])
        d["fieldAudit"] = records
        d["supportingFacts"] = []
        counts = dict.fromkeys(
            (
                "newEvents",
                "acceptedFields",
                "corrections",
                "references",
                "relations",
                "categories",
                "boundaries",
                "codeChanges",
                "rejected",
            ),
            0,
        )
        accepted = set()
        applied = set()
        cases = set()
        groups = []
        old_events = {e["actionId"]: e for e in local["semanticActions"]}
        evidence = {e["eventId"]: e for e in ledger.events}
        for rec in records:
            key = rec["eventId"]
            e = evidence.get(key)
            for f in rec["fields"]:
                if f.get("recovered"):
                    continue
                if f["status"] in ("存在冲突", "已拒绝", "已纠正", "证据不足"):
                    counts["rejected"] += 1
                if f["status"] != "已采纳" or not e:
                    continue
                k = f["field"]
                tag = key, k, f["value"]
                if tag in accepted:
                    continue
                accepted.add(tag)
                if k == "family":
                    counts["categories"] += 1
                elif k == "relation":
                    if f["original"] in ("合并前项", "拆分"):
                        counts["boundaries"] += 1
                    if f["applied"]:
                        counts["relations"] += 1
                else:
                    counts["acceptedFields"] += 1
                    if f["applied"]:
                        applied.add(tag)
                        old = old_events.get(key, {})
                        if (
                            k in ROLE_KEYS
                            and old.get(ROLE_KEYS[k])
                            and old[ROLE_KEYS[k]] != f["value"]
                        ):
                            counts["corrections"] += 1
                        if k == "reference":
                            counts["references"] += 1
                if rec.get("newEvent") and k == "verb" and f["applied"]:
                    cases.add(key)
        counts["newEvents"] = len(cases)
        counts["rejected"] += sum(
            1
            for b in d["batches"]
            for item in b.get("review", {}).get("patchAudit", [])
            if item.get("isolatedObject")
        )
        tags = {(key, k) for key, k, v in accepted}
        for e in ledger.events:
            if e.get("modelEvidence"):
                d["supportingFacts"].append(
                    dict(
                        eventId=e["eventId"],
                        segmentId=e["sourceSegmentId"],
                        verb=e["originalVerb"],
                        objectId=e["objectId"],
                        **{
                            k: e[attr]
                            for k, attr in ROLE_KEYS.items()
                            if (e["eventId"], k) in tags
                        },
                    )
                )

        def related(mapping, keys):
            return list(
                {id(r): r for key in keys for r in mapping.get(key, [])}.values()
            )

        def signature(r):
            return (
                tuple(r["input"]["segmentIds"]),
                r["input"]["repeatRole"],
                r["code"],
                tuple(r["candidates"]),
            )

        unmatched = Counter(signature(r) for r in local["rows"])
        for r in rows:
            ids = r["input"]["segmentIds"]
            keys = [k for k in r["semanticActionIds"] if k in evidence]
            a, b = related(before, keys), related(proposed, keys)
            recs = [rec for k in keys for rec in evidence[k].get("modelEvidence", [])]
            fields = [f for z in recs for f in z["fields"] if not f.get("recovered")]
            facts = list(
                dict.fromkeys(f["field"] for f in fields if f["status"] == "已采纳")
            )
            changed = [
                f
                for f in facts
                if any(
                    x["field"] == f and x["applied"] and x["status"] == "已采纳"
                    for x in fields
                )
            ]
            conflict = any(
                f["status"] in ("存在冲突", "已拒绝", "已纠正") for f in fields
            )
            model = bool(r["input"]["aiUnits"])
            reason = (
                "采用原文支持并通过审核的独立模型方案"
                if model
                else "先合并已核实角色与物理变化，类别及计时独立审核"
                if facts
                else "本地证据已足够，未请求模型"
                if not set(ids) & set(criteria)
                else "未获得有效模型响应，本地候选待核实"
                if not set(ids) & checked
                else "无匹配该事件的模型谓词，保留原文事件"
            )
            if conflict:
                reason += "。不符字段已隔离，详见事实审核"
            groups.append(
                dict(
                    ids=ids,
                    local=summary(a),
                    ai=summary(b),
                    fields=facts,
                    changed=changed,
                    supportingFacts=[
                        x for x in d["supportingFacts"] if x["eventId"] in keys
                    ],
                    rejected=[f for f in fields if f["status"] != "已采纳"],
                    localBasis=[r["codingUnit"]["basis"]],
                    aiBasis=[z["quote"] for z in recs],
                    winner="AI" if model else "融合" if facts else "本地",
                    reason=reason,
                    review=conflict,
                )
            )
            if unmatched[signature(r)]:
                unmatched[signature(r)] -= 1
            elif facts or model:
                counts["codeChanges"] += 1
        d.update(
            contributions=counts,
            appliedFields=len(applied),
            fusion=groups,
            appliedFacts=[
                dict(eventId=e, field=k, value=v) for e, k, v in sorted(applied)
            ],
            matchedGroups=sum(g["winner"] == "融合" for g in groups),
            acceptedGroups=sum(g["winner"] == "AI" for g in groups),
            validated=bool(accepted),
        )
        if d["success"] and (
            not accepted or d["omissions"] or any(g["review"] for g in groups)
        ):
            d["status"] = "AI 分析部分成功"


def fuse(segments, local, remote, d, criteria, rules, defaults, profiles):
    from .pipeline import recode, parse_sources
    from .professional import apply_rules
    from .field_fusion import integrate
    from .progress import current, stage
    from .fact_audit import bind

    run = current()
    d["semanticActions"] = projections(d, segments)
    d["routing"] = criteria
    d["fallback"] = not d["success"]
    d["partialFallback"] = d["success"] and bool(d.get("failedIds"))
    units = list(verified_units(d["batches"]))
    with stage("fusion", "按动作字段融合证据"):
        ledger, records = integrate(
            segments, units, (r["input"] for r in local["rows"])
        )
    if d["mode"] == "embedded":
        restored = {
            (r["id"],r["verb"],r["offset"]): set(r["fields"])
            for b in d["batches"] for r in b.get("recoveredFields", ())
        }
        for rec in records:
            u=units[rec["index"]]
            raw_fields=restored.get((u["segmentId"],u["verb"],u.get("offset",0)), ())
            for f in rec["fields"]:
                if f["field"] in raw_fields:
                    f["source"]="原文直接定位"
                    f["recovered"]=True
    if run:
        run.context = "final"
        run.actions = run.actionsTotal = len(ledger.events)
    with stage("units", "根据控制状态与独立目的组装工序"):
        raw, excluded = parse_sources(segments, rules, ledger)
        plan = apply_rules(raw, rules)
        bysid = defaultdict(list)
        for u in units:
            bysid[u["segmentId"]].append(u)
        linked = {id(a): ledger.linked(a) for a in plan}
        uncovered = set(bysid) - {sid for a in plan for sid in a["segmentIds"]}
        for a in plan:
            a["inputMode"] = d["inputMode"]
            a["evidenceUnits"] = [u for sid in a["segmentIds"] for u in bysid[sid]]
            if a is plan[0]:
                a["evidenceUnits"].extend(
                    u for u in units if u["segmentId"] in uncovered
                )
            hits = linked[id(a)]
            if any(e.get("modelEvidence") for e in hits):
                a["analysisSource"] = "AI 事实与原文联合审核"
        # A novel interpretation must be independently grounded and must not
        # compete for an already occupied physical event. Never award a second time.
        for r in remote["rows"]:
            a = r["input"]
            if (
                not a["aiUnits"]
                or r["reviewLevel"] == "已阻断"
                or a["repeatRole"]
                or a["parallelGroup"]
            ):
                continue
            if any(
                u["completion"] != "完成" or not predicate_spans(u) or u["reviewFlags"]
                for u in a["aiUnits"]
            ):
                continue
            matches = [
                e for u in a["aiUnits"] for e in bind(u, ledger.by_id[u["segmentId"]])
            ]
            if any(
                e["executionStatus"] != "完成" or not e["standalone"] for e in matches
            ):
                continue
            keys = {e["eventId"] for e in matches}
            overlap = [
                x
                for x in plan
                if any(e["eventId"] in keys for e in linked[id(x)])
                or not keys
                and set(x["segmentIds"]) & set(a["segmentIds"])
            ]
            # A missing local parse may be recovered. No ungrounded noun,
            # new target, repeated movement or hidden parallelism is allowed.
            if len(overlap) != 1 or overlap[0]["actionFamily"] or not a["actionFamily"]:
                continue
            if len(a["segmentIds"]) != 1 or any(e["parallelGroup"] for e in matches):
                continue
            old = overlap[0]
            if set(old["segmentIds"]) != set(a["segmentIds"]) or old.get("repeatRole"):
                continue
            if not keys and not all(
                u["object"] and u["object"] in u["quote"] for u in a["aiUnits"]
            ):
                continue
            if any(
                old.get(k) and old[k] != a[k]
                for k in (
                    "object",
                    "target",
                    "hand",
                    "origin",
                    "tool",
                    "quantity",
                    "frequency",
                )
            ):
                continue
            candidate = deepcopy(a)
            if d["mode"] == "embedded":
                # A literal patient and verb span may be confirmed while the
                # professional interpretation remains only a proposed one.
                candidate["evidence"] = "inferred"
                candidate["analysisSource"] = "AI 事实与原文联合审核"
            candidate["evidenceUnits"] = old["evidenceUnits"]
            candidate["assumptions"].append(
                "采用模型提供的原文谓词和角色，独立操作方式待确认"
            )
            plan[plan.index(old)] = candidate
            linked[id(candidate)] = matches
    result = recode(
        Worksheet(segments=segments, inputs=plan),
        rules,
        defaults,
        profiles=profiles,
        ledger=ledger,
        plan=(plan, excluded),
    )
    _report(result, local, remote, ledger, d, records, criteria)
    result.update(
        localComparison=local["rows"],
        aiComparison=remote["rows"],
        diagnostics=d,
        mode=d["mode"],
        usage=remote.get("usage"),
    )
    result["warnings"] = list(remote.get("warnings", []))
    if d["fallback"] or d["partialFallback"]:
        result["warnings"].insert(0, "未获得有效模型结果的段落保留本地待审方案。")
    return result
