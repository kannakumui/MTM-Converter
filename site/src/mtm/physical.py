"""Conservative role hypotheses from Chinese motion and result complements.

A predicate needs an explicit patient. A result state alone, an unaligned
paraphrase or a new noun never constitutes evidence for an operation.
"""

import re

from .scope import state
from .semantic import ACTOR, CONTROL, HAND, WAIT, _START, _clean


# Stem + complement describes what changed, independently of the part name.
_ACQUIRE = r"[夹捏拎拣拾捡提抬托捧捞钳挟掏抽拔揪捉挑拽][起出]"
_MOVE = r"(?:[挪移滑拖送转推拉抬]动|[抬挪转搬移推拉递]送|[挪移搬运送拖抬滑摆放搁搭挂套插塞装贴递推拉堆摞托夹捧])"
_DEST = r"到|至|往|向|入|进|在|回"
_POSITION = r"[启打掀翻滑推拉抬掰扳展撑]开|[翻滑推拉抬合扣盖罩]上|[闭关拢扣盖罩折贴]合|[关封启]闭|翻转|翻面|竖起|放平"
_SEPARATE = r"[扯撕拔拆揭剥掰切剪割划刮撬分][开离断下除掉去]|拆卸|[撕剥拆]"
_DEFORM = r"[刮捋抹压擦铺抚揉拧捏弯翻卷对折](?:干净|[平匀直弯圆折干净起])|弯曲|卷曲"
_RESULT = re.compile(
    rf"(?P<acquire>{_ACQUIRE})|(?P<work>(?:{_SEPARATE}|{_DEFORM})(?:并(?:且)?(?:{_SEPARATE}|{_DEFORM}))?)|(?P<position>{_POSITION})"
)
_ACTOR = re.compile(
    rf"^(?:(?:{ACTOR})|(?:{HAND})|用手|徒手|已经|单向|单次|往复|反复|单独|独立|用力|轻轻|小心|缓慢|先|再|随后|然后|[沿向朝往][上下内外左右前后])+"
)
# No inference for a non-manual instruction, automation or an abstract state.
_UNSUPPORTED = re.compile(
    rf"{WAIT}|{CONTROL}|自动|机器人|程[序式]|网页|页面|文件|界面|软件|菜单|系统|电源|数据|功能|模式|指令|操作要求|点击|设置|示意|示例|说明|要求|应当|应该|请勿|失败|无法|禁止|不要|(?:^|[手员])不"
)


def _noun(value):
    return (
        value
        and value not in {"其", "它", "它们", "该件", "此物", "某物", "手", "左手", "右手", "双手"}
        and re.search(r"[\u3400-\u9fffA-Za-z]", value)
        and not re.search(
            r"[，；。、：,;!?！？]|并|然后|随后|接着|再将|以便|用于|是否|状态|情况|动作|方式", value
        )
        and not re.search(rf"(?:后|再|且)(?:{_START}|{_RESULT.pattern})", value)
        and not value.startswith(("的", "了的", "时", "之后", "之前", "到", "至"))
    )


def infer(text: str, *, allow_reference=False) -> dict | None:
    """One grounded interpretation for one physical clause. No defaults or UAS subtypes."""
    if not text or len(text) > 250 or state(text) != "完成" or _UNSUPPORTED.search(text):
        return None
    body = _ACTOR.sub("", text.strip()).strip()
    body = re.sub(r"^(?:使用|用|借助)[^，。；]{0,16}?(?:工具|刀|钳|镊子|钩|棒|杆|刷|布|板)", "", body)
    disposal = body.startswith(("将", "把", "已持有", "手持", "握着", "拿着"))
    body = re.sub("^[将把]", "", body)
    body = re.sub(r"^(?:已持有|手持|握着|拿着)(?:的)?", "", body)
    body = re.sub(r"(?<!\d)\d+(?:\.\d+)?[°度]$", "", _clean(body))
    origin = target = ""
    if src := re.match(rf"^(?:从|由)(.+?)(?:中|里|内)?(?={_ACQUIRE})", body):
        origin = src[1]
        body = body[src.end() :]
    match = None
    if disposal:
        # 把/将 + patient + motion + destination
        match = re.fullmatch(rf"(.+?)({_MOVE}(?:{_DEST}))(.+)", body)
        if match:
            obj, verb, target = match.groups()
    elif move := re.fullmatch(rf"({_MOVE})(.+?)(?:{_DEST})(.+)", body):
        verb, obj, target = move.groups()
        match = move
    if match:
        if not _noun(target) or target == obj or re.search(r"[°%]|[0-9]+(?:档|级|度)", target):
            return None
        family, basis = "P", f"指向目标「{target}」，暂按独立移放，请核实先前是否已控制对象"
    else:
        # An unmarked patient before the result verb can just describe a static state.
        result = re.search(rf"(?:{_RESULT.pattern})$", body) if disposal else _RESULT.match(body)
        if not result:
            return None
        verb = result[0]
        obj = body[: result.start()] if disposal else body[result.end() :].removeprefix("了")
        if result.lastgroup == "acquire":
            family, basis = "A", "表示取得控制，需核实是否与后续移放连续"
        elif result.lastgroup == "position" and not re.search("铰接|铰链|用力|施力|锁止|卡扣", text):
            family, basis = "P", "改变位置或姿态，暂按已控制对象的定位，需核实是否另有取物、机构约束或施力"
        else:
            family, basis = "Z", "改变对象状态，暂按独立执行，需核实执行方向、周期和次数"
    from .sequence import refers

    if not (_noun(obj) or allow_reference and refers(obj)) or (
        origin and (family != "A" or not _noun(origin))
    ):
        return None
    if not all(v in text for v in (verb, obj, origin, target)):
        return None
    return dict(
        family=family,
        verb=verb,
        object=obj,
        origin=origin,
        target=target,
        reason=f"「{verb}」作用于「{obj}」，{basis}",
    )
