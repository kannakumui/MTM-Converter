"""A source-bound supervised pass. No retrieval, model or reference codes enter replay."""

import re
from collections import defaultdict

from .learning_align import clean, equivalent, display_code
from .learning_apply import LOCAL, structure, simple_verb
from .learning_correct import (
    Conflict,
    _scope,
    _roles,
    _check_card,
    prepare,
    replay,
    verify,
    _canonical_input,
)
from .scope import state, scope
from .learning_scores import FIELDS, score_unit, formal_sequence
from .semantic import _clauses, HAND


def witness(raw, standard):
    """Recover a predicate slot from two independently anchored arguments.
    The optional evidence is internal. It never becomes an imported annotation.
    """
    observed, reviewed = _roles(raw), _roles(standard)
    if not reviewed or not raw or len(raw) > 320:
        return
    role = reviewed[0]
    obj, concept = role["object"], role["actionConcept"]
    if not obj or obj not in raw:
        return
    verb = role["originalVerb"]
    event = dict(object=obj, actionConcept=concept, completion=state(raw), quote=raw)
    for k, name in (
        ("origin", "sourceLocation"),
        ("target", "targetLocation"),
        ("hand", "hand"),
        ("tool", "tool"),
    ):
        if role[name] and role[name] in raw:
            event[k] = role[name]
    if observed:
        matches = [
            r
            for r in observed
            if r["actionConcept"] == concept
            and equivalent(r["object"], obj)
            and r["originalVerb"] in raw
        ]
        if len(matches) == 1:
            return dict(event, verb=matches[0]["originalVerb"])
        return
    if len(reviewed) != 1 or state(raw) != "完成":
        return
    for guard, meaning in LOCAL.items():
        if concept != meaning:
            continue
        loc = event.get("origin" if guard == "pickup" else "target")
        if not loc:
            continue
        left, right = (loc, obj) if guard == "pickup" else (obj, loc)
        slot = raw.partition(left)[2].partition(right)[0]
        if guard == "pickup":
            slot = re.sub("^(里面|之中|里|内|中|上)", "", slot)
        if simple_verb(slot) and slot != verb and raw.count(slot) == 1:
            proof = structure(raw, slot, guard)
            if proof and proof[2:4] == (obj, loc):
                return dict(event, verb=slot)


def inspect(unit, link, first, rules, defaults):
    if link["conflict"] or unit.get("reviewIssue"):
        raise Conflict(link["conflict"] or unit["reviewIssue"])
    scoped = {s["id"]: s for s in first["segments"] if s["id"] in link["segmentIds"]}
    raw = _scope(link, scoped)
    if not raw:
        return None, link["problem"] or "需要更明确的原文范围"
    _check_card(unit, raw, rules, defaults)
    # Read enclosing source conditions afresh, including material outside a
    # cropped citation. Model exclusion records are intentionally not inputs.
    if unit["codes"] and len(scoped) == 1:
        from .document import prepare as prepare_source, Projection
        sources = prepare_source(list(scoped.values()))
        projection = Projection(sources)
        _, exclusions = scope(sources.segments)
        for span in exclusions:
            parts = projection.project(span["segmentId"],span["start"],span["end"])
            if clean(raw) and clean(raw) in clean(projection.quote(parts)):
                if span["completion"] in ("条件", "计划", "进行中"):
                    return None, "原文仅表明条件、意向或进行中，尚未证实执行"
                if span["completion"] == "否定":
                    raise Conflict("原文明确否定了本次执行")
    std = unit.get("standardDescription", "")
    link["raw"] = raw
    link["execution"] = state(raw)
    explicit = _roles(raw)
    reviewed = _roles(std)
    if len(explicit) == len(reviewed) == 1:
        a, b = explicit[0], reviewed[0]
        for field in ("object", "tool", "sourceLocation", "targetLocation"):
            x, y = a.get(field), b.get(field)
            if x and y and not equivalent(x, y) and y not in first["sourceText"]:
                if field == "object" and (re.search("其|它|上述|该", raw) or x in y or y in x):
                    continue
                if x in raw and y in std and a["actionConcept"] == b["actionConcept"]:
                    raise Conflict("标准动作增加或替换了原文明示的对象、工具或位置")
    # Ground a changed predicate inside a longer transfer before recomputing
    # its control chain. The rest of the instruction stays byte-for-byte intact.
    repairs = []
    if not unit.get("events") and len(scoped) == 1 and len(list(_clauses(raw))) > 1:
        for clause in _clauses(raw):
            if _roles(clause) or raw.count(clause) != 1:
                continue
            candidates = [(t, w) for t in _clauses(std) if (w := witness(clause, t))]
            if len(candidates) != 1:
                continue
            t, w = candidates[0]
            if any(h not in clause for h in re.findall(HAND, t)):
                continue
            replacement = _canonical_input(dict(standardDescription=t, events=[w]), clause, True)
            if replacement != clause:
                repairs.append((clause, replacement, w, t))
    event = witness(raw, std)
    annotation = unit
    if event and not unit.get("events"):
        link["witness"] = event
        # Only unknown predicates need a repair. Keep the supplied label mask unchanged.
        if not explicit:
            annotation = dict(unit, events=[event])
    if state(raw) == "不确定" and unit["codes"]:
        return None, "动作是否实际执行仍需确认"
    plan = prepare(annotation, link, first, scoped, raw)
    if plan and annotation is not unit:
        plan.expected.discard("events")
    if plan:
        if repairs and plan.segment["text"].count(raw) == 1:
            for clause, replacement, w, t in repairs:
                plan.revised = plan.revised.replace(clause, replacement, 1)
            if len(repairs) == 1:
                link["witness"] = repairs[0][2]
                link["predicateStandard"] = repairs[0][3]
        link["revision"] = plan.revised
    return plan, ""


