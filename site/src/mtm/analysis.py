"""One workflow extraction, with at most one unresolved coding-impact review."""

from collections import Counter
from copy import deepcopy
from time import perf_counter
import re

from .knowledge import retrieve
from .progress import current, stage
from .scope import state
from .grounding import predicate_spans
from .llm import ModelError, infer, is_small
from .patches import build_targets, apply
from .prompt import focused_context
from .sequence import Sequence, windows, resolve, observed, refers
from .semantic import CONTROL, BODY, WAIT, CHECK


def ms(start):
    return round((perf_counter() - start) * 1000)


def inspect_group(batch, units, prior, evidence=None):
    """Observable event checks plus scoped cross-event or proposal constraints."""
    from .fact_audit import check_batch, bind
    from .ledger import can_continue, adjacent_reference

    errors = check_batch(batch, units, evidence)
    snapshots = {}
    seq = prior.audit_copy()
    for seg in batch:
        sid, src = seg["id"], seg["text"]
        snapshots[sid] = seq.enter(seg)
        group = [u for u in units if u["segmentId"] == sid]
        for index, u in enumerate(group):
            q = u["quote"]
            if not q.strip() or q not in src or not predicate_spans(u):
                continue

            def report(field, message, sid=sid, index=index, q=q, u=u):
                issues = errors.setdefault(sid, [])
                if not any(e["field"] == field and e["index"] == index for e in issues):
                    issues.append(
                        dict(
                            index=index,
                            field=field,
                            quote=q,
                            verb=u["verb"],
                            issue=message,
                        )
                    )

            if src.count(q) > 1 and u.get("offset") is None:
                report("quote", "需能唯一定位的原文分句")
            if state(q) != "完成" or u["completion"] != "完成":
                continue
            ctx = seq.state
            m = u.get("motion") or {}
            obj = u["object"]
            ob, _ = resolve(
                ctx,
                obj,
                u["hand"] or seg.get("hand", ""),
                m.get("reference", ""),
                m.get("antecedentId", ""),
                u["origin"],
            )
            if refers(obj) and not (m.get("reference") and m["reference"] in src):
                if not ob or m.get("reference") not in ob["names"]:
                    report("reference", "核对指代对象及控制手，找不到唯一证据则不修正")
            if u["relation"] == "合并前项":
                hits = bind(u, evidence.by_id[sid]) if evidence else []
                grounded = False
                if len(hits)==1 and (at:=hits[0]["order"])>0:
                    event=hits[0]
                    prior_event=evidence.events[at-1]
                    if adjacent_reference(evidence,event,m.get("reference")) is prior_event:
                        event=dict(event,objectId=prior_event["objectId"])
                    grounded = can_continue(prior_event,event) and (
                        not obj or refers(obj) or obj in (event["object"],prior_event["object"],
                            event["objectName"],prior_event["objectName"]))
                # State summaries lack the projected family of a compact
                # proposal. A pair of adjacent literal spans can prove the
                # continuation, but cannot override an independent target.
                if (m.get("independentGoal") or m.get("newTarget") or m.get("interrupted")
                        or (not grounded and (ctx["interrupted"]
                            or (ctx["pending"] and obj and not refers(obj) and not ob)
                            or (not ctx["recent"] and not index)))):
                    report("relation", "合并缺少连续前项或存在独立目的、操作中断")
            if (
                u["relation"] == "同时"
                and len(group) == 1
                and not any(k in src for k in ("同时", "一边"))
            ):
                report("relation", "需核对并行动作及不同控制手的证据")
            if u["standard"] and (
                state(u["standard"]) != state(q)
                or set(re.findall(r"\d+(?:\.\d+)?", u["standard"]))
                - set(re.findall(r"\d+(?:\.\d+)?", src))
                or any(
                    re.search(k, u["standard"]) and not re.search(k, src)
                    for k in (CHECK, WAIT, BODY, CONTROL)
                )
            ):
                report(
                    "standard", "标准描述改变原文状态、数值或目的，请删除无依据的描述"
                )
            obs = observed(u, seg)
            if obs and not any(
                e["index"] == index
                and e["field"] in ("object", "verb", "completion", "quote", "effect")
                for e in errors.get(sid, ())
            ):
                seq.advance(obs)
    return {sid: group for sid, group in errors.items() if group}, snapshots


