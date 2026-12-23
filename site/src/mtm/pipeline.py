"""Independent A → B → C → D → E orchestration."""

import re
from collections import Counter, defaultdict

from .audit import build_traces
from .events import event_key
from .parameters import configured, resolve, provenance, flat, adopt, shared_weights
from .candidates import annotate, alternatives, level, judgment, CONDITIONAL, PENDING
from .timing import measure
from .engine import encode
from . import document
from .language import standardize
from time import perf_counter
from .analysis import analyze, ms
from .sequence import Sequence
from .interpretations import choices
from .models import Action, Worksheet
from .professional import apply_rules, evidence_text
from .reconcile import assemble, locate, render, restore
from .review import (
    CONFIRMED,
    RULE,
    CATEGORY,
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
from .composition import explain
from .fusion import route, fuse
from .ledger import Ledger
from .units import organize
from .progress import stage, current as current_run


def reparse(a, rules):
    phrase = a["standardDescription"] or a["sourceText"]
    parsed = parse_local([{"id": "edit", "text": phrase, "hand": a["hand"]}], rules)
    if len(parsed) != 1:
        raise ValueError("请为每行填写一个独立动作，多个动作请用“拆分”处理")
    fresh = parsed[0]
    previous = a["actionFamily"]
    for k in [
        "actionFamily",
        "verb",
        "object",
        "target",
        "tool",
        "origin",
        "method",
        "ruleHints",
    ]:
        a[k] = fresh[k]
    for k in ["actor", "hand"]:
        if fresh[k]:
            a[k] = fresh[k]
    if previous and previous != a["actionFamily"]:
        a["parameters"] = {}
        a["quote"] = ""
    for key, value in fresh["parameters"].items():
        if key not in a["manualFields"]:
            a["parameters"][key] = value
    for k in ("quantity", "frequency"):
        if fresh[k] is not None and k not in a["manualFields"]:
            a[k] = fresh[k]
    if fresh["evidence"] != "explicit":
        a["evidence"] = fresh["evidence"]
    a["assumptions"] = list(fresh.get("assumptions", []))
    a["suggestions"] = fresh.get("suggestions", [])
    if fresh["issue"]:
        review(a, fresh["issue"])
    a["reparse"] = False


def recover_missing(facts, visible, ledger, rules):
    """One local pass for independent completed predicates with no matching fact.

    Keep overlapping, parallel and explicitly excluded ranges for their existing
    adjudicator. Never insert a substitute from a guessed family or an answer.
    """
    from .fact_audit import COMPATIBLE
    from .units import supporting
    by_id = {s["id"]:s for s in visible}
    covered = set()
    occupied = defaultdict(list)
    for fact in facts:
        covered.update(e["actionId"] for e in ledger.linked(fact))
        for sid,quote in fact["fragments"]:
            text = ledger.segments[sid]["text"]
            start = text.find(quote)
            if start >= 0:
                occupied[sid].append((start,start+len(quote)))
    scanned = set()
    additions = []
    for e in ledger.events:
        sid, q = e["sourceSegmentId"], e["quote"]
        allowed = COMPATIBLE.get(e["actionConcept"])
        if (not allowed or sid not in by_id or e["actionId"] in covered or
                not e["standalone"] or e["executionStatus"]!="完成" or
                e["parallelGroup"] or not e["originalVerb"] or supporting(q,[e])):
            continue
        start,end = e["evidenceSpan"]
        text = by_id[sid]["text"]
        key = (sid,start,end)
        if (key in scanned or q!=text[start:end] or text.count(q)!=1 or
            any(x<end and y>start for x,y in occupied[sid])):
            continue
        scanned.add(key)
        candidates = parse_local([dict(by_id[sid],text=q)],rules)
        if len(candidates)!=1:
            continue
        candidate = candidates[0]
        hits = ledger.linked(candidate)
        if (candidate["actionFamily"] not in allowed or len(hits)!=1
                or hits[0]["actionId"] != e["actionId"]):
            continue
        e["locallyRecovered"] = True
        additions.append(candidate)
        occupied[sid].append((start,end))
    return additions


def parse_sources(segments, rules, ledger=None):
    visible, excluded = scope(segments)
    facts = parse_local(visible, rules, original=segments, excluded=excluded)
    ledger = ledger or Ledger(segments)
    recovered = recover_missing(facts, visible, ledger, rules)
    facts.extend(recovered)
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
    def position(a):
        sid = a["segmentIds"][0]
        offset = ledger.segments[sid]["text"].find(a["fragments"][0][1]) if recovered and a["fragments"] else 0
        return index[sid],offset
    facts.sort(key=position)
    for a in facts:
        source = segments[index[a["segmentIds"][0]]]
        for key in ("station", "groupId", "stepId"):
            a[key] = source.get(key, "")
    from .actuation import refine_controls, bind_controls
    from .observation import refine_observations, attach_guidance
    from .continuity import consolidate

    facts = organize(facts, ledger, excluded)
    facts = refine_observations(facts)
    from .strokes import refine as refine_strokes
    facts = refine_controls(facts, rules)
    facts = bind_controls(facts,ledger)
    facts = refine_strokes(facts,ledger)
    from .qualifiers import connect, resolve_trailing
    from .handling import prepare, stitch
    facts = prepare(facts, ledger)
    facts = consolidate(facts, ledger, rules)
    trailing = []
    facts = connect(facts, ledger, excluded, trailing)
    facts = stitch(facts, ledger)
    resolve_trailing(facts, trailing, excluded)
    attach_guidance(facts, ledger, excluded)
    from .custody import bind_references
    bind_references(facts, ledger)
    from .purpose import reconcile as resolve_purposes
    facts = resolve_purposes(facts, ledger, excluded)
    # Backward associations can attach a leading adverb or source after
    # its verb. Keep the source order even for spans within the same segment.
    for a in facts:
        if len(a["fragments"]) < 2:
            continue
        def fragment_position(fragment):
            sid, literal = fragment
            return index[sid], ledger.segments[sid]["text"].find(literal)
        a["fragments"].sort(key=fragment_position)
        a["segmentIds"].sort(key=index.get)
        if len(a["segmentIds"]) > 1:
            a["sourceText"] = "\n".join(ledger.segments[s]["text"] for s in a["segmentIds"])
    return facts, excluded


def semantics(a, trace, d, ref, issues, origins):
    src = evidence_text(ref or a)
    direction = re.search(
        r"(?:朝|往|向|沿)(?:画面|设备)?(?:左|右|前|后|上|下|内|外)(?:侧|方)?|顺时针|逆时针",
        src,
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
        "objectId",
        "linkBasis",
        "repeatRole",
    )
    known = {**(ref["parameters"] if ref else {})}
    if origins.get("类型") == "语义推断":
        known.pop("类型", None)
    inferred = []
    if role:
        inferred.append(
            dict(
                field="quantity",
                value=a["quantity"],
                basis="B01 首次 1 次，其余为原文总次数减 1",
            )
        )
    if role == "following" and "距离cm" in known and "直径" in src:
        inferred.append(
            dict(
                field="距离cm",
                value=known.pop("距离cm"),
                basis="P2 Z2 手轮完整一圈的路径为直径乘以 π",
            )
        )
    for k in ("quantity", "frequency"):
        if ref and ref[k] is not None:
            if origins.get(k) == "语义假设":
                inferred.append(
                    dict(field=k, value=ref[k], basis="按逐个操作估计，核实实际次数")
                )
                known.pop(k, None)
            else:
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
    supplied = {k: v for k, v in flat(a).items() if origins.get(k) == "人工"}
    return dict(
        **{k: a[k] for k in fields},
        direction=direction[0] if direction else "",
        completion=(
            "不确定"
            if a["inputMode"] == "视频观察记录"
            and any(obs["completion"] != "完成" for obs in a["observations"])
            else state(src)
            if a["evidence"] == "explicit"
            else "不确定"
        ),
        negated=state(src) == "否定",
        relation="同时"
        if a["parallelGroup"]
        else "重复"
        if role or (a["quantity"] or 0) > 1 and a["actionFamily"] != "K"
        else "顺序",
        count=a["quantity"],
        distanceCm=a["parameters"].get("距离cm"),
        walkingMeters=a["quantity"]
        if a["actionFamily"] == "K" and a["verb"] == "行走"
        else None,
        known=known,
        manual=supplied,
        missing=expected_fields(a, d),
        inferred=inferred,
        uncertainty=[i["message"] for i in issues],
        eventIds=[e["id"] for e in trace["events"]],
    )


def recode(
    sheet: Worksheet,
    rules,
    defaults,
    *,
    plan=None,
    profiles=(),
    _approved=None,
    ledger=None,
    edit_cache=None,
):
    rules = {k: v for k, v in rules.items() if k != "ST10参考"}
    defaults = configured(rules, defaults)
    segments = [s.model_dump() for s in sheet.segments]
    # Preserve the immutable source interpretation during factor-only edits.
    # Always revalidate cross-row dependencies, user choices and confirmations.
    cached = False
    if edit_cache is not None and not plan and not ledger and len(segments) <= 256:
        from copy import deepcopy
        from hashlib import sha256
        import json

        key = sha256(json.dumps([
            segments, document.REVISION, document.SEMANTICS, fingerprint(rules), defaults, profiles
        ], ensure_ascii=False, sort_keys=True).encode())
        for item in sheet.inputs:
            key.update(
                item.model_dump_json(
                    include={
                        "segmentIds",
                        "evidenceUnits",
                        "boundary",
                        "analysisSource",
                        "aiUnits",
                    }
                ).encode()
            )
        cached = edit_cache.get("key") == key.digest()
        if cached:
            ledger, refs_plan, excluded = deepcopy(edit_cache["value"])
    else:
        edit_cache = None
    if not cached:
        if ledger is None and any(a.evidenceUnits for a in sheet.inputs):
            from .fusion import persist

            ledger = persist(segments, sheet.inputs)
        ledger = ledger or Ledger(segments)
        if plan is None:
            if any(
                not a.aiUnits
                and a.segmentIds
                and not a.boundary
                and not a.analysisSource.startswith("AI 未定位")
                for a in sheet.inputs
            ):
                raw, excluded = parse_sources(segments, rules, ledger)
                refs_plan = apply_rules(raw, rules)
            else:
                _, excluded = scope(segments)
                refs_plan = []
        else:
            refs_plan, excluded = plan
        if edit_cache is not None:
            edit_cache.update(
                key=key.digest(), value=deepcopy((ledger, refs_plan, excluded))
            )
    by_id = {s["id"]: s for s in segments}
    order = {sid: i for i, sid in enumerate(by_id)}
    if len(by_id) != len(segments):
        raise ValueError("片段编号不可重复")
    # Old exports may contain a row for a wholly negated source. Keep its
    # audit evidence, never carry the obsolete row forward.
    excluded_only = {
        sid
        for sid, seg in by_id.items()
        if any(
            x["segmentId"] == sid
            and not seg["text"][: x["start"]].strip("。 ，")
            and not seg["text"][x["end"] :].strip("。 ，")
            for x in excluded
        )
    }
    actions = []
    seq = Counter()
    previous = defaultdict(set)
    version = rules["版本"]
    legal = {r["id"] for r in rules["拆分与例外"]}
    sequence = Sequence()
    contexts = []
    frames = []
    rebuilt = set()
    for item in sheet.inputs:
        a = item.facts()
        ids = a["segmentIds"]
        if (
            not set(ids) <= by_id.keys()
            or len(ids) != len(set(ids))
            or ids != sorted(ids, key=order.get)
        ):
            raise ValueError("片段编号无效、重复或顺序不符")
        if ids and set(ids) <= excluded_only:
            continue
        refs = [by_id[sid] for sid in ids]
        if refs:
            if len({(s["station"], s["groupId"]) for s in refs}) > 1:
                raise ValueError("不可跨工站或大步骤合并片段")
            for field in ("station", "groupId"):
                a[field] = a[field] or refs[0][field]
            a["timestamp"] = " / ".join(
                dict.fromkeys(r["timestamp"] for r in refs if r["timestamp"])
            )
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
        if a["contextUnits"] and not a["boundary"] and a["repeatRole"] != "following":
            if not ids or any(
                order.get(u["segmentId"], len(order)) > order[ids[0]]
                for u in a["contextUnits"]
            ):
                raise ValueError("控制证据必须早于当前动作")
            sequence.lead(a, by_id)
        if a["reparse"]:
            reparse(a, rules)
            a["manualFields"] = sorted(
                set(a["manualFields"]) | {"standardDescription", "actionFamily"}
            )
        if (
            "actionFamily" in a["manualFields"]
            and "standardDescription" not in a["manualFields"]
        ):
            a["standardDescription"] = ""
        if a["boundary"] and ids:
            # A user-defined interval has its own reference. Do not compare it with the old group.
            parts = [
                dict(by_id[sid], text=q)
                for sid, q in a["fragments"]
                if sid in ids and q and q in by_id[sid]["text"]
            ]
            if (
                not parts
                or len(parts) != len(a["fragments"])
                or set(ids) != {s["id"] for s in parts}
            ):
                raise ValueError("拆合后的证据与原文不符")
            combined = "，".join(q["text"] for q in parts)
            manual = parse_local(
                [dict(id="manual", text=combined, hand=a["hand"])], rules
            )
            if len(manual) == 1:
                base = Action(**manual[0]).facts()
                base.update(segmentIds=ids, fragments=a["fragments"])
                refs_plan.extend(apply_rules([base], rules))
            else:
                review(a, "请核对人工边界，原文未支持唯一独立动作")
        elif plan is None and a["aiUnits"]:
            identity = (tuple(ids), tuple(a["fragments"]), event_key(a))
            if identity not in rebuilt:
                fresh = restore(a, by_id, sequence.enter(a), rules)
                refs_plan.extend(apply_rules([fresh], rules))
                rebuilt.add(identity)
        if (
            a["aiUnits"]
            and not a["boundary"]
            and "standardDescription" not in a["manualFields"]
        ):
            a["standardDescription"] = (
                render(a) if "actionFamily" not in a["manualFields"] else ""
            )
        if a["actionFamily"] == "P" and a["heldConfirmed"]:
            a["assumptions"] = [
                n for n in a["assumptions"] if not n.startswith("P01 假设")
            ]
        contexts.append(sequence.advance(a))
        current = contexts[-1]["after"]
        if current.get("lastChange"):
            a["objectId"] = current["lastChange"].split(" ", 1)[0]
        elif not a["aiUnits"]:
            a["objectId"] = ""
        if a["trailingUnits"] and not a["boundary"] and a["repeatRole"] != "first":
            if not ids or any(
                order.get(u["segmentId"], -1) < order[ids[-1]]
                for u in a["trailingUnits"]
            ):
                raise ValueError("收尾控制记录与原文顺序不一致")
            sequence.lead({**a, "contextUnits": a["trailingUnits"]}, by_id)
            contexts[-1]["after"] = sequence.enter(a)
        oid, snapshot = ledger.snapshot(a)
        if oid:
            a["objectId"] = oid
            contexts[-1] = snapshot
        else:
            a["objectId"] = ""
            contexts[-1] = {
                side: {
                    k: v
                    for k, v in part.items()
                    if k in ("held", "object", "uncertainty")
                }
                for side, part in contexts[-1].items()
            }
        frames.append((key, contexts[-1]["before"]))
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
    with stage("validation", "核对证据、对象与动作边界"):
        traces = build_traces(actions, by_id, rules)
    rows = []
    index = EvidenceIndex(refs_plan, actions, traces, excluded)
    # An unrelated station or another group's edit does not invalidate this group's approvals.
    shared = fingerprint(rules)
    # Cache only pure card inputs within an edit session. Revalidate evidence,
    # cross-row dependencies, alternatives and sign-off after every edit.
    encodings = {}
    if edit_cache is not None:
        revision = fingerprint([shared, defaults])
        if not cached or revision != edit_cache.get("encodingRevision"):
            edit_cache.update(encodingRevision=revision, encodings={})
        encodings = edit_cache["encodings"]
    weights = shared_weights(actions, index, traces)
    group_events = defaultdict(list)
    for a in actions:
        group_events[a["station"], a["groupId"]].append(
            [
                a[k]
                for k in (
                    "segmentIds",
                    "fragments",
                    "stepId",
                    "parallelGroup",
                    "repeatRole",
                    "actionFamily",
                    "object",
                    "origin",
                    "target",
                    "tool",
                    "hand",
                    "boundary",
                )
            ]
        )
    fingerprints = {key: fingerprint(items) for key, items in group_events.items()}
    priority = {r["id"]: r.get("优先级", 2) for r in rules["拆分与例外"]}
    run = current_run()
    if run:
        run.unitCount = 0
        run.unitTotal = len(actions)
        run.pending = 0
        run.send("rules", f"核对 {len(actions)} 个计码单元")
    for pos, (a, trace) in enumerate(zip(actions, traces)):
        hands = list(
            dict.fromkeys(
                by_id[sid]["hand"] for sid in a["segmentIds"] if by_id[sid]["hand"]
            )
        )
        trace["handSequence"] = hands
        if len(hands) > 1:
            trace["relation"] += " · 同一对象手别变化，请核实是否另有交接"
        manual_ref = None
        if not a["segmentIds"]:
            candidates, suppressed = parse_sources(
                [dict(id="manual", text=a["sourceText"], hand="")], rules
            )
            candidates = apply_rules(candidates, rules)
            if len(candidates) == 1 and not suppressed:
                manual_ref = candidates[0]
        source_ref, duplicate, forbidden = (
            index.lookup(a, trace) if a["segmentIds"] else (manual_ref, False, False)
        )
        effective, origins, conflicts = resolve(
            a,
            source_ref,
            by_id,
            profiles,
            rules,
            weights,
            ledger.catalog.get(a["objectId"], {}).get("names", []),
        )
        desc = a["standardDescription"] or standardize(effective)
        # The model record and raw descriptors are immutable. Only the explicit manual
        # fields are edits, and they always go through the same independent checks.
        with stage("validation", announce=False):
            issues, ref = before(
                effective,
                desc,
                trace,
                index,
                rules,
                defaults,
                manual_ref,
                ledger.linked(a),
            )
        issues.extend(
            dict(stage="编码前", status=RULE, message=msg) for msg in conflicts
        )
        issues.sort(key=lambda issue: issue["status"] not in (CATEGORY, RULE))
        if not issues and a["issue"] in ("需要实际行走米数", "核实台阶步数"):
            a["issue"] = ""
        if ref:
            hints = ref["ruleHints"]
            if ref["actionFamily"] != a["actionFamily"]:
                hints = [i for i in hints if i.startswith(("N", "L"))]
                hints.extend(
                    r["id"]
                    for r in rules["拆分与例外"]
                    if r["id"] == a["actionFamily"] + "01"
                )
            a["ruleHints"] = list(dict.fromkeys(i for i in hints if i in legal))
        a["ruleHints"].sort(key=lambda i: priority[i])
        effective["ruleHints"] = a["ruleHints"]
        # A03 constrains confirmation and time aggregation, not code legality.
        pre = not issues
        options = []
        if pre:
            with stage("rules", announce=False):
                if edit_cache is not None:
                    encoding_key = fingerprint(
                        [
                            effective.get(k)
                            for k in (
                                "actionFamily",
                                "evidence",
                                "quantity",
                                "frequency",
                                "ruleHints",
                                "parameters",
                            )
                        ]
                    )
                if edit_cache is not None and encoding_key in encodings:
                    decision = deepcopy(encodings[encoding_key])
                else:
                    decision = encode({**effective, "issue": ""}, defaults, rules)
                    if edit_cache is not None:
                        if len(encodings) >= 512:
                            encodings.pop(next(iter(encodings)))
                        encodings[encoding_key] = deepcopy(decision)
            # Only an independently grounded, unique proposed code can enter post-validation.
            if (
                effective["evidence"] == "inferred"
                and len(decision["candidates"]) == 1
                and decision["status"] == "待确认-补全"
            ):
                decision["code"] = decision["candidates"][0]
            with stage("validation", announce=False):
                issues = after(effective, desc, decision, rules, defaults)
            if not issues:
                annotate(effective, ref, trace, decision)
                proposals = [
                    u["proposal"]["recommendedCandidate"]
                    for u in a["aiUnits"]
                    if u.get("proposal")
                ]
                if any(
                    c["suggestedCode"] and c["suggestedCode"] != decision["code"]
                    for c in proposals
                ):
                    decision["status"] = "待确认-补全"
                    decision["assumptions"].append(
                        "模型建议与当前工序卡结果不同，需核对"
                    )
                options = choices(
                    a,
                    ref,
                    desc,
                    trace,
                    index,
                    by_id,
                    profiles,
                    rules,
                    defaults,
                    decision,
                )
                if options:
                    decision.update(
                        status="需核实",
                        reviewReason="有多个符合条件的解释，请选择一种。仅主候选计入预估",
                    )
                if a["choice"] and a["choice"] != decision["code"]:
                    a["choice"] = ""
                    decision.update(
                        status="待确认-补全",
                        reviewReason="所选方案与新参数不符，请核实重编码结果",
                    )
        else:
            options = alternatives(effective, desc, issues, rules, defaults)
            decision = dict(
                code="",
                quantity=effective["quantity"],
                frequency=effective["frequency"],
                parameters=effective["parameters"],
                ruleIds=a["ruleHints"],
                assumptions=[],
                candidates=[],
            )
        if issues:
            decision.update(
                status="需核实",
                code="",
                candidates=[o["code"] for o in options],
                reviewReason="；".join(i["message"] for i in issues),
            )
        if issues and options:
            decision["reviewReason"] = "；".join(
                o["code"] + " · " + o["condition"] for o in options
            )
            decision["assumptions"] = list(a["assumptions"])
            decision["status"] = "条件待核实"
        decision["parameterSources"] = provenance(effective, decision, origins)
        decision["alternatives"] = options
        previous_confirmation = a.pop("confirmation")
        group, prior = frames[pos]
        stamp = fingerprint([shared, fingerprints[group], prior, a, desc, decision])
        can_confirm = bool(
            decision["code"] and not issues and not options and not a["parallelGroup"]
        )
        confirmed = can_confirm and (previous_confirmation == stamp or pos == _approved)
        a["confirmation"] = stamp if confirmed else ""
        disputed = any(note.startswith("融合复核") for note in a["assumptions"])
        requires_review = disputed or bool(
            a["manualFields"] or a["boundary"] or a["choice"]
        )
        eligible = can_confirm and (
            confirmed or (not requires_review and decision["status"] == "确认")
        )
        if can_confirm and not eligible and decision["status"] == "确认":
            decision.update(
                status="待确认-补全",
                reviewReason="当前修改或候选分歧已经重新审核，请核对后确认",
            )
        review_level = level(effective, decision, issues, eligible)
        candidate = decision["code"] if not eligible else ""
        if decision["code"]:
            decision["candidates"] = (
                [v["code"] for v in options]
                if options
                else [candidate]
                if candidate
                else []
            )
        if confirmed:
            decision.update(
                status="确认", reviewReason="已核对当前动作、参数和选码依据"
            )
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
            before="通过"
            if pre
            else "待核实"
            if review_level in (CONDITIONAL, PENDING)
            else "阻断",
            after="仅校验条件码"
            if not pre and options
            else "未执行"
            if not pre
            else "阻断"
            if issues
            else "通过",
            issues=issues,
            confirmable=can_confirm and not eligible,
            fingerprint=stamp,
            invalidated=bool(previous_confirmation and not confirmed),
        )
        default_fields = [
            k
            for k, label in decision["parameterSources"].items()
            if label.startswith("默认")
        ]
        parameter_issues = [
            i
            for i in issues
            if i["status"] == "缺少必要参数"
            or options
            and re.search("米数|距离|步数|类型|次数|重量|频率", i["message"])
        ]
        fact_problems = [i["message"] for i in issues if i not in parameter_issues]
        semantic_status = (
            "语义待核实"
            if fact_problems or not a["actionFamily"]
            else "语义有条件"
            if disputed or a["assumptions"] and not eligible
            else "语义已识别"
        )
        param_status = (
            "待核对参数"
            if default_fields or parameter_issues or options
            else "未进入匹配"
            if not pre
            else "参数齐备"
        )
        audit.update(
            semanticStatus=semantic_status,
            parameterStatus=param_status,
            defaultFields=default_fields,
            checks={
                "原文证据": "已定位" if trace["events"] and not forbidden else "待核对",
                "语义事实": semantic_status,
                "对象状态": (
                    "待核对"
                    if contexts[pos]["after"].get("uncertainty")
                    else a["objectId"] or "无独立物料"
                ),
                "拆合": (
                    "待核对"
                    if not ref or duplicate or a["parallelGroup"]
                    else trace["relation"]
                ),
                "类别": (
                    "冲突"
                    if any(i["status"] == CATEGORY for i in issues)
                    else a["actionFamily"] or "未定"
                ),
                "影响因素": param_status,
                "编码时值": audit["after"],
            },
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
                context=contexts[pos],
                ruleVersion=version,
                judgment=judgment(effective, trace, decision, review_level, rules),
                reviewLevel=review_level,
                reviewStatus=review_status,
                candidateCode=candidate,
                audit=audit,
                eligible=eligible,
                finalCode=decision["code"] if eligible else "",
                semantics=semantics(effective, trace, decision, ref, issues, origins),
            )
        )
        if run:
            run.unitCount = pos + 1
            run.pending += int(not eligible and a["actionFamily"] != "PROC")
            if (
                run.unitCount % max(1, run.unitTotal // 12) == 0
                or run.unitCount == run.unitTotal
            ):
                run.send("rules", f"已核对 {run.unitCount} / {run.unitTotal} 行")
    if run and run.unitTotal:
        run.finish("rules")
    if run:
        run.send("audit", "复核事件映射、边界与计时")
    with stage("details"):
        result = explain(
            dict(
                rows=rows,
                segments=segments,
                version=version,
                warnings=[],
                excluded=excluded,
                objectStates=ledger.states,
                objects=ledger.catalog,
            ),
            ledger.events,
        )
        from .fusion import _resolve_status
    with stage("audit", announce=False):
        _resolve_status(ledger, rows)
        from .outcome import classify

        classify(result)
    with stage("timing"):
        result["timing"] = measure(rows)
        result["timing"]["supportCount"] = sum(
            e.get("standalone") is False for e in ledger.events
        )
        result["timing"]["unmappedCount"] = len(result["unmapped"])
        result["timing"]["incomplete"] = bool(
            result["unmapped"] or result["timing"]["omittedCount"]
        )
    return result


def approve(sheet, position, rules, defaults, profiles):
    current = recode(sheet, rules, defaults, profiles=profiles)
    rows = current["rows"]
    if (
        type(position) is not int
        or not 0 <= position < len(rows)
        or rows[position]["reviewStatus"] != CONFIRMED
    ):
        raise ValueError("审核依据已变更，请先重新编码并核对当前候选")
    row = rows[position]
    adopt(row, configured(rules, defaults))
    pinned = Worksheet(segments=current["segments"], inputs=[r["input"] for r in rows])
    result = recode(pinned, rules, defaults, profiles=profiles, _approved=position)
    checked = result["rows"][position]
    if not checked["eligible"] or any(
        row[k] != checked[k]
        for k in ("finalCode", "parameters", "quantity", "frequency")
    ):
        raise ValueError("参数复核不一致，未确认，请检查参数来源")
    return result


def analyze_segments(segments, rules, defaults, *, profiles=(), mode="工序动作描述", extracted=None):
    ledger = Ledger(segments, extracted=extracted)
    with stage("units"):
        raw, excluded = parse_sources(segments, rules, ledger)
        facts = apply_rules(raw, rules)
    for fact in facts:
        fact["inputMode"] = mode
    result = recode(
        Worksheet(segments=segments, inputs=facts),
        rules,
        defaults,
        plan=(facts, excluded),
        profiles=profiles,
        ledger=ledger,
    )
    result.update(mode="local", usage=None)
    return result


def finish_ai(segments, rules, defaults, diagnostics, usage, profiles=()):
    # Keep comparison structurally separate. It is never input to AI review or a fallback.
    if diagnostics["success"] and not any(
        u.get("family") or u.get("alternative")
        for batch in diagnostics["batches"]
        for u in batch.get("output", ())
    ):
        # A physical-only response is not a second, independent UAS worksheet.
        # Audit and encode the proposals once through field_fusion and ZEN.
        diagnostics["physicalOnly"] = True
        for b in diagnostics["batches"]:
            if b["success"] and b["notes"]:
                b["status"] = "AI 分析部分成功"
        return dict(
            rows=[],
            usage=usage,
            warnings=[b["error"] for b in diagnostics["batches"] if b.get("error")],
        )
    if diagnostics["success"]:
        items, excluded = locate(segments, diagnostics)
        if items and not any(unit for segment, unit in items) and not excluded:
            diagnostics.update(success=False, status="模型输出格式错误")
            items = []
        facts = apply_rules(
            assemble(items, rules, diagnostics.get("inputMode", "工序动作描述")), rules
        )
        from .units import supporting

        ledger = Ledger(segments)
        facts = [a for a in facts if not supporting(evidence_text(a), ledger.linked(a))]
        diagnostics["stateObservations"] = [x for x in excluded if x.get("stateOnly")]
    else:
        facts, excluded = [], []
    result = recode(
        Worksheet(segments=segments, inputs=facts),
        rules,
        defaults,
        plan=(facts, excluded),
        profiles=profiles,
        ledger=ledger if diagnostics["success"] else None,
    )
    # Distinguish genuine HTTP/schema success from a supported semantic solution.
    if diagnostics["success"]:
        for batch in diagnostics["batches"]:
            if not batch["success"]:
                continue
            for row in result["rows"]:
                ids = set(row["input"]["segmentIds"]).intersection(batch["ids"])
                if not ids:
                    continue
                if row["reviewLevel"] == "已阻断":
                    batch["notes"].append("、".join(sorted(ids)) + " 未通过专业审核")
                elif any(note.startswith("AI 首选") for note in row["assumptions"]):
                    batch["notes"].append(
                        "、".join(sorted(ids)) + " 类别经规则复核调整，须确认"
                    )
            if batch["notes"]:
                batch["status"] = diagnostics["status"] = "AI 分析部分成功"
    warnings = [
        msg for b in diagnostics["batches"] for msg in [b["error"], *b["notes"]] if msg
    ]
    if len(warnings) > 3:
        warnings = [
            *warnings[:2],
            f"共 {len(warnings)} 条分析提示，详见模型请求与逐行审核",
        ]
    if diagnostics.get("comparisonError"):
        warnings.append(diagnostics["comparisonError"])
    result.update(
        mode="ai",
        usage=usage,
        diagnostics=diagnostics,
        warnings=list(dict.fromkeys(warnings)),
    )
    return result


def restore_batches(d, prior, segments):
    """Only re-analyze failed spans. Keep valid units even across partial batch errors."""
    from copy import deepcopy

    replaced = set(d["checkedIds"]) - set(d["failedIds"])
    # A retry may itself be partial. A newly returned observation supersedes
    # only its own predicate span. Do not count old + new versions as two acts.
    def anchor(u):
        return (u["segmentId"],u.get("offset"),u["verb"],u["quote"])

    fresh = {anchor(u) for b in d["batches"] if b["success"] for u in b["output"]}
    keep = []
    checked = set(d["checkedIds"])
    for old in prior["batches"]:
        remaining = [sid for sid in old["ids"] if sid not in replaced]
        if not remaining or not old["success"]:
            continue
        saved = deepcopy(old)
        saved.update(ids=remaining,reused=True,called=False,attempts=0)
        saved.pop("runtime",None)
        saved.pop("usage",None)

        if saved.get("review"):
            saved["review"]["called"] = False
        saved["output"] = [u for u in saved["output"]
                           if u["segmentId"] in remaining and anchor(u) not in fresh]
        if saved["output"]:
            supported = {u["segmentId"] for u in saved["output"]}
            saved["ids"] = [sid for sid in remaining if sid in supported]
            saved["recoveredFields"] = [r for r in saved.get("recoveredFields",())
                                        if r["id"] in supported]
            saved["unresolved"] = {sid:v for sid,v in saved.get("unresolved",{}).items()
                                   if sid in supported}
            # Retain the original response, while keeping the active review
            # scoped to the evidence actually reused by this request.
            saved["previousNotes"] = saved.get("notes",[])
            saved["notes"] = [n for n in saved["previousNotes"] if n.split(" ",1)[0] in supported]
            checked.update(supported)
            keep.append(saved)
    d["batches"] = keep + d["batches"]
    d["checkedIds"] = [s["id"] for s in segments if s["id"] in checked]
    if keep and not d["success"]:
        d.update(success=True, status="AI 分析部分成功")
    d["reusedCount"] = len(keep)


async def _convert(
    request, rules, defaults, provider, key, *, profiles=(), examples=(), resume=None,
    prepared=None, memo=None,
):
    start = perf_counter()
    from .progress import current, stage
    from . import lexicon

    run = current()
    with stage("read"):
        prepared = prepared or document.read(request)
        segments, sheet = prepared.segments, prepared.sheet
        run.data["prepared"] = prepared
        run.total = len(sheet.segments if sheet is not None else segments)
    with stage("terms"):
        for s in segments or []:
            lexicon.match(s["text"])
    if not request.useExamples or not examples or request.mode == "local":
        run.send("cases", "未启用或无可用案例")
    await run.checkpoint()
    if sheet is not None:
        result = recode(sheet, rules, defaults, profiles=profiles)
        result.update(
            mode="recode",
            usage=None,
            warnings=["已按现有规则复算导入数据，没有调用模型。"],
        )
        if sheet._unresolved_ids:
            result["diagnostics"] = dict(
                mode="recode", status="导入未完成的候选", success=True,
                failedIds=list(sheet._unresolved_ids), partialFallback=True,
                batches=[], callCount=0, reviewCount=0,
            )
        return result
    rules = {k: v for k, v in rules.items() if k != "ST10参考"}
    run.context = "baseline" if request.mode != "local" else "local"
    with stage("baseline", announce=False):
        local = analyze_segments(
            segments, rules, defaults, profiles=profiles, mode=request.inputMode,
            extracted=document.extract(segments,memo) if memo is not None else None,
        )
    if any(r["code"] or r.get("candidates") or r.get("candidateCode") for r in local["rows"]):
        run.data["firstGeneratedMs"] = ms(run.start)
    run.actionsTotal = len(local["semanticActions"])
    run.actions = run.actionsTotal
    run.send("events" if run.context == "baseline" else "details", "已提取原文语义事件")
    if request.mode == "embedded":
        from .embedded import provider as local_provider, preview

        provider, key = local_provider(), ""
    criteria = (
        route(local, segments)
        if request.mode != "local" and not request.forceSemantic
        else {s["id"]: "用户明确要求语义复核" for s in segments}
        if request.mode != "local" else {}
    )
    if request.mode != "local" and not request.forceSemantic:
        document.focus(local, prepared, criteria)
    decisions = local.pop("routeDetails", {})
    run.done.update(s["id"] for s in segments)
    run.pending = sum(
        not r["eligible"] for r in local["rows"] if r["actionFamily"] != "PROC"
    )
    await run.checkpoint()
    if criteria:
        # Include only the linked operation. Prior custody and the next local
        # reference travel through windows, never a blanket resend of a station.
        from .fusion import bundles

        for ids in bundles(segments, local["rows"]):
            if any(sid in criteria for sid in ids):
                for sid in ids:
                    criteria.setdefault(sid, "连续计码单元")
        if memo is not None and not resume:
            resume = document.resume_unchanged(segments, criteria, memo)
        subset = [s for s in segments if s["id"] in criteria]
        pending = set(resume["failedIds"]) & set(criteria) if resume else set(criteria)
        if request.mode=="embedded":
            preview((resume or {}).get('snapshot') or local,pending)
        run.context = "analysis"
        run.actions = 0
        run.actionCounts = Counter(
            e["sourceSegmentId"] for e in local["semanticActions"]
        )
        run.actionsTotal = sum(run.actionCounts[sid] for sid in pending)
        if resume and not pending:
            diagnostics, usage = document.restore_model(resume), {}
        else:
            diagnostics, usage = await analyze(
                [s for s in subset if s["id"] in pending],
                rules,
                provider,
                key,
                configured(rules, defaults),
                request.inputMode,
                profiles,
                examples if request.useExamples else (),
                all_segments=segments,
                local=local,
            )
        if resume:
            restore_batches(diagnostics, resume, subset)
        diagnostics["mode"] = request.mode
        if run.cancelled or await run.checkpoint():
            # Canceled work has not completed the final fusion. If there was no
            # earlier sheet, its local snapshot may be kept only as provisional.
            if request.mode == "embedded":
                diagnostics.update(failedIds=[s["id"] for s in subset],
                                   partialFallback=True,success=False)
            return dict(local, diagnostics=diagnostics)
        run.modelState = diagnostics["status"]
        run.context = "fusion"
        run.send("fusion", "按动作证据核对字段与控制状态")
        try:
            with stage("comparison", announce=False):
                remote = (
                    finish_ai(subset, rules, defaults, diagnostics, usage, profiles)
                    if diagnostics["batches"]
                    else dict(rows=[], usage=usage, warnings=[])
                )
            with stage("combine", announce=False):
                result = fuse(
                    segments, local, remote, diagnostics, criteria, rules, defaults, profiles,
                )
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            if request.mode != "embedded":
                raise
            # Reject the entire unvalidated interpretation. The user may still
            # edit the already recoded baseline and retry the original input.
            reason = f"模型候选未通过审核，保留快速结果（{type(exc).__name__}）"
            diagnostics.update(
                success=False,
                fallback=True,
                status=reason,
                failedIds=[s["id"] for s in subset],
            )
            result = dict(
                local,
                mode=request.mode,
                diagnostics=diagnostics,
                warnings=[reason],
                usage=usage,
            )
    else:
        run.context = "local"
        run.modelState = "本地已处理，无需请求"
        result = local
        result.update(
            mode=request.mode,
            diagnostics=dict(
                mode=request.mode,
                status="本地分析"
                if request.mode == "local"
                else "混合 · 本地已处理，未调用模型",
                model="",
                protocol="",
                success=True,
                fallback=False,
                batches=[],
                callCount=0,
                reviewCount=0,
                routing={},
            ),
        )
    d=result["diagnostics"]
    if request.mode=="embedded":
        ordered=[s["id"] for s in segments]
        for sid, reason in criteria.items():
            decisions[sid] = {"level": 3, "reason": reason}
        d["routeDetails"] = decisions
        for label, level in (("modelIds",3), ("learnedIds",2), ("localIds",1)):
            d[label] = [sid for sid in ordered if decisions.get(sid,{}).get("level")==level]
        d["requestedIds"] = [sid for sid in d["modelIds"] if not resume or sid in pending]
        d["reusedIds"] = [sid for sid in d["modelIds"] if resume and sid not in pending]
        d["inferredIds"] = list(dict.fromkeys(
            sid for batch in d.get("batches",[]) if batch.get("runtime",{}).get("executed")
            for sid in batch["ids"]
        ))
        failed=set(d.get("failedIds",()))
        if failed:
            d["status"]="局部分析失败" if d["success"] else "模型分析未完成"
            for row in result.get("rows",()):
                if failed.intersection(row["input"]["segmentIds"]):
                    row["analysisFallback"]=True
        elif d.get("success") and d.get("callCount"):
            d["status"]="部分语义待复核" if any(
                batch.get("notes") or batch.get("unresolved")
                for batch in d.get("batches", ())
            ) else "AI 分析完成"
    result["diagnostics"]["elapsedMs"] = ms(start)
    return result


async def convert(
    request, rules, defaults, provider, key, *, profiles=(), examples=(), resume=None,
    prepared=None, memo=None,
):
    from .progress import conversion

    with conversion() as run:
        result = await _convert(
            request,
            rules,
            defaults,
            provider,
            key,
            profiles=profiles,
            examples=examples,
            resume=resume,
            prepared=prepared, memo=memo,
        )
        prepared = run.data["prepared"]
        if prepared.sources:
            document.Projection(prepared).attach(result)
        await run.checkpoint()
        d = result.setdefault(
            "diagnostics",
            dict(
                mode="recode",
                status="已复算",
                batches=[],
                callCount=0,
                reviewCount=0,
                success=True,
            ),
        )
        d.update(
            timings=run.timings(), elapsedMs=ms(run.start), cancelled=run.cancelled
        )
        document.summarize(result,d)
        d["input"]["reusedEvents"] = (memo or {}).get("reusedEvents", 0)
        if "firstGeneratedMs" in run.data:
            d["firstGeneratedMs"] = run.data["firstGeneratedMs"]
        elif any(r["code"] or r.get("candidates") or r.get("candidateCode") for r in result["rows"]):
            d["firstGeneratedMs"] = ms(run.start)
        if run.cancelled:
            d["status"] = "已取消 · 未提交本次结果"
        run.done.update(s["id"] for s in result["segments"])
        run.pending = sum(
            not r["eligible"] and r["actionFamily"] != "PROC" for r in result["rows"]
        )
        if not run.cancelled:
            run.context = "final"
            run.send("render", "正在交付已复核的结果")
        return result
