"""Conditions and counting units attached to an existing work stroke.

A precise return before another stroke (Z01) is different from putting
the tool away, positioning it at another site or visually checking it.
"""

from functools import lru_cache
from . import patterns as re
from .semantic_facts import NUM

_PHASE = (
    r"(?:回程|返程|返回|回去|回到|移回|移回去|回移|退回|回位|退回到|返回到|移回到|复位)"
)
_START = r"(?:工具|刀具|起点|起始点|原位|原来的?位置|原始位置|初始位置|起始位置|开头|原点|原处|起始处|加工位置|原位置|工件)"
_EACH = r"(?:每一?(?:次|回|趟|下|遍|个循环|个周期|次加工))"
_ALIGN = r"(?:定位|精度|对中|对准|对正|对齐|对位|落到|落在|返回|回到|移回|移回到|套回|复位|放回)"
_CONSTRAINT = re.compile(
    rf"(?:(?:往返|往复|加工|操作)(?:时|中))?(?:{_EACH})?"
    rf"(?:{_PHASE}(?:{_START})?(?:的|时|的时候|后|之后|到位时)?)?"
    rf"(?:{_EACH})?(?:均|都|仍然?|还|先)?"
    r"(?P<need>不必|不用|无需|无须|不需要|不需|不要求|不须|不作|要求|需要|需|必须|要|应当|得|须|务必)?"
    rf"(?:先|再|将工具|把工具|重新|进行|保证){{0,3}}(?:准确|精确|精准)?(?:地|的)?(?:重新)?"
    rf"(?:{_ALIGN}|{_PHASE})(?:工具|刀具)?(?:至|到)?(?:{_START}|回程|返程)?(?:时|后|才能|再)?(?:继续加工|才能继续|再加工|再操作)?"
)
_CYCLE = re.compile(
    r"(?:其中|每次|按)?(?:一来一回|一前一后|一去一回|一推一拉|前推后拉|先推后拉|前进后退|一左一右|一正一反|一上一下)"
    r"(?:合计|为|合为|算作|才算|算|记为|计作|是|计)(?:一|1)个?(?:循环|周期|次|趟|回|遍)"
)
_ROUND_TRIP = re.compile(
    r"(?:按|每次|每个循环)?(?:由|从)?(?P<start>[前后左右上下内外近远])(?:侧|端|方|边)?(?:往|向|到|至)(?P<end>[前后左右上下内外近远])(?:侧|端|方|边)?"
    r"(?:再|并|然后|接着|又)?(?:由|从)?(?P=end)(?:侧|端|方|边)?(?:往|向|到|至)(?P=start)(?:侧|端|方|边)?"
    r"(?:合计|为|合为|算作|才算|算|记为|计作|是|计)(?:一|1)个?(?:循环|周期|次|趟|回|遍)"
)
TOTAL = re.compile(
    rf"(?:这样|如此|一共|合计|总计|共|总共)(?:做|反复|重复|进行|连续)?(?:了)?"
    rf"(?:(?:往返|往复|来回|反复)({NUM})(?:趟|下|次|遍|个来回|个往返)|({NUM})个?(?:往返|来回|循环))"
)


@lru_cache(maxsize=192)
def condition(q):
    if len(q) > 52 or not re.search(
        "回|往|向|算|趟|循环|正一反|前一后|推一拉|左一右|上一下|推后拉|前进后退", q
    ):
        return ""
    if _CYCLE.fullmatch(q) or (
        (m := _ROUND_TRIP.fullmatch(q)) and m["start"] != m["end"]
    ):
        return "unit"
    if TOTAL.fullmatch(q):
        return "total"
    # “才做下一次” restricts the next cycle, it does not state a new count.
    q = re.sub(
        r"[，,]?(?:才能?|方可)(?:继续|进行|做|执行){1,2}(?:下|第[二2])一?(?:次|遍|趟|个循环)$",
        "",
        q,
    )
    if not (m := _CONSTRAINT.fullmatch(q)) or not (
        re.search(_PHASE, q) or (re.search(_EACH, q) and "重新" in q and m["need"])
    ):
        return ""
    if (m["need"] or "").startswith(("不", "无")):
        return "free"
    if (m["need"] or re.search(_EACH, q)) and re.search(
        r"精确|准确|精准|重新对[正位准]|重新定位", q
    ):
        return "indexed"
    return ""
