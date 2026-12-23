"""Ground model decisions in source spans, then assemble professional action units.
No local action parser, matching of local rows or copying of model-provided codes here.
"""

import re
from .models import Action, Unit
from .grounding import align_role, predicate_spans, recommend, statement_ok
from .language import standardize
from .semantic_facts import apply_facts, number, NUM, review
from .semantic import (
    HAND,
    CONTROL,
    PICK,
    PLACE,
    PRESS,
    CHECK,
    WALK,
    BEND,
    SIT,
    BODY,
    WAIT,
    Z,
    REPOSITION,
)
from .scope import scope, state
from .physical import infer as physical_infer
from .sequence import (
    Sequence,
    identity,
    same_item,
    observed,
    resolve,
    refers,
    control_event,
)
from .events import aligned, same_event
from .policy import policy, contains
from .professional import evidence_text


def clean(x):
    x = x.strip(" ，。；、")
    return (
        ""
        if x.lower()
        in (
            "无",
            "未知",
            "不明",
            "未提供",
            "未提及",
            "不确定",
            "null",
            "none",
            "n/a",
            "-",
            "未说明",
            "无信息",
            "未知信息",
        )
        else x
    )


def distinct(xs):
    return list(dict.fromkeys(x for x in xs if x))


def locate(segments, diagnostics):
    _, excluded = scope(segments)
    by_id = {s["id"]: s for s in segments}
    order = {s["id"]: i for i, s in enumerate(segments)}
    from .fact_audit import bind
    from .ledger import Ledger

    evidence = Ledger(segments)
    found = []
    covered = set()
    intervals = {}
    for batch in diagnostics["batches"]:
        if not batch["success"]:
            continue
        for record in batch["output"]:
            sid, q = record["segmentId"], record["quote"].strip()
            if not q or sid not in batch["ids"] or q not in by_id[sid]["text"]:
                matches = [k for k in batch["ids"] if q and q in by_id[k]["text"]]
                if len(matches) != 1:
                    batch["notes"].append("引用无法逐字定位，未采纳该项")
                    continue
                sid = matches[0]
                batch["notes"].append("按唯一逐字原句修复片段编号 " + sid)
            raw = by_id[sid]["text"]
            u = {**record, "segmentId": sid, "quote": q}
            if any(
                r is not record
                and r["segmentId"] == sid
                and r["quote"]
                and (r["quote"] in q or q in r["quote"])
                for r in batch["output"]
            ):
                q = aligned(u, raw)
            hits = bind(u, evidence.by_id[sid])
            if len(hits) == 1:
                anchor = hits[0]["actionEvidence"]
                if anchor["quote"] in q and u["verb"] in anchor["quote"]:
                    q = anchor["quote"]
                    u.update(quote=q, offset=anchor["start"])
            prior = intervals.setdefault(sid, [])
            possible = [m.start() for m in re.finditer(re.escape(q), raw)]
            if len(possible) > 1 and u.get("offset") not in possible:
                batch["notes"].append(sid + " 证据重复，无法唯一定位，转局部核对")
                continue
            if not possible:
                batch["notes"].append(sid + " 证据无法定位")
                continue
            start = u.get("offset") if u.get("offset") in possible else possible[0]
            end = start + len(q)
            u.update(quote=q, offset=start)
            u = align_role(u)
            if any(same_event(v, u) for v in prior):
                batch["notes"].append(sid + " 同一操作证据重复，仅保留一个计时单元")
                continue
            covered.add(sid)
            pre = control_event(u) and observed(u, by_id[sid])
            blocked = [
                x
                for x in excluded
                if x["segmentId"] == sid
                and x["start"] <= start
                and x["end"] >= start + len(q.rstrip("。；，"))
            ]
            if blocked and (not pre or any(x["completion"] != "伴随" for x in blocked)):
                continue
            prior.append(u)
            if pre or (u["relation"] == "附带" and not u["family"]):
                if not blocked:
                    excluded.append(
                        dict(
                            segmentId=sid,
                            start=start,
                            end=end,
                            quote=q,
                            completion="伴随",
                            negated=False,
                            reason="仅更新对象控制状态，不独立计时"
                            if pre
                            else "模型建议附带，不独立计时，请复核目的",
                            ruleIds=["N02"],
                            eligible=False,
                            stateOnly=bool(pre),
                        )
                    )
                if not pre:
                    continue
            found.append((order[sid], start, u))
    grouped = {}
    for i, _, u in sorted(found, key=lambda item: item[:2]):
        grouped.setdefault(i, []).append(u)
    rows = []
    for i, s in enumerate(segments):
        sid = s["id"]
        if sid not in covered and not any(
            x["segmentId"] == sid
            and not s["text"][x["end"] :].strip("。 ，")
            and not s["text"][: x["start"]].strip("。 ，")
            for x in excluded
        ):
            rows.append((s, None))
            d = next(
                (b for b in diagnostics["batches"] if sid in b["ids"]),
                diagnostics["batches"][-1],
            )
            d["notes"].append(sid + " 未获得有效动作，保留原文待判定")
        group = grouped.get(i, [])
        active = [v for v in group if not control_event(v)]
        hands = {
            v["hand"]
            for v in active
            if v["hand"] in ("右手", "左手") and v["hand"] in s["text"]
        }
        if len(hands) == 2 and (
            any(u["relation"] == "同时" for u in active) or "同时" in s["text"]
        ):
            for v in active:
                if v["hand"] in hands:
                    v["relation"] = "同时"
        elif len(active) == 1 and len(group) > 1 and active[0]["relation"] == "同时":
            active[0]["relation"] = "独立"
        rows.extend((s, u) for u in group)
    for batch in diagnostics["batches"]:
        if batch["success"] and batch["notes"]:
            batch["status"] = "AI 分析部分成功"
    if any(b["notes"] for b in diagnostics["batches"]):
        diagnostics["status"] = "AI 分析部分成功"
    return rows, excluded