def dependencies(links, units, states, plans):
    """A prediction edge alone is not proof of physical dependency."""
    previous, groups = {}, defaultdict(list)
    for link, unit in zip(links, units):
        uid = unit["unitId"]
        evidence = link.get("raw", link["evidence"])
        roles = _roles(evidence)
        obj = (link.get("witness") or {}).get("object") or (roles[0]["object"] if roles else "")
        sig = tuple(link["segmentIds"])
        if unit.get("status") == "并行" or re.search("同时|一边", link.get("originalEvidence", "")):
            groups[("parallel", sig)].append(uid)
        if unit.get("status") == "合并" or re.search("各自|每件|分别|合计", evidence):
            for sid in sig:
                groups[("joint", sid)].append(uid)
        if obj and re.search("松手|释放|放开|交接|重新取", evidence):
            previous.pop(obj, None)
        if re.search("其|它|上述|该[件物]|继续|随后|仍然", evidence) or any(
            r["actionConcept"] in ("place", "move", "orient", "assemble") for r in roles
        ):
            deps = (
                [previous[obj]]
                if obj in previous
                else (
                    [next(iter(previous.values()))]
                    if len(previous) == 1 and re.search("其|它|上述", evidence)
                    else []
                )
            )
            states[uid]["dependsOn"].extend(deps)
        if obj:
            previous[obj] = uid
        if re.search("松手|释放|放开|交接", evidence):
            previous.clear()
        if (p := plans.get(uid)) and p.raw != p.revised:
            groups[("patch", sig, p.raw)].append(uid)
    for key, ids in groups.items():
        if key[0] == "patch" and len({plans[i].revised for i in ids}) > 1:
            for i in ids:
                states[i].update(waiting="同一动作存在相互矛盾的释义", validity="pending")
        if key[0] == "joint":
            ids = [
                l["unitId"]
                for l in links
                if key[1] in l["segmentIds"]
                and any(
                    clean(l["evidence"]) in clean(k["evidence"])
                    or clean(k["evidence"]) in clean(l["evidence"])
                    for k in links
                    if k["unitId"] in ids
                )
            ]
        for i in ids:
            states[i]["dependsOn"] = sorted(set(states[i]["dependsOn"]) | (set(ids) - {i}))
    changed = True
    while changed:
        changed = False
        for uid, s in states.items():
            blocked = [i for i in s["dependsOn"] if states[i]["validity"] != "accepted"]
            if blocked and s["validity"] == "accepted":
                s.update(waiting="等待关联单元 " + "、".join(blocked), validity="pending")
                changed = True
    for uid, s in states.items():
        if s["validity"] != "accepted":
            plans.pop(uid, None)


