"""Separate unexecuted or ancillary evidence before assembling any coding units."""

import re

from .semantic import _NEG, _UNCERTAIN

CONDITION = re.compile(
    r"如果|假如|若(?:是|有|要|需)?|一旦|只要|仅当|否则|假设|除非|倘若|当.+(?:时|后)(?:才|再)"
)
PLAN = re.compile(
    r"准备(?!好)|打算|本想|原想|将要|计划|即将|意图|拟(?:将|按|取|放)|想要|试图|尝试|预定|差点|正要|欲(?=按|取|放)|待(?=按|取|放)"
)
ONGOING = re.compile(r"正在|仍在|尚在|进行中|尚未完成|还没完成|还未完成|未完成|未能完成|做到一半|中途停止")
REACH = re.compile(
    r"(?:伸(?:出)?(?:左手|右手|双手|手)|抬手|手伸出|伸向).{0,12}?(?=去按|按(?!钮|键)|去?取|去?拿|去?抓|去?拉|去?触碰|准备|想要|试图|$)"
)
INTENT = re.compile(
    r"(?:伸.{0,5}手|抬手|手伸出|手指).{0,6}(?:去|要|想|试图|欲|准备)(?=按|取|拿|抓|拉|触碰|开)"
)
NEG = re.compile(
    r"未能|未遂|未按|没(?:有)?(?:按|碰|拿|抓|取|放|装|走|执行|接触|做|踩|动|操作)|放弃|取消(?:了)?(?:按|拿|取|踩|操作)|并无(?:按|取)|不曾|未触发|没成功"
)
ANCILLARY = re.compile(
    r"^(?:随后|然后|之后|接着|再)?(?:将|把)?(?:左手|右手|双手|手指|手)?(?:松手|放开手|扶住|扶着|扶握|离开|移开|收回|松开手|伸入|伸向|伸出手|伸手|抬手|保持握持|保持不动)"
)
BOUNDARY = re.compile(
    r"[。！？；;\n]|[，,](?![^（(）)]*[）)])|(?=但(?:是)?|却|随后|然后|同时(?=[左右]手)|并未|并没有|再将|接着)"
)

REASONS = {
    "条件": "条件尚未证实，不能当作实际动作",
    "计划": "只说明意图，未证实完成",
    "否定": "原文否定执行或说明未成功",
    "进行中": "未观察到完整动作，需结合后续片段判断",
    "已观察": "保留已观察到的伸手，无独立操作目的或可用工序依据",
    "伴随": "保留扶持、伸手或离手证据，未证实独立目的，不另计工序",
}


def state(text):
    if CONDITION.search(text):
        return "条件"
    if ONGOING.search(text):
        return "进行中"
    if NEG.search(text) or _NEG.search(text):
        return "否定"
    if PLAN.search(text) or INTENT.search(text):
        return "计划"
    if _UNCERTAIN.search(text):
        return "不确定"
    return "完成"


def scope(segments):
    filtered = []
    excluded = []
    for seg in segments:
        raw = seg["text"]
        data = list(raw)
        conditional = False

        def omit(start, end, kind, reason=""):
            if start >= end:
                return
            excluded.append(
                dict(
                    segmentId=seg["id"],
                    start=start,
                    end=end,
                    quote=raw[start:end],
                    completion=kind,
                    negated=kind == "否定",
                    reason=reason or REASONS[kind],
                    ruleIds=["N02", "L02"] if kind == "伴随" else ["N01"],
                    eligible=False,
                )
            )
            data[start:end] = " " * (end - start)

        start = 0
        pieces = []
        for m in BOUNDARY.finditer(raw):
            pieces.append((start, m.start(), m.group()))
            start = m.end()
        pieces.append((start, len(raw), ""))
        for x, y, delimiter in pieces:
            part = raw[x:y]
            kind = state(part)
            if kind == "条件":
                conditional = True
            if conditional and re.search("实际|事实上|已经|确实", part) and kind == "完成":
                conditional = False
            if conditional:
                kind = "条件"
            # Completed independent goals before a contrast are not in its scope.
            following = raw[y:].lstrip("，,")
            if (REACH.search(part) or re.search("去按|要按|试按", part)) and re.match(
                r"(?:但|却|最终|实际上|是|并|并未|仍|还是|最后|，|,)*(?:没|没有|未|并未|取消|放弃)",
                following,
            ):
                kind = "计划"
            if re.fullmatch(r"但(?:是)?|却|然后|随后|同时|接着|并", part):
                data[x:y] = " " * (y - x)
            elif kind in REASONS and part:
                reach = REACH.search(part)
                if reach and kind != "条件" and state(part[: reach.end()]) == "完成":
                    omit(x, x + reach.end(), "已观察")
                    x += reach.end()
                omit(x, y, kind)
            elif ANCILLARY.match(part) and not re.search(
                "拿|取|按|检查|紧固|走|控制|对准|定位|打开|放入|放到|装入|插入|拉动|抓取|用力|独立|高控制",
                part,
            ):
                omit(x, y, "伴随")
            if delimiter in ("。", "！", "？", "；", ";", "\n"):
                conditional = False
        text = "".join(data)
        if re.search(r"[\w\u4e00-\u9fff]", text):
            filtered.append({**seg, "text": text})
    return filtered, excluded