def type_evidence(a, q, kind, rules):
    f = a["actionFamily"]
    cfg = policy(rules)

    def assign(t):
        a["parameters"]["类型"] = t

    if f == "B":
        if contains(q, cfg["B01"]["组合信号"]):
            assign("组合")
        elif contains(q, cfg["B01"]["直接信号"]):
            assign("单一")
    if f == "VA":
        if re.search(CHECK, q) or re.search("判定|合格|辨认|核对|读数", q):
            assign("独立视力控制")
        else:
            review(a, "需要独立判断或读取的证据")
    if f == "Z":
        matches = [k for k, v in cfg["Z01"].items() if contains(q, v)]
        if len(matches) == 1:
            assign(matches[0])
        elif len(matches) > 1:
            review(a, "Z01 周期类型证据冲突")
        elif re.search("单向|单次|一个动作|单一动作|单转|一下|锤击|敲击|敲打", q):
            assign("一个动作")
        # A model-supplied Z subtype without evidence is a condition, not a default.
        if re.search("书写|写下|写入", q):
            a["ruleHints"].append("Z02")
            a["frequency"] = 2
            assign("动作次序")
            count = re.search(rf"({NUM})(?:个)?(?:字符|字母|位|字)", q)
            if count:
                a["quantity"] = number(count[1])
            else:
                review(a, "请确认逐字书写的字符数")
    if f == "K":
        if re.search("弯腰|下蹲|蹲下|跪下", q):
            assign(BEND)
            if "双膝" in q:
                a["quantity"] = 2
        elif re.search("坐下|站起", q):
            assign(SIT)
        elif re.search("走|步行|台阶|梯子|转身", q):
            assign(WALK)
            m = re.search(rf"({NUM})\s*(米|m(?![a-z])|级|步)", q, re.I)
            if m and (m[2] not in ("级", "步") or re.search("台阶|梯子", q)):
                a["quantity"] = number(m[1])
            elif (
                re.search("转身", q)
                and (ang := re.search(rf"({NUM})\s*(?:°|度)", q))
                and number(ang[1]) > 90
            ):
                a["quantity"] = 1
            else:
                a["quantity"] = None
    return a


