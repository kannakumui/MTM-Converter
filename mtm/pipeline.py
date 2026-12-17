"""Independent A → B → C → D → E orchestration."""

import re
from collections import Counter, defaultdict
from copy import deepcopy

from .audit import build_traces
from .engine import encode
from .inputs import read_segments
from .language import standardize
from .llm import anchor, infer
from .models import Action, Worksheet
from .professional import apply_rules, evidence_text
from .reconcile import reconcile
from .review import (
    CONFIRMED,
    HUMAN,
    PASS,
    EvidenceIndex,
    after,
    before,
    expected_fields,
    fingerprint,
)
from .scope import scope, state
from .semantic import parse_local
from .semantic_facts import review


def reparse(a, rules):
    phrase = a["standardDescription"] or a["sourceText"]
    parsed = parse_local([{"id": "edit", "text": phrase, "hand": a["hand"]}], rules)
    if len(parsed) != 1:
        raise ValueError("请为每行填写一个独立动作，多个动作请用“拆分”处理")
    fresh = parsed[0]
    previous = a["actionFamily"]
    for k in ["actionFamily", "verb", "object", "target", "tool", "origin", "method", "ruleHints"]:
        a[k] = fresh[k]
    for k in ["actor", "hand"]:
        if fresh[k]:
            a[k] = fresh[k]
    if previous and previous != a["actionFamily"]:
        a["parameters"] = {}
        a["quote"] = ""
    a["parameters"].update(fresh["parameters"])
    for k in ("quantity", "frequency"):
        if fresh[k] is not None:
            a[k] = fresh[k]
    if fresh["evidence"] != "explicit":
        a["evidence"] = fresh["evidence"]
    if fresh["issue"]:
        review(a, fresh["issue"])
    a["reparse"] = False


def parse_sources(segments, rules):
    visible, excluded = scope(segments)
    facts = parse_local(visible, rules)
    linked = {sid for a in facts for sid in a["segmentIds"]}
    index = {s["id"]: n for n, s in enumerate(segments)}
    for segment in visible:
        sid = segment["id"]
        if sid not in linked:
            facts.append(
                Action(
                    segmentIds=[sid],
                    sourceText=segment["text"],
                    hand=segment.get("hand", ""),
                    fragments=[(sid, segment["text"].strip())],
                    evidence="uncertain",
                    issue="未能核实独立操作目的，请对照片段",
                ).facts()
            )
    facts.sort(key=lambda a: index[a["segmentIds"][0]])
    for a in facts:
        a["stepId"] = segments[index[a["segmentIds"][0]]].get("stepId", "")
    return facts, excluded


def semantics(a, trace, d, ref, issues):
    src = evidence_text(ref or a)
    direction = re.search(
        r"(?:朝|往|向|沿)(?:画面|设备)?(?:左|右|前|后|上|下|内|外)(?:侧|方)?|顺时针|逆时针", src
    )
    role = a["repeatRole"]
    fields = (
        "actor",
        "hand",
        "object",
        "verb",
        "origin",
        "target",
        "tool",
        "method",
        "parallelGroup",
        "repeatRole",
    )
    known = {**(ref["parameters"] if ref else {})}
    inferred = []
    if role:
        inferred.append(
            dict(field="quantity", value=a["quantity"], basis="B01 首次 1 次，其余为原文总次数减 1")
        )
    if role == "following" and "距离cm" in known and "直径" in src:
        inferred.append(
            dict(field="距离cm", value=known.pop("距离cm"), basis="P2 Z2 手轮完整一圈的路径为直径乘以 π")
        )
    for k in ("quantity", "frequency"):
        if ref and ref[k] is not None:
            known[k] = ref[k]
    for k, v in d["parameters"].items():
        if (
            k not in a["parameters"]
            and k in ("重量档", "距离档")
            and ("重量kg" if k == "重量档" else "距离cm") in a["parameters"]
        ):
            inferred.append(dict(field=k, value=v, basis="工序卡分档"))
    for v in d["assumptions"]:
        inferred.append(dict(field=v.split("=")[0], basis=v))
    supplied = {
        k: v
        for k, v in {**a["parameters"], "quantity": a["quantity"], "frequency": a["frequency"]}.items()
        if v is not None and (not ref or (k not in ref["parameters"] and ref.get(k) is None))
    }
    return dict(
        **{k: a[k] for k in fields},
        direction=direction[0] if direction else "",
        completion=state(src) if a["evidence"] == "explicit" else "不确定",
        negated=state(src) == "否定",
        relation="同时"
        if a["parallelGroup"]
        else "重复"
        if role or (a["quantity"] or 0) > 1 and a["actionFamily"] != "K"
        else "顺序",
        count=a["quantity"],
        distanceCm=a["parameters"].get("距离cm"),
        walkingMeters=a["quantity"] if a["actionFamily"] == "K" and a["verb"] == "行走" else None,
        known=known,
        manual=supplied,
        missing=expected_fields(a),
        inferred=inferred,
        uncertainty=[i["message"] for i in issues],
        eventIds=[e["id"] for e in trace["events"]],
    )