def _comparison(grade, unit, link, s, edges, previous):
    """Re-use only the same immutable observation and the same local label.

    Alignment, dependence, physical checks, correction replay and admission
    remain fresh. Shared-event claims require ordered comparison across units.
    """
    if (previous is False or not grade.first.get("fingerprint") or unit.get("events")
            or s["dependsOn"] or s.get("maskedFields") or not link["matched"]
            or any(len(edges[i])!=1 for i in link["indices"])):
        grade.unit(unit,link)
        return
    from .review import fingerprint
    key = fingerprint([grade.first["fingerprint"],unit,link["indices"],link["segmentIds"],
                       link["evidence"],link["method"],link.get("substitution")])
    receipt = previous.get(key)
    if receipt:
        for field,values in receipt["fields"].items():
            grade.scores[field].extend(values)
        grade.unsafe.update(receipt["unsafe"])
        grade.diff.extend(receipt["differences"])
        s["reusedComparison"] = True
    else:
        start = len(grade.diff)
        sizes = {field:len(values) for field,values in grade.scores.items()}
        unsafe = set(grade.unsafe)
        grade.unit(unit,link)
        receipt = dict(fields={field:values[sizes.get(field,0):]
                               for field,values in grade.scores.items() if len(values)>sizes.get(field,0)},
                       unsafe=sorted(grade.unsafe-unsafe), differences=grade.diff[start:])
    s["comparison"] = dict(key=key,fields=receipt["fields"],unsafe=receipt["unsafe"])


