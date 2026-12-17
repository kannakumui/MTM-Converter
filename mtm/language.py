"""Render a professional statement from verified fields, independent of the provider."""

import re

from .semantic_facts import COUNT


def standardize(action: dict) -> str:
    """Render only established fields. Never infer a tool return for ambiguous use."""

    from .semantic import PLACE

    def field(key):
        return str(action.get(key) or "").strip(" ，；。")

    family = field("actionFamily")
    source = field("sourceText")
    hand, verb, obj, origin, target, tool, method = map(
        field, ("hand", "verb", "object", "origin", "target", "tool", "method")
    )
    if action.get("evidence") in ("negated", "uncertain") or not family:
        return ("，".join(q for _, q in action.get("fragments", [])) or verb or source).rstrip("。") + "。"
    start = f"从{origin}" if origin else ""
    motion_match = re.search(rf"(?:{PLACE})$", verb)
    motion = (
        motion_match[0]
        if motion_match
        else ("放至" if re.search("上|位|区|台|处|旁|侧", target) else "放入")
    )
    if family == "A":
        if obj:
            phrase = f"{start}拿取{obj}" + (f"{motion}{target}" if target else "")
            if method and method not in phrase:
                phrase += f"（{method}）"
        else:
            phrase = verb or source
    elif family == "P":
        phrase = (f"将{obj}" if obj else "") + motion + target
        if not obj and not target:
            phrase = verb or source
        if method and method != "已持有" and method not in phrase:
            phrase += f"（{method}）"
    elif family == "H":
        instrument = tool or obj
        if not re.search(r"放回|归位|归还|放还|放到原|放至原|放置回|回架", verb + method + source):
            return (source or f"使用{instrument}").rstrip("。") + "。"
        return_verb = verb if verb.startswith("放回") else "放回"
        purpose = method or (verb if verb not in ("使用", "拿取", return_verb) else "")
        if purpose in ("扫码", "扫描"):
            use = f"对准{target}扫码" if target else "扫码"
        else:
            use = (f"移至{target}" if target else "") + (purpose if purpose != "定位" else "")
        phrase = f"{start}拿取{instrument}{use}并{return_verb}" if instrument else source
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
            and "Z02" not in action.get("ruleHints", [])
        ):
            phrase += f"{q:g}" + ("圈" if "圈" in source and re.search("手轮|曲柄", obj) else "次")
    else:
        phrase = source if source and not verb else verb or source
        hand = ""
    if not phrase or not (verb or obj or tool or target):
        phrase = source
    if hand and hand not in phrase:
        phrase = hand + phrase
    return phrase.rstrip("。") + "。"