def recode(sheet: Worksheet, rules, defaults, *, plan=None):
    rules = {k: v for k, v in rules.items() if k != "ST10参考"}
    defaults = {**rules["参数"]["默认值"], **defaults}
    segments = [s.model_dump() for s in sheet.segments]
    if plan is None:
        raw, excluded = parse_sources(segments, rules)
        refs_plan = apply_rules(raw, rules)
    else:
        refs_plan, excluded = plan
    by_id = {s["id"]: s for s in segments}
    order = {sid: i for i, sid in enumerate(by_id)}
    if len(by_id) != len(segments):
        raise ValueError("片段编号不可重复")
    # Old exports may contain a row for a wholly negated source. Keep its
    # audit evidence, never carry the obsolete row forward.
    excluded_only = {x["segmentId"] for x in excluded} - {
        sid for ref in refs_plan for sid in ref["segmentIds"]
    }
    actions = []
    seq = Counter()
    previous = defaultdict(set)
    version = rules["版本"]
    legal = {r["id"] for r in rules["拆分与例外"]}
    for item in sheet.inputs:
        a = item.facts()
        ids = a["segmentIds"]
        if not set(ids) <= by_id.keys() or len(ids) != len(set(ids)) or ids != sorted(ids, key=order.get):
            raise ValueError("片段编号无效、重复或顺序不符")
        if ids and set(ids) <= excluded_only:
            continue
        refs = [by_id[sid] for sid in ids]
        if refs:
            if len({(s["station"], s["groupId"]) for s in refs}) > 1:
                raise ValueError("不可跨工站或大步骤合并片段")
            for field in ("station", "groupId"):
                a[field] = a[field] or refs[0][field]
            a["timestamp"] = " / ".join(dict.fromkeys(r["timestamp"] for r in refs if r["timestamp"]))
            a["sourceText"] = "\n".join(r["text"] for r in refs)
        elif a["quote"] or a["fragments"]:
            raise ValueError("证据缺少原片段编号")
        a["groupId"] = a["groupId"] or "1"
        key = (a["station"], a["groupId"])
        seq[key] += 1
        if not a["stepId"]:
            a["stepId"] = f"{key[1]}.{seq[key]}"
        base = a["stepId"]
        n = 1
        while a["stepId"] in previous[key]:
            n += 1
            a["stepId"] = f"{base}.{n}"
        previous[key].add(a["stepId"])
        if a["reparse"]:
            reparse(a, rules)
        a["ruleHints"] = list(dict.fromkeys(i for i in a["ruleHints"] if i in legal))
        for obs in a["observations"]:
            sid = obs["segmentId"]
            if (
                sid not in ids
                or not (0 <= obs["start"] < obs["end"] <= len(by_id[sid]["text"]))
                or by_id[sid]["text"][obs["start"] : obs["end"]] != obs["quote"]
            ):
                raise ValueError("模型证据位置与原始片段不符")
        actions.append(a)
    traces = build_traces(actions, by_id, rules)
    rows = []
    index = EvidenceIndex(refs_plan, actions, traces, excluded)
    context = fingerprint(
        [
            rules,
            defaults,
            segments,
            [
                [
                    a[k]
                    for k in (
                        "segmentIds",
                        "fragments",
                        "stepId",
                        "station",
                        "groupId",
                        "parallelGroup",
                        "repeatRole",
                        "actionFamily",
                        "object",
                    )
                ]
                for a in actions
            ],
        ]
    )
    priority = {r["id"]: r.get("优先级", 2) for r in rules["拆分与例外"]}
    for pos, (a, trace) in enumerate(zip(actions, traces)):
        hands = list(dict.fromkeys(by_id[sid]["hand"] for sid in a["segmentIds"] if by_id[sid]["hand"]))
        trace["handSequence"] = hands
        if len(hands) > 1:
            trace["relation"] += " · 同一对象手别变化，请核实是否另有交接"
        desc = a["standardDescription"] or standardize(a)
        manual_ref = None
        if not a["segmentIds"]:
            candidates, suppressed = parse_sources(
                [dict(id="manual", text=a["sourceText"], hand="")], rules
            )
            candidates = apply_rules(candidates, rules)
            if len(candidates) == 1 and not suppressed:
                manual_ref = candidates[0]
        issues, ref = before(a, desc, trace, index, rules, defaults, manual_ref)
        if not issues and a["issue"] in ("需要实际行走米数", "核实台阶步数"):
            a["issue"] = ""
        if ref:
            # Only grounded professional rules are eligible for display.
            a["ruleHints"] = list(dict.fromkeys(i for i in ref["ruleHints"] if i in legal))
        a["ruleHints"].sort(key=lambda i: priority[i])
        pre = not issues
        if pre:
            decision = encode({**a, "issue": ""}, defaults, rules)
            issues = after(a, desc, decision, rules, defaults)
        else:
            decision = dict(
                code="",
                quantity=a["quantity"],
                frequency=a["frequency"],
                parameters=a["parameters"],
                ruleIds=a["ruleHints"],
                assumptions=[],
                candidates=[],
            )
        if issues:
            decision.update(status="需核实", code="", reviewReason="；".join(i["message"] for i in issues))
        if len(hands) > 1 and decision["code"]:
            decision.update(status="待确认-假设", reviewReason="核实同一对象的连续控制及手别改变")
            decision["assumptions"].append("手别" + " → ".join(hands) + "，按同一对象持续控制处理")
        previous_confirmation = a.pop("confirmation")
        stamp = fingerprint([context, pos, a, desc, decision])
        can_confirm = bool(decision["code"] and not issues)
        confirmed = can_confirm and previous_confirmation == stamp
        a["confirmation"] = stamp if confirmed else ""
        eligible = can_confirm and (confirmed or decision["status"] == "确认")
        if confirmed:
            decision.update(status="确认", reviewReason="已核对当前动作、参数和选码依据")
        review_status = (
            issues[0]["status"]
            if issues
            else CONFIRMED
            if confirmed
            else PASS
            if eligible or a["actionFamily"] == "PROC"
            else HUMAN
        )
        audit = dict(
            before="通过" if pre else "阻断",
            after="未执行" if not pre else "阻断" if issues else "通过",
            issues=issues,
            confirmable=can_confirm and not confirmed,
            fingerprint=stamp,
            invalidated=bool(previous_confirmation and not confirmed),
        )
        meta = {
            k: a[k]
            for k in (
                "station",
                "groupId",
                "stepId",
                "sourceText",
                "timestamp",
                "hand",
                "actionFamily",
                "parallelGroup",
            )
        }
        rows.append(
            dict(
                **meta,
                standardDescription=desc,
                **decision,
                input=a,
                trace=trace,
                ruleVersion=version,
                reviewStatus=review_status,
                audit=audit,
                eligible=eligible,
                finalCode=decision["code"] if eligible else "",
                semantics=semantics(a, trace, decision, ref, issues),
            )
        )
    return dict(rows=rows, segments=segments, version=version, warnings=[], excluded=excluded)