def patch_request(targets, units, snapshots):
    affected = list(dict.fromkeys(t["segmentId"] for t in targets.values()))
    first = []
    for sid in affected:
        for index, u in enumerate(x for x in units if x["segmentId"] == sid):
            row = {
                k: u[k]
                for k in (
                    "segmentId",
                    "quote",
                    "verb",
                    "object",
                    "origin",
                    "target",
                    "tool",
                    "hand",
                    "family",
                    "relation",
                    "goal",
                    "completion",
                )
                if u[k]
            }
            m = u.get("motion") or {}
            row.update(
                index=index,
                effect=m.get("effect", ""),
                reference=m.get("reference", ""),
            )
            if any(
                t["field"] == "standard" and t["segmentId"] == sid
                for t in targets.values()
            ):
                row["standard"] = u["standard"]
            first.append(row)
    return dict(
        targets=targets,
        first=first,
        context={
            sid: focused_context(snapshots[sid], True)["objects"] for sid in affected
        },
    )


def material_issues(issues, ledger, local):
    """Only an unresolved coding decision can justify a second model call."""
    pending = set(local.get("unmapped", ()))
    undecided = {
        sid
        for r in local.get("rows", [])
        if not r.get("actionFamily")
        or (
            r.get("reviewLevel") == "已阻断"
            and any(
                x.get("status") in ("类别冲突", "需要人工审核")
                for x in r["audit"]["issues"]
            )
        )
        for sid in r["input"]["segmentIds"]
    }
    result = {}
    for sid, group in issues.items():
        for item in group:
            # An explicit local predicate absent in the AI text is a coverage
            # metric. Its existence alone is not a reason to bill another call.
            if item["field"] not in (
                "reference",
                "relation",
                "object",
                "event",
                "verb",
                "effect",
                "family",
            ):
                continue
            events = [
                e
                for e in ledger.by_id[sid]
                if e["executionStatus"] == "完成"
                and e["standalone"]
                and (item["verb"] == e["originalVerb"] or item["quote"] in e["quote"])
            ]
            if not events:
                continue
            if sid not in undecided and not any(
                e["eventId"] in pending or e["evidenceStatus"] == "指代待核实"
                for e in events
            ):
                continue
            result.setdefault(sid, []).append(item)
    return result


