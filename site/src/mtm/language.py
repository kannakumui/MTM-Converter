"""Render a professional statement from verified fields, independent of the provider."""

import re

from .semantic_facts import COUNT


def standardize(action: dict) -> str:
    """Render only established fields. Never infer a tool return for ambiguous use."""

    from .semantic import PLACE, PRESS, REPOSITION, _ATTRIBUTE

    def field(key):
        return str(action.get(key) or "").strip(" ，；。")

    family = field("actionFamily")
    source = field("sourceText")
    hand, verb, obj, origin, target, tool, method = map(
        field, ("hand", "verb", "object", "origin", "target", "tool", "method")
    )
    if action.get("evidence") in ("negated", "uncertain") or not family:
        return (
            "，".join(q for _, q in action.get("fragments", [])) or verb or source
        ).rstrip("。") + "。"
    start = f"从{origin}" if origin else ""
    motion_match = re.search(rf"(?:{PLACE})$", verb)
    motion = (
        motion_match[0]
        if motion_match
        else ("放至" if re.search("上|位|区|台|处|旁|侧", target) else "放入")
    )
    if family == "A":
        # A cooperative transfer can assign a different hand to every phase.
        # Do not extend the final hand assignment to the initial acquisition.
        parts = [q.strip(" ，。") for _, q in action.get("fragments", [])]
        if (
            len(parts) > 1
            and len(set(re.findall(r"[左右双]手", "".join(parts)))) > 1
            and all(re.search(r"[左右双]手", p) for p in parts)
        ):
            return "，".join(parts) + "。"
        if obj:
            phrase = f"{start}拿取{obj}" + (f"并{motion}{target}" if target else "")
            if method and method not in phrase:
                phrase += f"（{method}）"
        else:
            phrase = verb or source
    elif family == "P":
        # The state of control is asserted only when evidenced or confirmed.
        # A positional correction has an attribute, not necessarily a new destination.
        controlled = "已持有" in method or action.get("heldConfirmed")
        method = method.replace("已持有", "").strip("、")
        if verb and method == verb and not target:
            phrase = ("将" + obj + verb) if "并" in verb else verb + obj
        elif re.search(REPOSITION, verb):
            attr = _ATTRIBUTE.search(method)
            if attr:
                method = method[: attr.start()]
            means = method if re.fullmatch(PRESS, method) else ""
            phrase = means + verb + obj + (f"的{attr[0]}" if attr else "")
            if target:
                phrase += "至" + target
        else:
            patient = ("已持有的" if controlled else "") + obj
            if not target and not motion_match:
                motion = "放置"
            if not target and motion.endswith(("至", "到", "于", "在")):
                motion = "移送" if motion.startswith("移") else "放置"
            if (
                target
                and not motion_match
                and verb
                and re.fullmatch(r"[一-鿿]{1,3}(?:进|入|到|至|在|向|回|上)", verb)
                and any(verb + target in q for _, q in action.get("fragments", []))
            ):
                motion = verb
            if target and motion == "放置":
                motion = "放至"
            if verb == "留在":
                motion = verb
            if motion in ("放置到", "放置于", "放置至", "放到"):
                motion = "放至"
            phrase = (f"将{patient}" if obj else "") + start + motion + target
        if not obj and not target:
            phrase = verb or source
        if method and method not in phrase:
            # Keep the approach, direction, adjustment and required end state in source order.
            notes = []
            for bit in method.split("、"):
                if not bit or bit in phrase:
                    continue
                if bit in ("方向", "姿态", "位置", "方位", "角度"):
                    bit = "调整" + bit
                if bit.startswith("使其") and not target:
                    phrase += "，" + bit
                else:
                    notes.append(bit)
            if notes:
                phrase += "（" + "、".join(dict.fromkeys(notes)) + "）"
    elif family == "H":
        instrument = tool or obj
        if not re.search(
            r"放回|归位|归还|放还|放到原|放至原|放置回|回架", verb + method + source
        ):
            return (source or f"使用{instrument}").rstrip("。") + "。"
        return_verb = verb if verb.startswith("放回") else "放回"
        purpose = method or (verb if verb not in ("使用", "拿取", return_verb) else "")
        if purpose in ("扫码", "扫描"):
            use = f"对准{target}扫码" if target else "扫码"
        else:
            use = (f"移至{target}" if target else "") + (
                purpose if purpose != "定位" else ""
            )
        phrase = (
            f"{start}拿取{instrument}{use}并{return_verb}" if instrument else source
        )
    elif family == "K":
        if verb == "行走":
            q = action.get("quantity")
            phrase = (
                method
                + verb
                + (f"{q:g}米" if isinstance(q, (int, float)) else "")
                + (f"至{target}" if target else "")
            )
        else:
            phrase = verb + method if verb else source
    elif family == "VA":
        hand = ""
        phrase = (verb or "目视检查") + obj
        if method and method not in phrase:
            phrase += f"（{method}）"
    elif family in ("Z", "B"):
        phrase = (f"用{tool}" if tool and tool not in obj + verb else "") + verb + obj
        if target:
            phrase += "至" + target
        if method and method not in phrase:
            phrase += f"（{method}）"
        q = action.get("quantity")
        if (
            q
            and q != 1
            and isinstance(q, (int, float))
            and not re.search(COUNT, phrase)
            and not any(x.startswith("按紧固点") for x in action.get("assumptions", []))
            and "Z02" not in action.get("ruleHints", [])
        ):
            phrase += f"{q:g}" + (
                "圈" if "圈" in source and re.search("手轮|曲柄", obj) else "次"
            )
    else:
        phrase = source if source and not verb else verb or source
        hand = ""
    if not phrase or not (verb or obj or tool or target):
        phrase = source
    if hand and hand not in phrase:
        phrase = hand + phrase
    return phrase.rstrip("。") + "。"