def unit_action(seg, u, ctx, rules, mode="工序动作描述"):
    sid = seg["id"]
    if not u:
        return Action(
            **{k: seg[k] for k in ("station", "groupId", "stepId", "hand")},
            segmentIds=[sid],
            sourceText=seg["text"],
            fragments=[(sid, seg["text"])],
            inputMode=mode,
            analysisSource="AI 未定位 · 原文待判定",
            evidence="uncertain",
            issue="模型未提供可核实的动作",
        ).facts()
    q = u["quote"]
    raw = seg["text"]
    f, explanation = recommend(u, rules, ctx)
    proposal = u.get("proposal") or {}
    instrument = (proposal.get("semanticAnalysis") or {}).get("tool", "")
    tool_envelope = "，".join(e["quote"] for e in proposal.get("evidence", []))
    if (
        u["family"] == "H"
        and instrument
        and instrument in tool_envelope
        and re.search(PICK, tool_envelope)
        and re.search("放回|归位|归还|放还", tool_envelope)
    ):
        f, explanation = "H", ""
    motion = u.get("motion") or {}
    physical = physical_infer(q, allow_reference=True)
    # A compound goal can be under-specified by an acquisition predicate. Only
    # bind the terminal role when the grounded quote and stated purpose agree.
    terminal = None
    if (
        not physical
        and u["object"]
        and u["object"] in q
        and u["verb"] in q
        and u["verb"]
    ):
        clauses = re.split(r"[，,；;。]", q.strip("。"))
        if len(clauses) == 2 and u["object"] in clauses[0] and u["verb"] in clauses[0]:
            result = physical_infer(clauses[1], allow_reference=True)
            if (
                result
                and refers(result["object"])
                and result["verb"] in u["goal"]
                and not re.search(HAND, clauses[1])
            ):
                terminal = result["verb"]
                physical = {**result, "object": u["object"]}
                if f != result["family"] and not re.search(PICK, clauses[0]):
                    explanation = (
                        f"AI 首选 {f or '未定'}，按持物后的实际结果暂判 "
                        + result["family"]
                        + "，请核实是否有新取物或独立执行"
                    )
                    f = result["family"]
    # A grounded proposal survives unless there is a specific incompatibility.
    effect = motion.get("effect")
    ambiguous_control = bool(
        physical and f == "A" and physical["family"] == "P" and not re.search(PICK, q)
    )
    supported = {
        "A": {"取得控制", "改变位置"},
        "P": {"改变位置", "改变姿态"},
        "Z": {"连接或固定", "改变形态"},
        "B": {"操纵控制件"},
        "VA": {"独立视觉判断"},
        "K": {"身体动作"},
        "H": {"使用工具"},
        "PROC": {"设备过程"},
    }
    if (
        physical
        and physical["family"] != f
        and not (f == "H" and instrument in tool_envelope and instrument)
    ):
        if (
            not f
            or effect not in supported.get(f, set())
            or (f == "B" and not re.search(CONTROL, q))
        ):
            explanation = (
                f"AI 首选 {f or '未定'}，与原文操作结果不符，按 {physical['family']} 暂判。"
                + physical["reason"]
            )
            f = physical["family"]
        else:
            physical = None
    if (
        f == "A"
        and effect == "改变位置"
        and re.search(PLACE + "|" + REPOSITION, u["verb"])
        and not re.search(PICK, q)
        and predicate_spans(u)
    ):
        explanation = (
            "AI 首选 A，原文只说明位置变化。若前序取物连续则合并，否则按已持有的 P 核实"
        )
        f = "P"
    if not f and predicate_spans(u) and u["object"] and u["object"] in q:
        options = (u.get("proposal") or {}).get("alternativeCandidates", [])
        viable = {
            o["family"]
            for o in options
            if o["family"] in ("A", "P", "Z") and o["condition"] and o["reason"]
        }
        if len(viable) == 1:
            f = viable.pop()
            explanation = (
                "AI 未确定首选，基于原文动作、对象和备选成立条件暂按 " + f + " 复核"
            )
    start = u.get("offset")
    if start is None:
        start = raw.index(q)
    if start < 0 or raw[start : start + len(q)] != q:
        raise ValueError("动作引用与原文位置不一致")
    h = re.search(HAND, q)
    hand = (
        u["hand"]
        if u["hand"] and u["hand"] in q
        else h[0]
        if h
        else seg.get("hand", "")
    )
    obs = dict(
        segmentId=sid,
        quote=q,
        start=start,
        end=start + len(q),
        completion=u["completion"],
        relation=u["relation"],
        direction="",
        count="",
        distance="",
        rejected=[],
    )
    notes = [explanation] if explanation else []
    if u.get("modelVerb"):
        notes.append(
            (
                "模型未给出动作词"
                if u["modelVerb"] == "缺失"
                else "模型归纳为「" + u["modelVerb"] + "」"
            )
            + "，按已定位的对象与物理变化对应原文「"
            + u["verb"]
            + "」，请核实"
        )
    notes.extend("复核仍需人工判断 · " + x for x in u.get("reviewFlags", []))
    if motion.get("uncertainty"):
        notes.append(
            "待核对 · "
            + motion["uncertainty"]
            + ("（影响" + motion["impact"] + "）" if motion.get("impact") else "")
        )
    if u.get("revised"):
        notes.append("采用了模型二次核对结果，请对照首轮建议")
    for key in ("verb", "object", "hand", "actor", "origin", "target", "tool"):
        val = clean(u[key])
        if val and val not in q and not (key == "hand" and val == hand):
            obs["rejected"].append(key)
            val = ""
        obs[key] = val
    if "verb" in obs["rejected"] and (spans := predicate_spans(u)):
        obs["rejected"].remove("verb")
        obs["verb"] = u["verb"]
        notes.append(
            "复合动作词已按原文次序分段核对 · " + "、".join(q[i:j] for i, j in spans)
        )
    if physical and f == physical["family"]:
        # Recover only actual text from the same quote, never inferred material names.
        for role in ("verb", "object", "origin", "target"):
            value = physical.get(role, "")
            if value and (not obs[role] or obs[role] in value):
                obs[role] = value
        if physical["reason"] not in explanation:
            notes.append(physical["reason"])
    if terminal and physical and f == physical["family"]:
        obs["verb"] = terminal
        if obs["target"] == terminal:
            obs["target"] = ""
    obj = obs["object"]
    explicit_reference = motion.get("reference", "")
    if (
        obj
        and not refers(obj)
        and explicit_reference
        and obj != explicit_reference
        and explicit_reference.startswith(obj)
        and explicit_reference in q
        and q.count(obj) == 1
        and u["verb"] in q
        and q.index(u["verb"]) < q.index(obj)
    ):
        obj = explicit_reference
        notes.append("按同一原文区间的完整指代保留对象名称，请核实作用部位")
    if not obj and f not in ("K", "PROC"):
        obj = next(
            (
                m.group(0)
                for m in re.finditer("该零件|上述部件|该件|该工件|其|它|之", q)
                if refers(m.group(0))
            ),
            "",
        )
    # Never promote a free reference or an out-of-quote label into an omitted patient.
    ob, link = (
        resolve(
            ctx,
            obj,
            hand,
            motion.get("reference", ""),
            motion.get("antecedentId", ""),
            obs["origin"],
            f == "A",
        )
        if obj
        else (None, "")
    )
    if ob and obj and not refers(obj) and obj not in ob["names"]:
        notes.append(link + "，保留原文对象名称")
    if ob and (refers(obj) or not obj):
        obj = ob["names"][0]
        notes.append(link + "，暂按「" + obj + "」处理")
        if not hand and len(ob["hands"]) == 1 and ob["hands"][0] != "未指明":
            hand = ob["hands"][0]
            notes.append("同一对象推断手别为" + hand)
    elif not ob and (refers(obj) or link):
        # A locally named antecedent can be used without promoting a free model guess.
        antecedent = motion.get("reference", "")
        if (
            antecedent
            and antecedent in q
            and q.find(antecedent) < q.find(obj)
            and not refers(antecedent)
        ):
            obj = antecedent
            link = "同句先行对象与操作顺序吻合"
        else:
            link = link or "缺少唯一先行对象"
        notes.append(link + "，请确认对象")
    verb = obs["verb"]
    target = obs["target"]
    origin = obs["origin"]
    # A place explicitly governed by 从/由 is a source unless the same location is revisited.
    if (
        target
        and re.search("(?:从|由)" + re.escape(target), q)
        and not re.search("(?:至|到|入|于|向|往|进)" + re.escape(target), q)
    ):
        if not origin:
            origin = target
        target = ""
        notes.append("模型目标受来源介词限定，改记为起点，未补写去向")
    if origin and origin == target:
        # Resolve a duplicated role only when the original direction marker is explicit.
        if re.search("(?:至|到|入|于|向|往|进)" + re.escape(target), q):
            origin = ""
        else:
            target = ""
    if f in ("A", "P") and obj and obj in q:
        from .roles import patient

        obj = patient(obj) or obj
    if f == "K" and obj == target and target and target in q and re.search(BODY, q):
        obj = ""
        notes.append("身体位移保留原文目的地，移除重复对象")
    if target and target in obj and q.count(target) == 1:
        target = ""
        notes.append("对象名称的一部分不能单独证明放置目标，已移除该推断")
    if target and (
        target == verb
        or (target in u["goal"] and target == u["goal"] and not re.search(PLACE, q))
    ):
        notes.append("模型的操作目的不能证明位移目标，按去向未知处理")
        target = ""
    if target and re.fullmatch("位置|方向|姿态|方位|朝向|角度", target):
        notes.append("调整属性不作为目标地点")
        target = ""
    if target == obj:
        target = ""
    if origin == obj:
        origin = ""
    if physical and physical["family"] == f:
        target = target or physical["target"]
        origin = physical["origin"] or origin
    if f in ("A", "P") and obj and obj in q and verb and verb in q:
        # Resolve only the argument slot adjacent to this grounded model predicate.
        # Never infer a place from an object name or a number.
        if f == "A" and not origin:
            lead = q.partition(verb)[0]
            place = re.search(
                r"(?:从|由)([^，。；、（）()\d]{1,35}?)(?:中|内|里)?$", lead
            )
            if place and place[1] != obj:
                origin = place[1]
        if not target:
            direction = re.search(
                rf"(?:{PLACE})(?:至|到|在|于)?([^。，；、（）()\d]+)", q
            )
            if direction:
                location = re.split("随后|然后|并且|再将|并", direction[1])[0].strip()
                if (
                    location
                    and obj not in location
                    and location != origin
                    and not re.search(PICK + "|" + CHECK + "|" + PRESS, location)
                ):
                    target = location
    if f == "K" and re.fullmatch("走|步行|走动|走到|走回|走向", verb):
        verb = "行走"
    a = Action(
        station=seg["station"],
        groupId=seg["groupId"],
        stepId=seg["stepId"],
        segmentIds=[sid],
        sourceText=raw,
        fragments=[(sid, q)],
        inputMode=mode,
        analysisSource="AI 语义 · 原文定位" + (" · 物理行为复核" if physical else ""),
        method=verb
        if f == "P" and not target and (physical or effect == "改变姿态")
        else "",
        objectId=ob["id"]
        if ob
        else (
            f"{sid}:{ctx['step'] + 1}" if obj and not refers(obj) and not link else ""
        ),
        linkBasis=link or ("原文直接指明" if obj else ""),
        observations=[obs],
        aiUnits=[u],
        actionFamily=f,
        object=obj,
        verb=verb,
        actor=obs["actor"],
        hand=hand,
        origin=origin,
        target=target,
        tool=obs["tool"],
        ruleHints=distinct(re.findall(r"[A-Z]\d\d", u["rules"])),
        assumptions=notes,
    ).facts()
    # Completion and parameter certainty are different questions. Only a positively
    # phrased operation may override a model's missing completion in instruction mode.
    if state(q) != "完成":
        a["evidence"] = "uncertain"
        review(a, "原文未证实动作实际完成")
    elif u["completion"] != "完成" and mode == "工序动作描述" and verb:
        a["assumptions"].append(
            "原文为肯定工序，模型标为" + u["completion"] + "，暂按执行理解，请核实"
        )
    if u.get("proposal"):
        primary = u["proposal"]["recommendedCandidate"]
        if primary["confidence"] in ("LOW", "UNKNOWN"):
            a["assumptions"].append("模型对动作解释把握较低，请核对原文和适用条件")
        if clean(primary["condition"]) and primary["family"] == f:
            a["assumptions"].append("模型建议条件 · " + primary["condition"])
        if (
            primary["estimatedOnly"]
            or u["proposal"]["review"]["requiresConfirmation"]
            or (u["proposal"]["review"]["status"] != "CONFIRMABLE")
        ):
            a["assumptions"].append("模型建议核实该操作，请对照证据与参数后确认")
        if (
            primary["suggestedCode"]
            and primary["suggestedCode"] not in rules["编码"]["允许清单"]
        ):
            a["assumptions"].append("模型建议码不在许可清单中，仅采用独立匹配结果")
    if (
        f in ("A", "P", "Z")
        and verb
        and not any(
            verb in word["词"] + word.get("同义候选", [])
            for word in rules["词汇"]["词条"]
        )
        and not physical
        and not re.search(PICK + "|" + PLACE + "|" + Z + "|" + REPOSITION, verb)
    ):
        a["assumptions"].append(
            f"「{verb}」按原文动作及目的作语义推断，请核实 {f} 的进入条件"
        )
    if not f or not verb:
        review(a, "缺少可验证的动作类别或动作")
    if (
        f in ("A", "P", "Z", "H", "B", "VA")
        and obj
        and verb
        and verb in obj
        and q.count(verb) == obj.count(verb)
    ):
        review(a, "动作词仅在对象名称内出现，请核实是否存在独立操作")
    if f in ("A", "P", "Z") and obj and re.fullmatch(HAND, obj):
        review(a, "手是动作主体，尚未识别独立操作对象")
    if f in ("A", "P") and re.fullmatch("持|持有|扶持|手持|握持|握着|扶住|扶握", verb):
        review(a, "仅识别出持物状态，未确认新的独立动作")
    if refers(obj) or (link and not ob and "均可能" in link):
        a["assumptions"].append("指代尚未消歧，不将本行推断传给后续对象")
    if ambiguous_control and f == "A":
        a["assumptions"].append(
            "原文只明确姿态或移放结果，取得控制是模型假设。请核实是否有独立移放或机构约束"
        )
        a["suggestions"].append(
            dict(
                family="P",
                condition="仅在已有控制并有独立定位目标时适用",
                parameters={},
                reason="原文没有明确新的取物过程",
            )
        )
    if u["relation"] == "同时":
        a["parallelGroup"] = "并行-" + sid
    if u["relation"] == "附带":
        if explanation and f and physical and f == physical["family"]:
            a["assumptions"].append("模型建议附带，但原文有独立结果。请核实是否另计")
        else:
            review(a, "附带动作不独立计时")
    for k in ("inferred", "uncertainty"):
        val = clean(u[k])
        if val and val not in ("0", "无不确定性"):
            a["assumptions"].append(
                ("AI 推断 · " if k == "inferred" else "待核对 · ") + val
            )
    if obs["rejected"]:
        a["assumptions"].append(
            "模型未获原文支持的字段已隔离 · " + "、".join(obs["rejected"])
        )
    if f == "P" and not re.search("已持|手持|握着|拿着|手中|持有", q):
        if not any(same_item(obj, v) for v in ctx["held"].values()):
            a["assumptions"].append("P01 假设此前已持有对象，需确认是否独立放置")
    # Only refer to active, applicable exception IDs. Model references remain in the raw proposal.
    relevant = {
        key
        for key, terms in policy(rules)["检索"].items()
        if contains(q, [term for term in terms if len(term) > 1])
    }
    if (
        u["relation"] in ("合并前项", "同时", "拆分", "附带")
        or len(predicate_spans(u)) > 1
    ):
        relevant.add("N02")
    if u["completion"] != "完成" or state(q) != "完成":
        relevant.add("N01")
    a["ruleHints"] = [r for r in a["ruleHints"] if r in relevant and r != "Z02"]
    hint = {"VA": "V01", "PROC": "L05"}.get(f, f + "01")
    if f == "K" and re.search("弯腰|下蹲|蹲下|跪下|坐下|站起", q):
        hint = "K02"
    if hint not in a["ruleHints"]:
        a["ruleHints"].append(hint)
    if contains(q, policy(rules)["检索"].get("L02", [])):
        a["ruleHints"].append("L02")
    if (
        f == "P"
        and re.search(REPOSITION, verb)
        and re.search(Z, verb)
        and not re.search(CONTROL, q)
    ):
        a["suggestions"].append(
            dict(
                family="Z",
                condition="仅在施力为独立单向操作，调整不另计时的情况下选择",
                parameters={"类型": "一个动作"},
            )
        )
    if (
        f in ("P", "A")
        and (
            effect == "改变姿态"
            or (physical and physical["family"] == "P" and not physical["target"])
        )
        and not re.search(CONTROL, q)
    ):
        a["assumptions"].append(
            "请确认是否为自由移放、受铰接机构约束或独立施力；不能据此认定机构形式"
        )
        if not any(x["family"] == "Z" for x in a["suggestions"]):
            a["suggestions"].append(
                dict(
                    family="Z",
                    condition="仅在机构约束下有一次独立单向执行时适用，须核实行程",
                    reason="空间定位与独立执行的条件不同",
                    parameters={"类型": "一个动作"},
                )
            )
    proposal = u.get("proposal")
    options = (
        proposal["alternativeCandidates"]
        if proposal
        else [
            {
                "family": u["alternative"],
                "condition": u["condition"],
                "reason": "",
                "kind": "",
            }
        ]
    )
    for opt in options:
        other = opt["family"]
        if (
            not other
            or other == f
            or not clean(opt["condition"])
            or other not in ("A", "P", "Z", "B")
        ):
            continue
        proposed_code = opt.get("suggestedCode", "")
        if proposed_code and not any(
            row["类别"] == other and row["基础码"] == proposed_code[:2]
            for row in rules["编码"]["条件表"]
        ):
            continue
        if any(x["family"] == other for x in a["suggestions"]):
            continue
        # No alternative may invent positive control, an extra grasp or an independent tool cycle.
        if other == "B" and not re.search(CONTROL, q):
            continue
        if other == "A" and (
            f != "P" or re.search("已持|手持|握着|拿着|手中|持有|铰接|铰链", q)
        ):
            continue
        params = {}
        if other == "Z":
            if opt["kind"] not in ("一个动作", "动作次序"):
                continue
            params["类型"] = opt["kind"]
        a["suggestions"].append(
            dict(
                family=other,
                condition=opt["condition"],
                reason=opt["reason"],
                parameters=params,
            )
        )
    # The model may quote only the verb phrase and omit an adjoining measurement.
    # Bind the adjacent measurement only when no other independent predicate intervenes.
    fact_text = q
    before, after = raw[:start], raw[start + len(q) :]
    other_motion = rf"{PICK}|{PLACE}|{PRESS}|{CHECK}|{BODY}|{Z}|{WAIT}"
    if not re.search(other_motion, before + after) and state(raw) == "完成":
        fact_text = raw
    apply_facts(a, fact_text)
    type_evidence(a, fact_text, clean(u["kind"]), rules)
    return a


