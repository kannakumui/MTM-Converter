"""Public candidate availability is independent of IE approval and billable time."""

import re
from .distribution import material, BULK, EACH


def diagnose(r):
    a = r["input"]
    msg = r["reviewReason"]
    for words, name, advice in (
        ("对象识别失败", "对象识别失败", "标明受事和作用位置"),
        ("数量|频率|件数|次数.*冲突", "数量冲突", "核对件数、重复次数和频率"),
        ("手别|双手|并行", "双手控制关系待确认", "核实各手控制对象和是否同时操作"),
        ("重叠|重复|拆分|合并|拆合|边界", "动作拆合失败", "核对是否有独立目标或中断"),
        ("未发生|未完成|未证实完成|否定", "执行状态未证实", "核实实际发生的操作"),
        ("超出|范围|违反|不一致|矛盾|禁止", "规则冲突", "按原文核对类别和参数范围"),
        ("米数|类型|距离|重量|精度", "影响因素待确认", "补齐缺少的编码条件"),
    ):
        if re.search(words, msg):
            return name, advice
    if not a["actionFamily"]:
        return "语义提取失败", "补充实际动作、受事和操作目的"
    if not (a["object"] or a["tool"]) and a["actionFamily"] not in ("K", "PROC"):
        return "对象识别失败", "明确动作作用于哪个物料或控制件"
    return "规则不支持", "核对进入条件及实际操作方式"


def classify(result):
    index = {}
    supporting = {"release", "hold", "process"}
    primary = {
        e["actionId"]
        for e in result["semanticActions"]
        if e.get("standalone", True) and e["actionConcept"] not in supporting
    }
    for r in result["rows"]:
        a, f = r["input"], r["actionFamily"]
        raw = "".join(t for _, t in a["fragments"])
        n, unit = material(raw, a["object"]) if a["object"] else (None, "")
        count = r["quantity"]
        sources = r["parameterSources"]
        parts = n and n > 1 and EACH.search(raw)
        # A manual multiplier can also describe a cycle count, not a new
        # observation of the number of items or physically witnessed grips.
        assumed = n if sources.get("数量") == "语义假设" or n == count else None
        distributed = bool(f == "A" and parts and a["target"] and not BULK.search(raw))
        separate = bool(f == "P" and parts)
        r["counts"] = dict(
            material=n,
            unit=unit,
            pickBatches=assumed
            if distributed
            else 1
            if f == "A" and BULK.search(raw)
            else None,
            placements=assumed if distributed or separate else None,
            processing=count
            if f == "Z" and sources.get("数量") not in (None, "默认")
            else None,
            coding=count,
            frequency=r["frequency"],
            basis=sources.get("数量", "待核实"),
            alternative="整批取物一次，再按实际分配次数分别放置" if distributed else "",
        )
        if f == "PROC":
            state, reason, advice = "不独立计码", "设备或等待过程", "单列过程时间"
        elif not (r["code"] or r["candidates"]):
            state = "已阻断"
            reason, advice = diagnose(r)
        elif r["parallelGroup"]:
            state, reason, advice = (
                "条件候选",
                "双手控制关系待确认",
                "核对并行和控制条件后再计时",
            )
        elif r["eligible"]:
            state, reason, advice = "已确定", "审核通过", ""
        elif r["alternatives"] or r["reviewLevel"] == "待确认－语义假设" or distributed:
            state, reason = "条件候选", "适用条件待确认"
            advice = (
                "填写实际行走米数，暂不计时"
                if f == "K" and count is None and a["verb"] == "行走"
                else r["reviewReason"]
            )
        elif r["audit"]["defaultFields"]:
            state, reason, advice = "默认候选", "影响因素待确认", r["reviewReason"]
        else:
            state, reason, advice = "已确定", "唯一合法代码", "待 IE 核对"
        r.update(outputState=state, reasonKind=reason, nextAction=advice)
        r["codingUnit"].update(outputState=state)
        rank = 0
        for eid in r["semanticActionIds"]:
            index.setdefault(eid, []).append((rank, r))
            if eid in primary:
                rank += 1
    for event in result["semanticActions"]:
        links = index.get(event["actionId"], [])
        if not links:
            state = (
                "已阻断" if event["actionId"] in result["unmapped"] else "不独立计码"
            )
        elif not event.get("standalone", True) or event["actionConcept"] in supporting:
            state = "不独立计码"
        elif all(rank and r["codingUnit"]["decision"] == "合并" for rank, r in links):
            state = "已合并"
        else:
            state = links[0][1]["outputState"]
        event["outputState"] = state
    for x in result["excluded"]:
        x["outputState"] = "不独立计码"
