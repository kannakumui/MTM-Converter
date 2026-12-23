"""Ground source, patient and custody independently of the first verb hit.

The shapes describe one transport clause. No arrival, time, distance or
weight is implied by a location alone. Cross-clause control requires a
compatible hand and a concrete referent.
"""

from __future__ import annotations

import re

from .roles import noun, patient
from .ledger import alias
from .sequence import refers
from .professional import evidence_text
from .continuity import compatible
from .semantic import ACTOR, HAND

_SUPPORT = r"(?:台|架|板|桌|盘|碗|柜|箱|盒|槽|座|框|篮|笼|篓|箩|盒子|袋|筐|料车|车厢|托架|托盘|传送带|输送带|转盘|容器|码垛|垛|地面|平台|料斗|仓|格|层|门边|架子|抽屉|工作面|工装|工位|平台|料库)"
_SIDE = r"(?:上面|里面|之中|当中|边上|旁边|顶上|顶端|底下|内侧|外侧|里|内|中|上|旁|底|边|里面|附近|处|上层|下层|左侧|右侧)"
_ANCHOR = rf"(?:[\w·-]{{0,12}}?{_SUPPORT}{_SIDE}?)"
_LEAD = rf"(?:(?:{ACTOR})|(?:{HAND})|他|她|紧接着|随后|然后|现在|再|先|接着|请|用|手|最后|单独){{0,4}}"
_MOVE = r"(?:搬运|移动|转移|移送|递送|摆放|安放|置放|放置|转运|送往|放回|[送放挪移提递装挂搁摆投插铺扔搬运抱舀捧拎托端拿][入进上至到在给于回])"
_ITEM = r"[\w·-]{1,22}?"
# A piece already on a support and a piece that passes over it do not
# share the same origin. Require either an explicit 从 or an attributive 的.
_ATTR = re.compile(
    rf"{_LEAD}(?:把|将)(?:位于|放在|搁在|置于|摆在|存放在|在)?(?P<origin>{_ANCHOR})(?:放着|搁着|装着|摆放|存放)?的(?P<item>{_ITEM})(?P<verb>{_MOVE})(?P<site>.{{1,24}})"
)
_FROM = re.compile(
    rf"{_LEAD}(?:(?:将|把)(?P<item>{_ITEM}))?(?:从|由)(?P<origin>{_ANCHOR})(?:(?:把|将)(?P<front>{_ITEM}))?(?P<verb>{_MOVE})(?:(?P<trailing>{_ITEM})(?:到|至|给|往|进|放在|送到))?(?P<site>.{{1,23}})"
)
_TRANSPORT = re.compile(
    r"^[，。；]|[，。；]|往返|沿着?|滑[动移行]|拖[动拉]|铰[接链]|导轨|轨道|固定在|翻转|滚动|未离|不离|推[动出向]|拨动|扳动|接着|随后|然后|拧|擦拭|另行|改放|暂时定位|取出|启动|检查|同时|校验|调整"
)
_PASS = re.compile(
    r"上空|上方|悬在|旁边经过|途中|移动中|拿在|一直|已经?|手[中里上]|着的|未松手|保持|手持|拿着|握着|捏着|夹着"
)
_DIRECT = re.compile(
    rf"{_LEAD}(?:将|把)(?P<item>{_ITEM})从(?P<origin>[\w·-]{{1,20}}?)(?:小心|迅速|轻轻|用力)?(?:[拿取抓捞拧拾捡拣捏掏拎提抬抽拔捻捧端抠拈夹挑](?:起|出|走|下)(?:来)?)$"
)
_HOLDING = re.compile(
    rf"{_LEAD}(?:把|将)?(?:[左右双]手)?(?:手[中上里])?(?:一直|仍然?|已经?|事先|还|正|始终|原先|原本|本来|原来|先前){{0,2}}"
    r"(?:握|拿|捏|抱|提|托|抓|夹|拎|持|攥|端|捧)(?:着|住|在手[中里上心]|持|有|稳|好|紧)(?:的)?"
    r"(?P<item>[\w·-]{1,22}?)(?:从(?P<point>[\w·-]{1,12}))?$"
)
_NEW = re.compile(
    r"另一|另取|新一|第[二三四五2-9]|下一|换手|交接|再拿|再取|重新|放下|松手|松开|放回|交给|放开|放手|释放|脱手|换成|改用"
)
_PLACE_ONLY = re.compile(
    rf"(?:从|由)?(?P<place>{_ANCHOR}|[\w·-]{{1,10}}?{_SIDE})(?:再|也|先)?"
)
_GIVE = re.compile(
    r"(?:从|由)?(?:上个?|上一|前一|前|上|隔壁|旁边|对面|身边|另一个?|另一位?)?(?:道)?(?:工序|工位|同事|工人|操作工|人员|作业员|工友|师傅|助手|同伴|搭档|操作员|物料员|物流员|搬运员|配送员|收料员|仓管员|配料员)(?:甲|乙|丙|[A-Z])?"
    r"(?:将|把)?(?P<front>.{0,12}?)(?:交来|传过来|递过来|递来|递给我|送来|传来|递出|交过来)(?P<item>.{0,16})"
)