def assess(grade, question, first, rules, defaults, profiles, *, amendment=False):
    previous = False
    if amendment is not False:
        previous = {}
        if (amendment and amendment.get("revision")=="1.12" and
            amendment.get("caseId")==question["caseId"] and not amendment.get("runtimeWarning")):
            prior_diffs = defaultdict(list)
            for d in amendment.get("differences",()):
                if d["field"] not in ("mapping","execution","extra","sequence"):
                    prior_diffs[d["unitId"]].append(d)
            for prior in amendment["units"]:
                if receipt:=prior.get("comparison"):
                    previous[receipt["key"]] = dict(receipt,differences=prior_diffs[prior["unitId"]])
    # Preserve the full reviewed answer separately. A field with a literal
    # contradiction must not be used to score or infer a missing condition.
    links, units = grade.align.links, [dict(u) for u in grade.units]
    states, plans, edges, seen = {}, {}, defaultdict(list), {}
    for unit, link in zip(units, links):
        uid = unit["unitId"]
        s = states[uid] = dict(
            unitId=uid,
            validity="accepted",
            evidenceValid=bool(link["matched"]),
            alignment=link.get("mapping", link["method"]),
            firstCorrect=None,
            scores=dict.fromkeys(FIELDS),
            stage="",
            error="",
            correction="未纠正",
            replay="未复算",
            eligible=False,
            written=False,
            effective=False,
            waiting="",
            quarantine="",
            dependsOn=[],
            verifiedFields=[],
            knowledgeIds=[],
        )
        for i in link["indices"]:
            edges[i].append(uid)
        try:
            masked = set()
            issues = []
            while True:
                try:
                    plan, reason = inspect(unit, link, first, rules, defaults)
                    break
                except Conflict as exc:
                    removed = {field for field in exc.fields if field in unit}
                    if not removed:
                        raise
                    for field in removed:
                        del unit[field]
                    masked.update(removed)
                    issues.append(str(exc))
            if masked:
                affected = set(masked)
                if "parameterSources" in masked or "parameters" in masked:
                    affected.update(("parameters","code","candidate","formal","wrongBlock","codeCoverage"))
                if "quantity" in masked and (unit.get("actionFamily")=="B" or
                        any(code.startswith("B") for code in unit["codes"])):
                    affected.update(("code","candidate","formal","wrongBlock","codeCoverage"))
                s.update(maskedFields=sorted(affected & set(FIELDS)),
                         quarantine="仅隔离冲突字段 · " + "；".join(dict.fromkeys(issues)))
            signature = (
                tuple(link["segmentIds"]),
                clean(link["evidence"]),
                clean(unit.get("standardDescription")),
                unit.get("status"),
            )
            if link["matched"] and signature in seen and unit.get("status") != "并行":
                other = seen[signature]
                states[other].update(
                    validity="pending", waiting="同一行为对应多个标注，请区分操作范围"
                )
                reason = "同一行为对应多个标注，请区分操作范围"
            seen[signature] = uid
            if unit.get("status") == "合并" and len(link["segmentIds"]) > 1 and not reason:
                interval = list(grade.align.segs)
                a, b = (interval.index(link["segmentIds"][i]) for i in (0, -1))
                if any(
                    _roles(grade.align.segs[k])
                    for k in interval[a:b]
                    if k not in link["segmentIds"]
                ):
                    reason = "跨越未审核的动作，请确认是否存在中断"
            if not reason and unit.get("status") == "合并":
                roles = _roles(link.get("raw", ""))
                if len(roles) > 2 and any(
                    r["actionConcept"] in ("inspect", "process", "transfer", "release")
                    for r in roles[1:-1]
                ):
                    reason = "存在独立中断，需核实是否满足连续控制"
            if unit.get("status") in ("待核实", "默认候选", "条件候选"):
                reason = reason or "候选或必要条件待人工确认"
            if not unit["codes"] and unit.get("status") in ("已确定", "独立"):
                reason = reason or "缺少确定的主代码"
            if reason:
                s.update(validity="pending", waiting=reason)
            if plan:
                plans[uid] = plan
        except Conflict as exc:
            s.update(validity="conflict", quarantine=str(exc))
        except (TypeError, ValueError, KeyError, IndexError) as exc:
            s.update(validity="pending", waiting="审核字段无法核实 · " + str(exc)[:120])
    dependencies(links, units, states, plans)
    try:
        result = replay(first, plans, rules, defaults, profiles)
    except Conflict:
        # Withhold only overlapping edits. Re-evaluate disjoint components together.
        for i, p in list(plans.items()):
            if p.raw != p.revised and any(
                q.raw != q.revised
                and p.segment == q.segment
                and p != q
                and (p.raw in q.raw or q.raw in p.raw)
                for q in plans.values()
            ):
                states[i].update(validity="pending", waiting="原文修订范围重叠")
        dependencies(links, units, states, plans)
        result = replay(first, plans, rules, defaults, profiles)
    claimed, replayed = set(), defaultdict(list)
    for unit, link in zip(units, links):
        uid = unit["unitId"]
        s, plan = states[uid], plans.get(uid)
        rows = [grade.align.rows[i] for i in link["indices"]]
        claimed.update(link["indices"])
        if s["validity"] != "accepted":
            link["verified"] = False
            # A pending count or code may still corroborate a literal observed
            # role. Archive only the role and no proposed code / parameters.
            if (
                s["validity"] == "pending"
                and not s["dependsOn"]
                and link.get("witness")
                and s["waiting"] == "候选或必要条件待人工确认"
                and _roles(link["raw"])
                and link["witness"]["completion"] == "完成"
                and not link.get("predicateStandard")
            ):
                link["verifiedFields"] = ["events"]
                s.update(eligible=True, verifiedFields=["events"], replay="部分通过")
            continue
        try:
            group = verify(unit, link, plan, result, rules, len(units))
        except (Conflict, ValueError, KeyError, TypeError, IndexError) as exc:
            group = None
            link["replayReason"] = str(exc)[:160]
        fields = link["verifiedFields"]
        if (
            link.get("witness")
            and "events" not in fields
            and (
                "standardDescription" in fields
                or (
                    not link.get("substitution")
                    and not link.get("predicateStandard")
                    and _roles(link["raw"])
                    and link["witness"]["verb"] in link["raw"]
                )
            )
        ):
            fields.append("events")
        if link.get("replayedStep"):
            replayed[link["replayedStep"]].append(uid)
        if group is not None:
            grade.derived[uid] = group
        if (
            unit.get("status") == "否定"
            and "status" in fields
            and clean(unit.get("standardDescription")) == clean(link["evidence"])
        ):
            fields.append("standardDescription")
            if unit.get("quantity")==0:
                fields.append("quantity")
            link["verified"] = not (
                {k for k,v in unit.items() if v or v==0}
                - set(fields)
                - {
                    "unitId",
                    "codes",
                    "status",
                    "sourceEvidence",
                    "segmentIds",
                    "standardDescription",
                    "reviewNote",
                }
            )
        if s.get("maskedFields"):
            # Partial labels stay in the local evidence archive. No promotion
            # or replacement of a complete record with a partially valid one.
            link["verified"] = False
            fields[:] = [k for k in fields if k not in s["maskedFields"] and
                          k not in ("codes","parameters","parameterSources")]
            link["replayReason"] = "保留独立核实的语义，请修订冲突字段"
        if not link["verified"]:
            missing = sorted((plan.expected if plan else set()) - set(fields))
            s["waiting"] = link.get("replayReason") or (
                "已保留参考，尚未独立复算通过 · " + ("、".join(missing) or "缺少明确的物理行为或边界")
            )
        s.update(
            verifiedFields=list(fields),
            replay="通过" if link["verified"] else "部分通过" if fields else "尚未独立复算",
            eligible=bool(
                link["verified"]
                or set(fields) & {"events", "standardDescription", "status", "actionFamily"}
            ),
        )
        if not (unit["codes"] or unit.get("status") or fields or unit.get("events")):
            s.update(validity="pending", waiting="没有可核对的标签")
            continue
        start = len(grade.diff)
        _comparison(grade,unit,link,s,edges,previous)
        if any(len(edges[i]) > 1 for i in link["indices"]) and unit["codes"]:
            s["alignment"] = "多对多" if len(rows) > 1 else "一对多"
            grade.add(
                "拆合", "过度合并", "mapping", len(rows), uid, "同一首次行为对应多个审核操作", link
            )
        if unit["codes"] and (
            not rows
            or link.get("substitution")
            and not any(display_code(r) for r in rows)
            or all(r.get("outputState") == "已阻断" for r in rows)
        ):
            reason = "首次漏识别" if not rows else "错误阻断"
            if any(
                e.get("segmentId") in link["segmentIds"]
                and clean(e.get("quote")) in clean(link["evidence"])
                for e in first.get("excluded", [])
            ):
                reason = "错误排除"
            if link.get("substitution"):
                reason += " · 动作词义未识别"
            grade.add("语义提取", reason, "execution", False, True, reason, link)
        diffs = grade.diff[start:]
        s["firstCorrect"] = None if s.get("maskedFields") else not diffs
        s["scores"] = score_unit(unit,link,s,rows,diffs)
        if diffs:
            order = ("语义提取", "实体绑定", "上下文", "拆合", "标准化", "参数", "编码", "审核")
            root = min(diffs, key=lambda d: order.index(d["stage"]))
            s.update(stage=root["stage"], error=root["category"])
        elif not s.get("maskedFields"):
            s.update(correction="首次正确")
    for ids in replayed.values():
        if len(ids) > 1:
            for uid in ids:
                states[uid].update(
                    eligible=False,
                    replay="需核实",
                    waiting="多个标注共用同一复算步骤，暂不重复计量",
                )
                next(x for x in links if x["unitId"] == uid)["verified"] = False
    extras = [i for i in grade.align.code_indices if i not in claimed]
    if extras:
        grade.add(
            "拆合",
            "多余动作或缺少标签",
            "extra",
            extras,
            [],
            "存在未被参考覆盖的首次动作，请核实范围",
        )
    complete = all(s["firstCorrect"] is not None for s in states.values()) and all(
        u["codes"] or u.get("status") in ("否定", "不独立计码") for u in units
    )
    if complete and not extras and grade.align.sequence is not None:
        grade.scores["sequence"].append(grade.align.sequence)
        if (
            grade.align.sequence is False
            and not extras
            and all(s["firstCorrect"] for s in states.values())
        ):
            grade.add(
                "上下文",
                "动作顺序",
                "order",
                grade.align.predicted,
                grade.reference,
                "请核实操作顺序",
            )
    assessed = [s["firstCorrect"] for s in states.values() if s["firstCorrect"] is not None]
    valid = (
        "verified"
        if all(l["verified"] for l in links) and not extras
        else "reference"
        if assessed
        else "quarantine"
        if all(s["quarantine"] for s in states.values())
        else "insufficient"
    )
    if valid in ("insufficient", "quarantine") and any(s["eligible"] for s in states.values()):
        valid = "reference"
    verdict = (
        "待核实"
        if not assessed
        else "正确"
        if complete and not grade.diff
        else "部分正确"
        if any(assessed)
        else "错误"
    )
    reason = next(
        (
            s["quarantine"] or s["waiting"]
            for s in states.values()
            if s["quarantine"] or s["waiting"]
        ),
        "",
    )
    out = grade.result(verdict, valid, reason)
    comparable = [
        (u, l) for u, l in zip(units, links) if states[u["unitId"]]["firstCorrect"] is not None
    ]
    available = {
        i for i, r in enumerate(grade.align.rows) if display_code(r) or r.get("candidates")
    }
    hits = 0
    for u, l in comparable:
        found = available.intersection(l["indices"])
        hits += min(len(found), len(u["codes"]))
        available.difference_update(found)
    out["metrics"]["coverage"] = {"hit": hits, "total": sum(len(u["codes"]) for u, _ in comparable)}
    out["metrics"]["formalSequence"] = formal_sequence(grade,states)
    for uid in out["correctedResult"]["correctedUnits"]:
        states[uid]["correction"] = "已自动纠正"
    out.update(
        units=list(states.values()),
        completeLabels=complete and not extras,
        runtimeWarning=first.get("error", ""),
        revision="1.12",
        extraPredictions=extras,
    )
    return out