async def analyze(
    segments,
    rules,
    conf,
    key,
    defaults,
    mode,
    profiles=(),
    examples=(),
    *,
    all_segments=None,
    local=None,
):
    start = perf_counter()
    usage = Counter()
    batches = []
    seq = Sequence()
    small = is_small(conf)
    embedded = conf.protocol == "embedded"
    run = current()
    failed = set()
    checked = set()
    gaps = {}

    async def request(batch, future, context, log, review=None, focus=()):
        with stage("retrieval", announce=False):
            facts, selected, cases, knowledge = retrieve(
                batch,
                rules,
                context,
                profiles,
                examples if not review else (),
                small,
                focus,
                model=conf.model,
            )
        log.update(
            ids=[x["id"] for x in batch],
            success=False,
            model=conf.model,
            error="",
            rules=facts,
            inputMode=mode,
            defaults=defaults,
            output=[],
            context=context,
            notes=[],
            profiles=selected,
            examples=cases,
            industrial=knowledge.get("industrialEvidence", []),
        )
        t = perf_counter()
        try:
            if embedded:
                from .embedded import infer_local

                result = await infer_local(
                    conf, batch, knowledge, context, selected, future, mode, log, local=local, gaps=gaps
                )
            else:
                result = await infer(
                    conf,
                    key,
                    batch,
                    knowledge,
                    context,
                    selected,
                    future,
                    defaults,
                    rules["版本"],
                    mode,
                    review,
                    log=log,
                )
            output, tokens, notes, model, original = result
            usage.update(tokens)
            if review:
                log.update(
                    model=model,
                    original=original,
                    notes=notes,
                    success=True,
                    status="收到局部复核",
                    usage=tokens,
                )
                return output
            # An abbreviated quote may omit a grounded argument. Enlarge only
            # to a unique same-clause span, never across state or hand changes.
            for u in output:
                # Re-anchor by a unique exact quote before deciding to ask for review.
                cited = [
                    s
                    for s in batch
                    if u["quote"].strip() and u["quote"].strip() in s["text"]
                ]
                if len(cited) == 1 and cited[0]["id"] != u["segmentId"]:
                    u["segmentId"] = cited[0]["id"]
                    notes.append("按唯一原文证据恢复片段号 " + u["segmentId"])
                if len(cited) == 1:
                    fragment = u["quote"].strip()
                    if cited[0]["text"].count(fragment) == 1:
                        u["offset"] = cited[0]["text"].index(fragment)
                raw = next((s["text"] for s in batch if s["id"] == u["segmentId"]), "")
                q = u["quote"]
                if (
                    not q
                    or not u["verb"]
                    or not u["object"]
                    or (u["verb"] in q and u["object"] in q)
                ):
                    continue
                options = [
                    c
                    for c in re.split("[，,。；;！？]", raw)
                    if q in c
                    and u["verb"] in c
                    and u["object"] in c
                    and state(c) == "完成"
                    and len(c) <= 96
                    and len(set(re.findall("左手|右手", c))) < 2
                ]
                if (
                    len(options) == 1
                    and raw.count(u["verb"]) == 1
                    and raw.count(u["object"]) == 1
                ):
                    u["quote"] = options[0]
                    notes.append(
                        u["segmentId"]
                        + " 按唯一同句动作和对象扩展短引文，原始引文已保留"
                    )
            log.update(
                model=model,
                output=output,
                original=original,
                notes=notes,
                success=True,
                status="AI 分析成功",
                usage=tokens,
            )
        except ModelError as err:
            log.update(error=str(err), status=err.status)
            if run:
                run.cancelled |= err.status == "已取消"
                run.send("review" if review else "model", error=str(err))
        finally:
            log["elapsedMs"] = ms(t)
            log["retrieval"] = dict(
                boundaries=knowledge.get("boundaries", []),
                caseStatus=knowledge.get("caseStatus", ""),
                sent=bool(log.get("called")),
            )

    requested = {s["id"] for s in segments}
    sequence = all_segments or segments
    plan = []
    if embedded:
        from .embedded import plan_tokens,plan_batches,progress,Dependencies

        run.modelTotal = len(segments)
        run.send("model", "准备内置推理")
        lengths = await plan_tokens(conf, segments)
        deps = Dependencies(sequence,local)
        plan,gaps = plan_batches(sequence,requested,lengths,deps)
    else:
        pending = []
        for seg in sequence:
            if seg["id"] in requested:
                pending.append(seg)
            else:
                plan.extend(windows(pending, small))
                pending = []
                plan.append(([seg], None))
        plan.extend(windows(pending, small))
    if run:
        run.batchTotal = sum(future is not None for _, future in plan)
        run.batchDone = 0
    reviewed = False
    position = {s["id"]: i for i, s in enumerate(sequence)}
    for batch, future in plan:
        if future is None:
            seq.retain_physical(batch, [])
            continue
        if run and await run.checkpoint():
            break
        ids = tuple(s["id"] for s in batch)
        log = dict(
            windowReason="同一工序完整分析"
            if len(plan) == 1
            else "工站或步骤组边界、长输入预算或指定重试范围"
        )
        batches.append(log)
        ctx = seq.enter(batch[0])
        pos = position[batch[0]["id"]]
        after = position[batch[-1]["id"]]+1
        physical = sequence[pos:after] if embedded else batch
        if embedded:
            ctx["previousText"], future = deps.surrounding(sequence,pos,after)
        else:
            ctx["previousText"] = [
                (s["id"], s["text"][:110])
                for s in sequence[max(0, pos - 2) : pos]
                if s.get("station") == batch[0].get("station")
                and s.get("groupId") == batch[0].get("groupId")
            ]
        # CPU evidence extraction can run while the provider is waiting.
        # Never schedule the next model window until this one commits its state.
        import asyncio
        from .ledger import Ledger

        pending_request = asyncio.create_task(request(batch, future, ctx, log))
        try:
            await asyncio.sleep(0)
            evidence = Ledger(physical)
            await pending_request
        finally:
            if not pending_request.done():
                pending_request.cancel()
        if not log["success"]:
            failed.update(ids)
            seq.retain_physical(physical, [])
            if embedded and not run.cancelled:
                progress(log, checked|failed, len(requested), failed)
            if run and not run.cancelled:
                run.batchDone += 1
            if log["status"] != "模型输出格式错误" and not (
                embedded and log.get("runtime") and not log.get("called") and not run.cancelled
            ):
                break
            continue
        failed.update(log.get("invalidIds", ()))
        initial = log["output"]
        log["firstOutput"] = deepcopy(initial)
        with stage("validation", "核对动作级证据与物理约束"):
            issues, snapshots = inspect_group(physical, initial, seq, evidence)
            # Interleaves are authoritative local observations, never missing
            # predictions. Retain their effect on custody but not on scoring.
            if len(physical)!=len(batch):
                issues = {sid:v for sid,v in issues.items() if sid in ids}
        if embedded:
            # A well-formed reply is not completion if a real, independently
            # identified event is absent. Contradictory predictions remain
            # review findings and are not treated as transport failures.
            failed.update(sid for sid,events in issues.items()
                          if any(e["field"]=="event" for e in events))
        checked.update(ids)
        if run:
            run.examined = len(checked)
            run.actions = sum(
                getattr(run, "actionCounts", {}).get(sid, 0) for sid in checked
            )
            run.send("validation", "已核验首轮证据")
        stop = False
        substantive = material_issues(issues, evidence, local or {})
        targets = (
            {}
            if reviewed or embedded
            else build_targets(substantive, 3 if small else 6)
        )
        log["reviewReason"] = (
            "有影响编码的未决事件"
            if targets
            else "内置模型单轮分析，未决项交人工核实"
            if embedded
            else "已用完一次局部复核"
            if substantive
            else "其余差异可在本地核实或需现场参数"
        )
        log["checkedIssues"] = sum(map(len, issues.values()))
        # Never retry a generative request automatically. A review is one bounded delta.
        if targets and not (run and await run.checkpoint()):
            reviewed = True
            affected = {t["segmentId"] for t in targets.values()}
            subset = [s for s in batch if s["id"] in affected]
            prompt = patch_request(targets, initial, snapshots)
            review = log["review"] = dict(
                issues={
                    sid: [e["issue"] for e in group]
                    for sid, group in issues.items()
                    if sid in affected
                },
                targets=targets,
                acceptedIds=[],
                patchAudit=[],
            )
            patches = await request(
                subset,
                "",
                snapshots[subset[0]["id"]],
                review,
                prompt,
                [
                    u["family"]
                    for u in initial
                    if u["segmentId"] in affected and u["family"]
                ],
            )
            if review["success"]:
                with stage("validation", "逐项验证修正目标及原有事实"):
                    updated, audit = apply(
                        batch,
                        initial,
                        targets,
                        patches,
                        snapshots,
                        lambda items, batch=batch, evidence=evidence: inspect_group(
                            batch, items, seq, evidence
                        )[0],
                    )
                    accepted = list(
                        dict.fromkeys(e["segmentId"] for e in audit if e["accepted"])
                    )
                    review.update(
                        patchAudit=audit,
                        acceptedIds=accepted,
                        output=[u for u in updated if u["segmentId"] in accepted],
                        status="已采纳部分修正"
                        if accepted
                        else "未通过复核，保留首轮事实",
                    )
                    if accepted:
                        log["output"] = updated
                        issues, _ = inspect_group(batch, updated, seq, evidence)
                    log["notes"].extend(review["notes"])
            else:
                log["notes"].append("复核未完成，保留首轮并转人工：" + review["error"])
                stop = review["status"] != "模型输出格式错误"
        elif targets:
            failed.update(issues)
            log["notes"].append("复核已取消，保留首轮并待人工核对")
        log["unresolved"] = issues
        for sid, group in issues.items():
            log["notes"].append(
                sid + " 待核实：" + "、".join(dict.fromkeys(e["issue"] for e in group))
            )
            units = [u for u in log["output"] if u["segmentId"] == sid]
            for e in group:
                # Detached omissions cannot invalidate other events, nor a verified field.
                if 0 <= e["index"] < len(units):
                    units[e["index"]]["reviewFlags"].append(e["issue"])
        for s in batch:
            if not any(
                u["segmentId"] == s["id"]
                and u["quote"].strip()
                and u["quote"] in s["text"]
                and predicate_spans(u)
                for u in log["output"]
            ):
                failed.add(s["id"])
        seq.retain_physical(physical, log["output"])
        if embedded:
            progress(log, checked|failed, len(requested), failed)
        if run and not run.cancelled:
            run.batchDone += 1
            run.send("validation", "本批动作证据核对结束")
        if stop:
            break
    failed.update(requested - checked)
    success = any(b["success"] for b in batches)
    status = (
        "AI 分析成功"
        if batches and not failed and all(b["success"] and not b["notes"] for b in batches)
        else "AI 分析部分成功"
        if success
        else batches[-1]["status"]
        if batches
        else "已取消"
    )
    reviews = sum(bool(b.get("review", {}).get("called")) for b in batches)
    diagnostics = dict(
        mode="ai",
        inputMode=mode,
        status=status,
        success=success,
        fallback=False,
        model="、".join(dict.fromkeys(b["model"] for b in batches if b["success"]))
        or conf.model,
        protocol=conf.protocol,
        elapsedMs=ms(start),
        batches=batches,
        reviewCount=reviews,
        callCount=reviews + sum(b.get("attempts",int(bool(b.get("called")))) for b in batches),
        failedIds=[s["id"] for s in segments if s["id"] in failed],
        checkedIds=[s["id"] for s in segments if s["id"] in checked],
        profile="compact" if small else "full",
    )
    return diagnostics, dict(usage)