def can_join(a, b):
    if not a or identity(a) != identity(b) or a["issue"]:
        return False
    # A model may call the transit within one uninterrupted transfer ancillary.
    # This is not a license to append an unrelated or unobserved operation.
    u = b["aiUnits"][0]
    same_transfer = (
        a["actionFamily"] == "A"
        and not a["target"]
        and b["actionFamily"] == "P"
        and same_item(a["object"], b["object"])
        and a["object"] in evidence_text(a)
        and b["object"] in evidence_text(b)
        and predicate_spans(u)
        and re.search(PICK, evidence_text(a))
        and (u.get("motion") or {}).get("effect") == "改变位置"
        and not u.get("reviewFlags")
        and not any(v.get("reviewFlags") for v in a["aiUnits"])
        and a["inputMode"] == b["inputMode"] == "工序动作描述"
        and state(evidence_text(a)) == state(evidence_text(b)) == "完成"
        and not re.search(
            CHECK + "|" + WAIT + "|" + PRESS + "|" + BODY,
            evidence_text(a) + "，" + evidence_text(b),
        )
    )
    if b["issue"] and not (same_transfer and b["issue"] == "附带动作不独立计时"):
        return False
    if (
        a["evidence"] != "explicit"
        or b["evidence"] != "explicit"
        or a["parallelGroup"]
        or b["parallelGroup"]
    ):
        return False
    u = b["aiUnits"][0]
    if any(
        x.startswith("可能遗漏")
        for v in a["aiUnits"] + b["aiUnits"]
        for x in v.get("reviewFlags", [])
    ):
        return False
    if u["relation"] in ("中断", "同时", "拆分") or (
        u["relation"] == "附带" and not same_transfer
    ):
        return False
    if (
        a["hand"]
        and b["hand"]
        and a["hand"] != b["hand"]
        and "双手" not in (a["hand"], b["hand"])
    ):
        return False
    m = u.get("motion") or {}
    if (
        b.get("contextUnits")
        or m.get("interrupted")
        or m.get("newTarget")
        and a["target"]
        or (
            m.get("independentGoal")
            and u.get("proposal")
            and u["relation"] != "合并前项"
        )
    ):
        return False
    if any(re.search("松手|放开手|释放", x[1]) for x in a["fragments"]):
        return False
    if a["actionFamily"] == b["actionFamily"] == "H":
        left = a["aiUnits"][0].get("proposal")
        right = u.get("proposal")
        # A common proposal can cover the processing tool's acquisition,
        # positioning and return, never a separate workpiece operation.
        return bool(
            left
            and left == right
            and u["relation"] == "合并前项"
            and left["semanticAnalysis"]["tool"]
            and re.search(PICK, evidence_text(a))
            and not re.search(CHECK + "|" + Z, evidence_text(b))
        )
    if a["actionFamily"] not in ("A", "P") or b["actionFamily"] not in ("P", "A"):
        return False
    if (
        not same_transfer
        and a["objectId"]
        and b["objectId"]
        and a["objectId"] != b["objectId"]
    ):
        return False
    if not (
        same_item(a["object"], b["object"])
        or a["objectId"]
        and a["objectId"] == b["objectId"]
    ):
        return False
    src = evidence_text(b)
    if re.search(PICK, src) or re.search("单独|独立|再次|另行|另一个|重新拿", src):
        return False
    if a["target"] and b["target"] and a["target"] != b["target"]:
        return False
    if (
        a["actionFamily"] == "A"
        and not a["target"]
        and b["actionFamily"] == "A"
        and m.get("effect") == "改变位置"
        and not u.get("reviewFlags")
    ):
        return True
    if a["actionFamily"] == "A" and not a["target"] and b["actionFamily"] == "P":
        return True
    if (
        a["target"]
        and not b["target"]
        and re.search(REPOSITION, b["verb"])
        and not b["suggestions"]
    ):
        return True
    return u["relation"] == "合并前项"


