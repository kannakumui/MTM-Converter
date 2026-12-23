"""Non-blocking audit notes, bounded alternatives and public review levels."""

import re
from .engine import encode, match_card
from .professional import evidence_text
from .scope import state
from .language import standardize
from .policy import policy
from .review import after, CATEGORY, RULE

ASSUMED = "待确认－默认参数"
INFERRED = "待确认－语义假设"
PENDING = "多候选待选"
CONDITIONAL = "条件候选"
BLOCKED = "已阻断"
APPROVED = "已确认"
PROCESS = "过程单列"


def annotate(action, ref, trace, decision):
    """Only here, after both hard gates, can we add a provisional interpretation."""
    if not decision["code"]:
        return
    inferred = [
        v
        for v in action["assumptions"]
        if not (v.startswith("P01 假设") and action["heldConfirmed"])
    ]
    notes = []
    family = action["actionFamily"]
    if (
        family == "A"
        and not action["target"]
        and "A01" in ref["ruleHints"]
        and "P01" not in ref["ruleHints"]
    ):
        notes.append("未说明目标位置，暂按独立取物。请确认是否与后续放置合并")
    if family == "P" and not action["target"]:
        notes.append("未说明放置位置，请核实独立放置的目标")
    if family in ("P", "Z") and any(e["refersTo"] for e in trace["events"]):
        inferred.append(
            f"根据上文将指代对象补为「{action['object']}」，请核实对象与动作边界"
        )
    if action["evidence"] == "inferred" and not inferred:
        inferred.append("动作根据上下文补全，请确认实际发生情况")
    hands = trace["handSequence"]
    if len(hands) > 1:
        notes.append(
            "手别由" + "、".join(hands) + "依次变化，请核实是否为同一对象的连续控制"
        )
    decision["assumptions"].extend(notes + inferred)
    if inferred:
        decision["status"] = "待确认-补全"
    elif notes:
        decision["status"] = "待确认-假设"
    if inferred or notes:
        decision["reviewReason"] = "；".join(inferred + notes)


def alternatives(a, desc, issues, rules, defaults):
    """Offer a conditional path only for an enumerated, repairable gap.
    A condition is not a measurement. Never patch arbitrary failures and rerun.
    """
    if not issues or any(item["status"] in (RULE, CATEGORY) for item in issues):
        return []
    if not a["verb"] or not a["actionFamily"]:
        return []
    src = evidence_text(a)
    if state(src) not in ("完成", "不确定"):
        return []
    gaps = {i["message"] for i in issues}
    family = a["actionFamily"]
    b = policy(rules)["B01"]
    uncertain = {
        "视频未证实动作完成",
        "动作发生情况、对象或必要条件尚未证实",
        "原文未证实动作实际完成",
        "动作或必要条件存在不确定描述",
    }
    provisional = bool(gaps & uncertain)
    if provisional and not (
        a["verb"] in src and (a["object"] or a["tool"] or family == "K")
    ):
        return []
    gaps -= uncertain
    if family == "K" and gaps == {"请填写行走米数、独立转身次数或台阶数"}:
        # ZEN can identify KA from type alone. Quantity must remain unknown.
        errors = []
        codes = match_card(family, a["parameters"], rules, [], errors)
        if errors or codes != ["KA"]:
            return []
        return [
            dict(
                code="KA",
                family=family,
                parameters={},
                selectable=False,
                assumptions=[],
                condition="填写实际米数、符合条件的独立转身次数或台阶数",
                reason="K01 已识别位移，缺计量基数。手部距离档不能替代行走米数",
            )
        ]
    variants = []
    if (
        family == "Z"
        and not a["parameters"].get("类型")
        and gaps
        == {b["未明"] if a["repeatRole"] == "following" else "缺少必要动作类型"}
    ):
        # Z01 and B01 distinguish an independent stroke from a cycle. A return
        # of the tool or force fixing requires *positive* evidence.
        conditions = {
            "一个动作": "单向执行一次或一次不超过 360° 的单转",
            "动作次序": "连续循环或双向往复构成一个动作次序",
        }
        for option in b["后续"]:
            kind = option["类型"]
            if kind in conditions:
                variants.append(
                    (
                        {"类型": kind},
                        conditions[kind],
                        "Z01 缺少执行方式，不能默认周期类型",
                    )
                )
    elif family == "VA" and gaps == {
        "缺少独立视力判断依据",
        "需要独立判断或读取的证据",
    }:
        if not re.search("目视|视线|看|读|辨|察|核验", src):
            return []
        provisional = True
        variants.append(
            (
                {"类型": "独立视力控制"},
                "确认存在独立判断目标并核对视线移动",
                "V01 普通视觉引导不单列，请补充判断内容",
            )
        )
    elif provisional and not gaps:
        variants.append(
            ({}, "确认该动作实际发生并已完成", "N01 只保留有证据的可能动作")
        )
    choices = []
    for params, condition, reason in variants:
        trial = {
            **a,
            "issue": "",
            "evidence": "explicit",
            "parameters": {**a["parameters"], **params},
        }
        proposal = encode(trial, defaults, rules)
        label = standardize(trial) if provisional else desc
        if proposal["code"] and not after(trial, label, proposal, rules, defaults):
            choices.append(
                dict(
                    code=proposal["code"],
                    family=family,
                    parameters=params,
                    condition=("先核实实际执行，再确认" if provisional and gaps else "")
                    + condition,
                    reason=reason,
                    selectable=not provisional,
                    assumptions=proposal["assumptions"],
                )
            )
    return choices