def clean(s):
    return patient(noun(s))


def route(q):
    if not q or len(q) > 76 or _TRANSPORT.search(q) or _PASS.search(q):
        return None
    m = _ATTR.fullmatch(q) or _FROM.fullmatch(q)
    if not m:
        return None
    fields = m.groupdict()
    value = fields["item"] or fields.get("front") or fields.get("trailing")
    if not value or any(
        x in value for x in ("的手", "另一个", "所在", "滑块", "拉杆", "手柄", "支架上")
    ):
        return None
    if re.search(r"在|中途|表面|前往|至|放在|靠近", value):
        return None
    return (clean(value), fields["origin"], fields["site"])


def direct_origin(a, q):
    if m := _DIRECT.fullmatch(q):
        a["origin"] = m["origin"]
        a["object"] = clean(m["item"])


def held_before(q, movement):
    """A recognized movement following an explicit hold is not itself a hold."""
    if not movement:
        return ""
    lead = q[: movement.start()].rstrip("，, ")
    lead = re.sub(
        r"[，,]?(?:随即|再|随后|继续)?(?:把|将)(?:它|其|该件|此件|这个|它们)$", "", lead
    )
    lead = re.sub(
        r"^(?:保持|继续|仍然?|始终)(?=(?:拿|捏|抓|握|持|抱|托|夹|拎)着)", "", lead
    )
    m = _HOLDING.fullmatch(lead)
    if not m or re.search(
        r"再拿|另取|同时|随后|按下|控制|松开|交给|取出|转动|用力|移至|放下|中断|并将|后将",
        lead.replace("控制器", ""),
    ):
        return ""
    return clean(m["item"])


def in_control(priors, a, name, q, held, resolve):
    """A visible held state outranks an implied pickup from an origin."""
    if _NEW.search(q):
        return False
    for before in reversed(priors):
        if before.get("hand") and a.get("hand") and before["hand"] != a["hand"]:
            continue
        if not compatible(before, a):
            break
        x = evidence_text(before)
        if _NEW.search(x):
            break
        if held.search(x):
            anchor = clean(resolve(x) or before["object"])
            return bool(
                anchor and (alias(anchor, name) or anchor == name or refers(name))
            )
        if before["actionFamily"] not in ("K", "VA"):
            break
    return False


def bare_origin(a, b, x, y, lift):
    # Location before an explicit acquisition can be elliptic in speech.
    if (
        a["actionFamily"]
        or b["actionFamily"] != "A"
        or len(x) > 20
        or not _PLACE_ONLY.fullmatch(x)
    ):
        return ""
    if re.search(
        "拿|取|走|移|送|装入|向下|放|推|拿到|进入|摆|对准|压|挪|旋|转动|按|拧|挂|松手|检查|比对|观察|[左右双]手",
        x,
    ):
        return ""
    if not re.match(
        r"(?:再|先|右手|左手|双手|随后|接着|分别|各自|同时|然后|依次|取|拿|捡|拣|抓|拈|拎|端|夹|捏|抬|抱|拾|搬|拔|抽|挑)",
        y,
    ):
        return ""
    return (
        x
        if a["segmentIds"][-1] == b["segmentIds"][0]
        or lift.search(y)
        and _SIDE_AT_END.search(x)
        else ""
    )


_SIDE_AT_END = re.compile(_SIDE + "$")


def offer(x, y):
    m = _GIVE.fullmatch(x)
    if not m or not re.match(rf"{_LEAD}接(?:过|下|住|来|回|取|收)", y):
        return ""
    item = clean(m["front"] or m["item"])
    if not item or re.search(
        "随后|放下|启动|操作|拧|检查|同时|取出|拿起|按下|握紧|松开", item
    ):
        return ""
    pickup = re.search(r"接(?:过|下|住|来|回|取|收)(?:来)?([^，；。]*)", y)[1]
    if (
        pickup
        and not refers(pickup)
        and pickup not in ("它", "其", "过来")
        and not alias(item, clean(pickup))
    ):
        return ""
    return item