def join(a, b):
    a["segmentIds"] = distinct(a["segmentIds"] + b["segmentIds"])
    for name in ("fragments", "aiUnits", "observations", "suggestions"):
        a[name].extend(b[name])
    a["assumptions"] = distinct(
        x for x in a["assumptions"] + b["assumptions"] if not x.startswith("P01 假设")
    )
    a["assumptions"].append("按同一对象和连续目标合并，请核实操作中断或独立目的")
    a["ruleHints"] = distinct(a["ruleHints"] + b["ruleHints"] + ["N02"])
    if a["actionFamily"] == "H":
        a["tool"] = a["tool"] or b["tool"]
        a["method"] = a["method"] or (
            b["verb"] if not re.search("放回|归位|归还|放还", b["verb"]) else ""
        )
    if a["actionFamily"] != "H" or not re.search("放回|归位|归还|放还", b["verb"]):
        a["target"] = b["target"] or a["target"]
    if b["target"]:
        a["assumptions"] = [
            n for n in a["assumptions"] if not n.startswith("未说明目标位置")
        ]
    a["hand"] = a["hand"] or b["hand"]
    if not a["object"] or (
        a["actionFamily"] != "H" and len(b["object"]) > len(a["object"])
    ):
        a["object"] = b["object"]
    if b["linkBasis"]:
        a["linkBasis"] = b["linkBasis"]
    if a["sourceText"] != b["sourceText"]:
        a["sourceText"] += "\n" + b["sourceText"]
    apply_facts(a, evidence_text(b))
    return a


