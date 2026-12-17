"""Grounded observations can supply facts, never an MTM category or type."""

import re
from collections import defaultdict

from .semantic_facts import review


def reconcile(actions, events):
    by_id = defaultdict(list)
    for event in events:
        by_id[event["segmentId"]].append(event)
    notices = []
    for a in actions:
        linked = []
        for sid, part in a["fragments"]:
            for raw in by_id[sid]:
                q = raw["quote"]
                if not (
                    q in part
                    or part in q
                    or (raw["verb"] and raw["verb"] in part and raw["object"] in part)
                ):
                    continue
                if raw["verb"] and raw["verb"] not in part and part not in raw["verb"]:
                    continue
                event = {**raw, "rejected": list(raw["rejected"])}
                # Each role needs relational evidence as well as an exact substring.
                for key, pattern in (
                    ("origin", r"(?:从|由|在)\s*"),
                    ("target", r"(?:至|入|进|到|向|在|于|往|回|靠近)\s*"),
                    ("tool", r"(?:用|持|拿|取)\s*"),
                ):
                    value = event[key]
                    if value and (
                        value == event["object"] or not re.search(pattern + re.escape(value), q)
                    ):
                        event["rejected"].append(key)
                        event[key] = ""
                for key in ("hand", "actor", "object", "origin", "target", "tool"):
                    value = event[key]
                    if not value:
                        continue
                    if a[key] and a[key] != value:
                        if key == "hand" and value not in part and a[key] != "双手":
                            review(a, "模型手别与原文不一致")
                        event["rejected"].append(key)
                        event[key] = ""
                    elif not a[key] and (value in part or key == "hand"):
                        if (
                            key in ("hand", "actor")
                            or not a["actionFamily"]
                            or (key == "object" and a["actionFamily"] in ("A", "P", "B", "VA", "Z"))
                            or (
                                key in ("origin", "target")
                                and a["actionFamily"] in ("P", "A")
                                and not a["issue"]
                            )
                        ):
                            a[key] = value
                if event["completion"] != "完成" and a["evidence"] == "explicit":
                    review(a, "模型未证实完成，请对照原文核实动作状态")
                if event["relation"] == "同时" and not a["parallelGroup"] and "同时" in q:
                    review(a, "模型识别到并行动作，核实独立控制和计数")
                if event["rejected"]:
                    notices.append("模型部分字段与原文或动作角色不符，已剔除，详见审核依据")
                if event not in linked:
                    linked.append(event)
        a["observations"] = linked
        if not linked or not any(e["verb"] for e in linked):
            a["analysisSource"] = "原文补入 · 模型缺少可核对的动作"
            review(a, "模型遗漏或未能定位动作，请核实原文")
            notices.append("模型遗漏或引用不符的动作已单独标记")
        else:
            a["analysisSource"] = "AI 观察 · 原文与规则复核"
    return list(dict.fromkeys(notices))
