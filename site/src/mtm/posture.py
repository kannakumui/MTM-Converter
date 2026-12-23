"""Resolve return to standing against the open K02 posture in one sequence."""

import re

from .scope import state
from .semantic import (
    ACTOR,
    BODY,
    CHECK,
    HAND,
    PICK,
    PLACE,
    PRESS,
    SCAN,
    WAIT,
    Z,
    SIT,
    _body,
    _merge,
    _new,
    _with_evidence,
)

# Restrict these readings to operator predicates. In particular a check of a
# person's position and straightening a workpiece are not returns to standing.
_LEAD = rf"(?:(?:{ACTOR})\s*)?(?:再次|重新|主动|缓慢地?|屈膝)?"
_START = re.compile(
    _LEAD + r"(?:在[^，。；]{1,24}?(?:前|旁|边|处|上|下|侧|方|内))?"
    r"(?P<pose>俯身弯腰|弯腰俯身|弯腰俯下身|屈膝下蹲|蹲下身子?|"
    r"弯下腰|弯腰|俯下身子?|弯下身子?|俯身|蹲下|下蹲|蹲到|蹲在|跪下|(?:双膝|单膝)跪(?:下|在|到)|坐下|坐好|坐稳|坐定|就座|落座|入座|坐[在到][^，。；]{0,12}?(?:椅子?|凳子?|座位)(?:上|上面)?(?:坐好|坐稳|坐下|坐正)?)"
)
_END = re.compile(
    _LEAD
    + r"(?:再|又|随后|随即|重新|边|一边)?(?:离座|操作完后|工作结束后)?(?:(?:从|离开)[^，。；]{0,12}?(?:凳子?|椅子?|座位|垫子?|地面)上?)?"
    r"(?P<rise>站起来|站起身来?|站起|站直身体|站直|直身|直起身子|直起身体|直起身来?|直起腰来?|直腰|挺直(?:腰身?|身体|身子)|起身|直起)(?:就|并且|顺势|随手|随即|边|一边|时|同时|的时候)?"
    r"(?=$|并|再|后|将|把|从|拿|取|放|走|移|[左右双]手|随手|顺势|搁)"
)
_OTHER = re.compile(
    rf"{PICK}|{PLACE}|{CHECK}|{PRESS}|{SCAN}|{Z}|{WAIT}|{BODY}|{HAND}"
    r"|将|把|拧|松开|伸手|使用|对准|调整|翻|目视|固定|核对|确认|检验|测量|从"
)
_NORMAL = {
    "俯下身子": "弯腰",
    "俯下身": "弯腰",
    "弯下身子": "弯腰",
    "弯下身": "弯腰",
    "俯身": "弯腰",
    "俯身弯腰": "弯腰",
    "弯腰俯身": "弯腰",
    "弯腰俯下身": "弯腰",
    "蹲下身": "蹲下",
    "蹲下身子": "蹲下",
    "屈膝下蹲": "蹲下",
    "双膝跪到": "双膝跪下",
    "单膝跪到": "单膝跪下",
    "弯下腰": "弯腰",
    "蹲到": "蹲下",
    "蹲在": "蹲下",
    "双膝跪在": "双膝跪下",
    "单膝跪在": "单膝跪下",
}


def consume_posture(seq, segment, text):
    """Return any untouched following operation for the ordinary clause parser."""
    rise = _END.match(text) if seq.posture else None
    if rise:
        lead = seq.posture
        # K01 movement breaks the continuity of a bent or seated position.
        if seq.simultaneous or lead["parallelGroup"] or state(text) != "完成":
            return text
        last = next(
            (
                a
                for a in reversed(seq.rows)
                if a["actionFamily"] == "K" and a["evidence"] == "explicit"
            ),
            None,
        )
        if last is not lead:
            seq.posture = None
            return text
        opening_site = re.sub(rf"^(?:{ACTOR})", "", text[: rise.start("rise")])
        if _OTHER.search(opening_site.replace("从", "", 1)) and not re.fullmatch(
            r"(?:从|离开)(?:检验|检查|检测|操作|工作|实验|装配|试验|测试|休息)?(?:凳子?|椅子?|座位)上?",
            opening_site,
        ):
            return text
        tail = _new(segment, rise[0], "")
        if "机器人" in (lead["actor"], tail["actor"]):
            return text
        if lead["parameters"]["类型"] == SIT and rise["rise"] in ("直腰", "直起腰"):
            return text
        _merge(lead, tail, False)
        lead["verb"] += "并" + rise["rise"]
        seq.posture = None
        return text[rise.end() :].lstrip("后并再")

    opening = _START.match(text)
    if (
        not opening
        or "机器人" in text
        or _OTHER.search(re.sub(rf"^(?:{ACTOR})", "", text[: opening.start("pose")]))
    ):
        return text
    # Only extend an opening over a location phrase, never another action.
    pose = opening["pose"]
    following = _OTHER.search(text, opening.end())
    stop = following.start() if following else len(text)
    suffix = text[opening.end() : stop]
    if suffix and not (
        pose.endswith(("在", "到")) or suffix.startswith(("靠近", "至", "到", "在"))
    ):
        return text
    if len(suffix) > 24 or re.search("并|再|然后|随后|接着", suffix):
        return text
    quote = text[:stop]
    if state(quote) != "完成":
        return text
    verb = (
        "坐下"
        if pose.startswith("坐") or pose in ("落座", "入座", "就座")
        else _NORMAL.get(pose, pose)
    )
    action = _body(_new(segment, quote, ""), quote, verb)
    seq._accept(_with_evidence(action, quote))
    return text[stop:]