def level(action, decision, issues, eligible):
    if issues:
        if any(item["status"] in (RULE, CATEGORY) for item in issues):
            return BLOCKED
        if not action["actionFamily"] or any(
            item["message"] == "缺少原始动作证据或有效描述" for item in issues
        ):
            return BLOCKED
        if decision["alternatives"]:
            return (
                PENDING
                if action["repeatRole"] == "following"
                and len(decision["alternatives"]) > 1
                else CONDITIONAL
            )
        return BLOCKED
    if action["actionFamily"] == "PROC":
        return PROCESS
    if eligible:
        return APPROVED
    if len(decision["alternatives"]) > 1 and not action["choice"]:
        return PENDING
    return INFERRED if decision["status"] == "待确认-补全" else ASSUMED


def judgment(a, trace, decision, review_level, rules):
    """Explain the effective decision separately from the provider's untrusted proposal."""
    statuses = {
        BLOCKED: "BLOCKED",
        ASSUMED: "DEFAULT_ASSUMPTION",
        INFERRED: "SEMANTIC_ASSUMPTION",
        APPROVED: "CONFIRMABLE",
        CONDITIONAL: "CONDITIONAL_ONLY",
        PENDING: "MULTIPLE_CANDIDATES",
        PROCESS: "CONFIRMABLE",
    }
    units = a["aiUnits"]
    primary = next((u["proposal"] for u in units if u.get("proposal")), None)
    rec = primary["recommendedCandidate"] if primary else {}
    suggested = rec.get("suggestedCode", "").strip()
    family = a["actionFamily"]
    code = decision["code"]
    options = decision["alternatives"]
    refs = decision["ruleIds"].copy()
    questions, diffs = [], []
    vocab = [hit["word"] for hit in trace["vocabulary"] if hit["word"] in a["verb"]]
    method = "原文动词匹配" if vocab else "根据动作、对象与物理变化推断"
    behavior = primary["semanticAnalysis"]["physicalBehavior"] if primary else ""
    physical = next((s for s in a["assumptions"] if "作用于「" in s), "")
    if physical:
        behavior = physical
    if primary:
        if rec["family"] != family:
            diffs.append(
                f"模型类别 {rec['family'] or '未定'}，复核类别 {family or '未定'}"
            )
        if suggested:
            if suggested not in rules["编码"]["允许清单"]:
                diffs.append("模型建议不在允许清单，已舍弃")
            elif code and suggested != code:
                diffs.append(f"模型建议 {suggested}，ZEN 按当前参数得到 {code}")
            elif not code:
                diffs.append("模型建议仅作对照，尚无可计时主码")
        if review_level not in (APPROVED, PROCESS) and rec["family"] == family:
            questions.extend(q for q in primary["review"]["questions"] if q.strip())
    category_changed = bool(
        units and units[0]["family"] != family and not a.get("repeatRole")
    )
    revised = any(u.get("revised") for u in units)
    source = (
        "人工修改"
        if {"actionFamily", "standardDescription"} & set(a["manualFields"])
        or a["boundary"]
        else "本地分析"
        if not units
        else "专业审核未通过"
        if review_level == BLOCKED
        else "规则调整类别"
        if category_changed
        else "模型复核后采用"
        if revised
        else "模型首选类别一致"
    )
    if units:
        if a["manualFields"] and "actionFamily" not in a["manualFields"]:
            source += " · 人工核对参数"
        if category_changed and not primary:
            diffs.append(
                f"首选类别 {units[0]['family'] or '未定'}，审核后 {family or '未定'}"
            )
        if any(u.get("modelVerb") for u in units):
            source += " · 原文动作词经对齐"
        if any(u.get("reviewFlags") for u in units):
            source += " · 仍待人工核对"
        if not behavior:
            behavior = "、".join(
                filter(None, [(u.get("motion") or {}).get("effect") for u in units])
            )
        if len(units) > 1:
            source += " · 合并计量"
        method = "AI 语义与原文复核 · " + method
    if "actionFamily" in a["manualFields"]:
        method = "人工选择后重编 · " + method
    title = rules["句型"].get(family, {}).get("名称", "")
    basis = (
        physical
        or f"「{a['verb']}」"
        + (f"作用于「{a['object']}」" if a["object"] else "")
        + f"，按{title}复核"
    )
    confidence = rec.get(
        "confidence", "MEDIUM" if a["assumptions"] or units else "HIGH"
    )
    if review_level == BLOCKED:
        basis = decision["reviewReason"]
        confidence = "UNKNOWN"
        questions = [basis]
    elif review_level == PROCESS:
        basis = "设备过程或等待单列，不计人工动作时间"
    elif not code and options:
        if family == "Z":
            questions.insert(
                0, "执行方式是单向一次，还是双向往复？请核实手部行程和次数。"
            )
        else:
            questions.insert(0, options[0]["condition"])
        basis = basis + "。" + options[0]["reason"]
        confidence = "LOW"
        refs.extend("P1:" + o["code"][:2] for o in options)
    else:
        if (
            rec.get("reason", "").strip()
            and not diffs
            and not a["manualFields"]
            and not physical
        ):
            basis = "模型判断 · " + rec["reason"].strip()
        if code:
            row = next(r for r in rules["编码"]["条件表"] if r["基础码"] == code[:2])
            matches = [str(k) + str(v) for k, v in row["条件"].items()]
            if row["需距离后缀"]:
                matches.append("距离档" + str(decision["parameters"]["距离档"]))
            basis = basis.rstrip("。") + "。" + "、".join(matches) + "，匹配 " + code
        if review_level not in (APPROVED, PROCESS):
            if options:
                questions.insert(0, "请根据实际操作目的选择一种方案。")
            elif (
                family == "P"
                and not a["heldConfirmed"]
                and any("P01 假设" in x for x in a["assumptions"])
            ):
                questions.insert(
                    0, "开始时是否已控制该对象？如与前序拿取连续，请核实是否合并。"
                )
            elif family == "A" and not a["target"]:
                questions.insert(0, "是否与后续放置合并？")
            elif not questions:
                questions.append("请核实动作和参数来源。")
    if review_level == APPROVED:
        questions = []
    elif decision.get("code"):
        prompts = {
            "距离档": "请核实手部实际移动距离，步行距离另计。",
            "重量档": "请核实本件总重及尺寸。",
            "放置": "请核实放置精度及配合条件。",
            "抓取": "请核实取件难度。",
        }
        for key, label in decision.get("parameterSources", {}).items():
            if key in prompts and label.startswith("默认"):
                questions.append(prompts[key])
    if a["choice"] and code and review_level != APPROVED:
        questions = ["已选定执行方式，请核对剩余参数后确认。"]
    if (diffs or physical) and confidence == "HIGH":
        confidence = "MEDIUM"
    return dict(
        attribution=source,
        modelFamilies=[u["family"] for u in units],
        reviewed=revised,
        confidence=confidence,
        status=statuses[review_level],
        reason=basis,
        questions=list(dict.fromkeys(questions)),
        suggestedCode=suggested,
        discrepancy="；".join(diffs),
        behavior=behavior or a["verb"],
        method=method,
        ruleReferences=list(dict.fromkeys(refs)),
    )