def render(a):
    if not a["aiUnits"] or a["repeatRole"]:
        return standardize(a)
    # Let the model supply the professional sentence only within the grounded role envelope.
    proposed = clean(a["aiUnits"][-1]["standard"])
    src = evidence_text(a)
    if len(a["aiUnits"]) == 1:
        unit = a["aiUnits"][0]
        if (
            unit.get("modelVerb")
            and unit["object"] == a["object"]
            and unit["modelVerb"] + unit["object"] + unit["verb"] in src
            and unit["goal"] == unit["verb"]
        ):
            return src.rstrip("。") + "。"
    if a["actionFamily"] == "K" and not a["parameters"].get("类型"):
        return src.rstrip("。") + "。"
    if not a["verb"]:
        return src.rstrip("。") + "。"
    if (
        a["actionFamily"] == "A"
        and not re.search(PICK, src)
        and any(x["family"] == "P" for x in a["suggestions"])
    ):
        return src.rstrip("。") + "。"
    ok = state(proposed) == "完成" and statement_ok(proposed, a, src)
    if ok and len(a["aiUnits"]) == 1 and proposed != clean(src):
        return proposed + "。"
    return standardize(a)


def assemble(items, rules, mode="工序动作描述"):
    plan = []
    seq = Sequence()
    pending = []
    last = None
    for seg, u in items:
        if identity(seg) != seq.key:
            if pending and plan and identity(plan[-1]) == seq.key:
                plan[-1]["trailingUnits"] = pending
            pending = []
        ctx = seq.enter(seg)
        if u and control_event(u) and (pre := observed(u, seg)):
            if not u.get("reviewFlags"):
                seq.advance(pre)
                pending.append(u)
            continue
        a = unit_action(seg, u, ctx, rules, mode)
        a["contextUnits"] = pending
        if (
            pending
            and a["actionFamily"] in ("A", "P")
            and a["object"]
            and any(c["object"] == a["object"] for c in pending)
        ):
            a["assumptions"].append("已记录前置持物，未另计时；需确认是否存在独立取物")
        pending = []
        if (
            last
            and identity(seg) == identity(last)
            and u
            and plan
            and seg["id"] != last["id"]
            and last["text"] == seg["text"]
            and a["hand"] == plan[-1]["hand"]
            and a["verb"] == plan[-1]["verb"]
            and a["object"] == plan[-1]["object"]
        ):
            if seg.get("timestamp") and seg["timestamp"] == last["timestamp"]:
                plan[-1]["assumptions"].append(
                    "相同时间、对象及操作的重复观察，仅计一次 · " + seg["id"]
                )
                continue
            if not re.search("再次|再取|重复|又", seg["text"]):
                review(a, "连续出现相同描述，请确认重复观察或另一次执行")
        last = seg
        if u and can_join(plan[-1] if plan else None, a):
            current = join(plan[-1], a)
        else:
            if u and u["relation"] == "合并前项":
                a["assumptions"].append(
                    "模型建议合并，边界或对象未证实，暂保留独立候选"
                )
            plan.append(a)
            current = a
        seq.advance(current)
    if pending and plan and identity(plan[-1]) == seq.key:
        plan[-1]["trailingUnits"] = pending
    return plan


def restore(a, by_id, context, rules):
    """Recompute the *reference* semantic record from durable model evidence, not local guesses."""
    previous = None
    seq = Sequence()
    seq.key = identity(a)
    from copy import deepcopy

    seq.state = deepcopy(context)
    for item in a["aiUnits"]:
        u = Unit.model_validate(item, strict=True).model_dump()
        sid = u["segmentId"]
        if (
            sid not in a["segmentIds"]
            or not u["quote"].strip()
            or u["quote"] not in by_id[sid]["text"]
        ):
            raise ValueError("模型动作无法定位到原始证据")
        fresh = unit_action(by_id[sid], u, seq.enter(by_id[sid]), rules, a["inputMode"])
        if previous:
            if not can_join(previous, fresh):
                review(previous, "当前上下文无法支持原拆合关系")
            join(previous, fresh)
        else:
            previous = fresh
        seq.advance(previous)
    return previous
