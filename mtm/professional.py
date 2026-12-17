"""Apply the exception library to observed events. No generated codes here."""

import math
import re
from copy import deepcopy

from .policy import contains, policy
from .semantic_facts import NUM, number, review


def evidence_text(action):
    return "，".join(x for _, x in action["fragments"]) or action.get("quote") or action["sourceText"]


def repetition_kind(text, policy_b):
    found = {entry["类型"] for entry in policy_b["后续"] if contains(text, entry["触发"])}
    if re.search("手轮|曲柄", text) and not re.search("圈|周|转一整转", text):
        found.discard("一个动作")
    return found


def split_control(a, config):
    text = evidence_text(a)
    n = a["quantity"]
    rule = config["B01"]
    if re.search(r"(?:分别|依次|不同|各按|各[一二三四\d]+次)|(?:按钮|开关).+(?:按钮|开关)", text):
        review(a, "控制件或操作条件可能变化，须逐个核实，不能套用同一控制件重复规则")
        return [a]
    if n is None or n == 1:
        if re.search("反复|连续|多次|重复|数次", text):
            review(a, "B01 缺少明确的总执行次数")
        return [a]
    if n < 1 or n != int(n) or re.search("另(?:外)?再|又按|再按|再重复|，重复", text):
        review(a, "B01 需明确正整数总次数，不能混用追加次数和总次数")
        return [a]
    a.update(quantity=rule["首次数量"], repeatRole="first")
    follow = deepcopy(a)
    follow.update(
        actionFamily="Z",
        repeatRole="following",
        quantity=n - a["quantity"],
        parameters={},
        ruleHints=[*a["ruleHints"], "Z01"],
    )
    kinds = repetition_kind(text, rule)
    if len(kinds) == 1:
        follow["parameters"]["类型"] = next(iter(kinds))
    elif len(kinds) > 1:
        review(follow, "B01 与 Z01 的执行类型证据冲突")
    # Reach and subsequent cycle are separate paths. Z2 uses the hand's actual arc.
    diameter = re.search(rf"直径(?:为|约)?\s*({NUM})\s*(cm|厘米|毫米|mm)", text, re.I)
    if diameter and re.search("手轮|曲柄", text) and re.search("圈|周", text):
        unit = 0.1 if diameter[2].lower() in ("mm", "毫米") else 1
        follow["parameters"]["距离cm"] = math.pi * number(diameter[1]) * unit
    if stroke := re.search(
        rf"(?:每次|后续|按键|按压|按钮)?(?:实际)?行程(?:为|约)?\s*({NUM})\s*(cm|厘米|mm|毫米)", text, re.I
    ):
        travel = number(stroke[1]) * (0.1 if stroke[2].lower() in ("mm", "毫米") else 1)
        if "距离cm" in follow["parameters"] and not math.isclose(travel, follow["parameters"]["距离cm"]):
            review(follow, "手轮整转距离与给定行程冲突")
        else:
            follow["parameters"]["距离cm"] = travel
    if re.search("按下(?:并|后|再|和)?松开", text):
        follow["verb"] = "按下并松开"
    return [a, follow]


def apply_rules(actions, rules):
    config = policy(rules)
    result = []
    for a in actions:
        t = evidence_text(a)
        family = a["actionFamily"]
        if family == "B":
            result.extend(split_control(a, config))
            continue
        if family == "Z" and not a["object"] and not a["tool"]:
            review(a, "独立执行对象或工具不明，请核实实际操作")
        if family == "Z" and a["parameters"].get("类型") == "固定或松开":
            a["parameters"].pop("距离档", None)
            a["parameters"].pop("距离cm", None)
        if family == "K" and re.search("台阶|梯子", t):
            heavy = re.search(rf"({NUM})\s*(?:kg|公斤|千克)", t, re.I)
            if (
                "并脚" in t
                and heavy
                and number(heavy[1]) > 8
                and re.search("难搬|难以搬动", t)
                and a["quantity"]
            ):
                a["quantity"] *= 2
            elif "并脚" in t or re.search("难搬|难以搬动", t):
                review(a, "K01 请核实负荷、难搬及逐阶并脚条件")
        if family == "VA" and re.search("分析|推断|计算|多处|逐个|逐项", t):
            review(a, "V01 请核实独立视线范围与实际判断次数")
        if family == "A" and re.search("伸手.{0,5}(?:想|试图|尝试)", t):
            review(a, "尚未证实取得对象")
        if (
            family == "A"
            and a["target"]
            and a["verb"] in ("放入", "放至", "装入", "移至")
            and not a["object"]
        ):
            review(a, "A01 缺少明确取物对象")
        result.append(a)
    return result