def analyze_segments(segments, rules, defaults, batches=None):
    rules = {k: v for k, v in rules.items() if k != "ST10参考"}
    notices = []
    events = []
    if batches is not None:
        for batch, units in batches:
            grounded, warnings = anchor(units, batch)
            events.extend(grounded)
            notices.extend(warnings)
    raw, excluded = parse_sources(segments, rules)
    if batches is not None:
        refs = apply_rules(deepcopy(raw), rules)
        notices.extend(reconcile(raw, events))
        facts = apply_rules(raw, rules)
    else:
        facts = refs = apply_rules(raw, rules)
    result = recode(Worksheet(segments=segments, inputs=facts), rules, defaults, plan=(refs, excluded))
    result.update(mode="ai" if batches is not None else "local", warnings=list(dict.fromkeys(notices)))
    return result


async def convert(request, rules, defaults, provider, key):
    segments, sheet = read_segments(request.text, request.station, request.format)
    if sheet is not None:
        result = recode(sheet, rules, defaults)
        result.update(
            mode="recode",
            usage=None,
            warnings=["已读取原始证据和人工修改，按当前版本的规则及默认参数重新编码。"],
        )
        return result
    rules = {k: v for k, v in rules.items() if k != "ST10参考"}
    batches = None
    usage = None
    if request.mode == "ai":
        batches = []
        usage = Counter()
        for start in range(0, len(segments), 4):
            batch = segments[start : start + 4]
            units, cost = await infer(provider, key, batch, rules)
            batches.append((batch, units))
            usage.update(cost)
    result = analyze_segments(segments, rules, defaults, batches)
    result["usage"] = usage
    return result
