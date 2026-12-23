"""Link an observed control reach to its actuation before applying B01."""

from . import patterns as re

from .control_evidence import location_only
from .policy import contains, policy
from .professional import (
    evidence_text,
    repetition_kind,
    AUTO_RETURN,
    additional_count,
    DIRECTION,
    repeated_control,
    _MANUAL_REPEAT,
    _RETURN_CONDITION,
    _CONTROL_REACH,
)
from .scope import state
from .semantic import _compatible, _merge
from .semantic_facts import NUM, apply_facts, number, put

_DEVICE = re.compile(
    r"按钮|开关|手柄|手轮|旋柄|曲柄|扳机|踏板|旋钮|操作杆|操纵杆|控制杆|拨杆|(?:选|换)?[挡档]位?杆|"
    r"(?:分度|选择|操作|制动|联锁|连锁|锁止|控制|调节|操纵|离合|调速|控制手|转换|转速|变速|换挡|换档|换速|切换)(?:手?柄|杆|轮|拨片)|"
    r"(?:电|开关|急停|停止|复位|锁定|解锁|放行|上升|下降|给料|退料|启动|按|调速|调节|操纵|控制|指令|换档|换挡|拨|旋|模式|点动|确认|预热|试验|测试|复归|照明|排气|联锁|运行|启停|安全|电源|使能|控制台|选择)钮|"
    r"按键|旋塞|拨片开关|脚踏开关|脚踏阀|脚踏钮|踏键|触控屏|触摸屏|操作面板|(?<![平花轴斜楔关])键"
)
_ACT = re.compile(
    r"单击|轻触|点触|触按|触动|连点|点压|碰按|拍按|点下|按下|按压|按动|按(?!钮|键|照|规定|顺序)|点按|点击|点一下|点一次|点按一次|连踏|踏动|(?<!脚)踏(?!板|步|开关|键|阀|钮)|点动(?!键|钮|按钮|开关)|踩下|踩踏|踏下|踩(?!板)|扣动|"
    r"操作(?!员|工|者|台|柄|杆|面板|时|后|中|结束|步骤|说明|过程)|操纵(?!杆|柄|台|时|过程|结束)|压下|压住(?=.{0,12}(?:啮合|解锁|脱开))|压入(?=.{0,15}(?:啮合|解锁|脱开|额外压力|附加压力))|扳(?!机|手)(?:开|下|动)?|拨(?!杆|片|钮)(?:到|至|开|下|动)?|推(?!车|杆|板|块|力|料机)动?|拉(?!杆|手|索|力|链)动?|"
    r"旋转|转动|旋动|扭动|摇动?|启动(?!键|按钮|开关|钮)|触发(?!键|钮|器)|"
    r"(?:轻|点)?触(?:碰|按|一下|一下子|了下|动|摸(?!屏))|轻点|碰一下|点选|拧开|拧动|关上|扭开"
)
_REACH = re.compile(
    r"伸[左右]?[手脚]|[手脚指](?:向[前后左右])?(?:前伸|伸|挪|移近)|伸向|握住|抓住|够到"
)
_BARE = re.compile(
    rf"(?:先|把|将|用|向[前后左右]|[左右双手脚指食拇前伸挪移了到出约\s])*"
    rf"(?:{NUM}\s*(?:厘米|毫米|cm|mm))?",
    re.IGNORECASE,
)
_START = re.compile(
    r"^(?:先|直接|再|向[上下左右]|轻轻|用力)*(?:启动|触发|压下|按下|扳动|踩下|拨动|扣动)"
)
_OTHER = re.compile(
    r"取出|拿起|放入|装入|放下|放到|检查|核对|观察|另一个|重新够|移开后|松手后"
)
_DETAIL = re.compile(
    r"^(?:须|需要?|要求|必须)?(?:先|使|将|让|有|齿轮|离合器)*(?:啮合|脱开|精确控位|附加压力|额外施力)"
)
_HOLD = re.compile(
    r"(?:手指?|脚)?(?:别|不)(?:挪开|离开|松开|移开|松手)|(?:中间|中途)?不(?:停顿?|中断)"
)
_AGAIN = re.compile(
    rf"(?:再|连|继续|追加|重复)(?:续|向[上下左右]|连)?(按下?|踩下?|转动?|摇动?|拨动?)\s*({NUM})整?(?:下|次|圈|周)$"
)
_UNKNOWN = {
    "请确认动作类别与独立操作目的",
    "未能核实独立操作目的，请对照片段",
    "请确认所放置的对象",
}


def _eligible(a, text):
    return (
        a["actionFamily"] in ("", "A", "P", "B", "Z")
        and not a.get("manualFields")
        and not a["parallelGroup"]
        and "N01" not in a["ruleHints"]
        and (
            a["evidence"] == "explicit"
            or (not a["actionFamily"] and a["issue"] in _UNKNOWN)
        )
        and state(text) == "完成"
        and not _OTHER.search(text)
    )


def _adjacent(a, b):
    return (
        all(a[k] == b[k] for k in ("station", "groupId"))
        and _compatible(a, b)
        and all(not a[k] or not b[k] or a[k] == b[k] for k in ("actor", "hand"))
    )


def _join(a, b):
    # Keep evidence in reading order. A qualification is not a second reach.
    _merge(a, b, False)
    for key in ("actor", "hand", "tool", "objectId", "linkBasis"):
        a[key] = a.get(key) or b.get(key, "")
    for key in (
        "observations",
        "evidenceUnits",
        "aiUnits",
        "contextUnits",
        "trailingUnits",
        "suggestions",
    ):
        if b.get(key):
            a.setdefault(key, []).extend(b[key])
    for key in ("assumptions", "ruleHints"):
        a[key] = list(dict.fromkeys(a[key] + b[key]))
    if b["frequency"] is not None:
        put(a, "frequency", b["frequency"])
    a["issue"] = "；".join(
        i for i in (a["issue"], b["issue"]) if i and i not in _UNKNOWN
    )
    return a


def _classify(a, family, verb, obj, kind):
    a.update(actionFamily=family, verb=verb, object=obj, evidence="explicit")
    if a["issue"] in _UNKNOWN:
        a["issue"] = ""
    a["ruleHints"] = [
        h for h in a["ruleHints"] if h not in ("A01", "P01", "Z01", "B01", "L03")
    ]
    a["ruleHints"].append(family + "01")
    a["parameters"] = {
        k: v for k, v in a["parameters"].items() if k in ("距离cm", "距离档")
    }
    if kind:
        a["parameters"]["类型"] = kind
    if "距离cm" not in a["parameters"]:
        apply_facts(a, re.split(r"行程|每次|每圈", evidence_text(a))[0])


def refine_controls(facts, rules):
    """Only combine neighboring clauses with a single identifiable control."""
    out = []
    rule = policy(rules)["B01"]
    for a in facts:
        t = evidence_text(a)
        prev = out[-1] if out else None
        # Keep holding the active control while repeating its working stroke.
        if (
            prev
            and _adjacent(prev, a)
            and prev["actionFamily"] == "B"
            and not a["parallelGroup"]
            and not prev["parallelGroup"]
            and not _OTHER.search(t)
            and re.match(r"(?:仍然?|保持|继续)(?:握住|按住|抓住)", t)
            and (again := _AGAIN.search(t))
            and state(t) == "完成"
        ):
            _classify(
                a,
                "Z",
                again[1],
                prev["object"],
                "一个动作" if re.search("单向|单转", t) else None,
            )
            put(a, "quantity", number(again[2]))
            a["linkBasis"] = "在持续控制下另有明确的重复操作"
            out.append(a)
            continue
        if not _eligible(a, t) or carrying(t):
            out.append(a)
            continue
        p = evidence_text(prev) if prev and _adjacent(prev, a) else ""
        if p and not _eligible(prev, p):
            p = ""
        device, act = _DEVICE.search(t), _ACT.search(t)
        if device and location_only(t, _DEVICE):
            out.append(a)
            continue
        if p and prev["actionFamily"] == "B" and not device:
            if _HOLD.fullmatch(t):
                _join(prev, a)
                continue
            shift = re.search("解锁|脱开", p) and re.fullmatch(
                r"(?:再|连着|接着)?(?:推|拉|拨|扳)(?:到|至|入).{0,8}[档挡位]", t
            )
            if shift or _DETAIL.match(t):
                _join(prev, a)
                prev["parameters"]["类型"] = "组合"
                prev["method"] = "、".join(filter(None, (prev["method"], t)))
                continue
            if (again := _AGAIN.search(t)) and prev["object"] and _DEVICE.search(p):
                kinds = repetition_kind(p + "，" + t, rule)
                _classify(
                    a,
                    "Z",
                    again[1],
                    prev["object"],
                    next(iter(kinds)) if len(kinds) == 1 else None,
                )
                put(a, "quantity", number(again[2]))
                a["hand"] = a["hand"] or prev["hand"]
                out.append(a)
                continue
        # A lexical cut can separate the determiner from a control name.
        if (
            p.endswith("的")
            and not _DEVICE.search(p)
            and _ACT.search(p)
            and device
            and device.end() == len(t)
            and len(t) <= 12
            and not act
        ):
            a = _join(out.pop(), a)
            t = p + t
            device, act, p = _DEVICE.search(t), _ACT.search(t), ""
        if (
            p
            and _REACH.search(p)
            and not _ACT.search(p)
            and act
            and (
                (device and _BARE.fullmatch(p))
                or (
                    not device
                    and _DEVICE.search(p)
                    and not location_only(p, _DEVICE)
                    and _START.match(t)
                )
            )
            and not re.search("另伸|再伸|重新", t)
        ):
            reach = out.pop()
            obj = a["object"] if device else _DEVICE.search(p)[0]
            reach.update(quantity=a["quantity"], object=obj, verb=act[0])
            a = _join(reach, a)
            t = evidence_text(a)
            device, act = _DEVICE.search(t), _ACT.search(t)
        if (
            device
            and act
            and a["actionFamily"] != "B"
            and not re.search(
                r"取[下出]?|拿|抓取|装上|装配|插入|拆下|拆除|擦拭|持有|擦洗|撕开|剪断|移除",
                t,
            )
        ):
            name = re.split(r"的|[，,]|(?:一|1)(?:次|下)", t[act.end() : device.end()])[
                -1
            ]
            obj = name if name.endswith(device[0]) else a["object"] or device[0]
            physical = _BUTTON_LABEL.sub("", t)
            combo = contains(physical, rule["组合信号"]) or "解锁" in physical
            kind = (
                "组合" if combo else "单一" if contains(t, rule["直接信号"]) else None
            )
            _classify(a, "B", act[0], obj, kind)
        out.append(a)
    return out


# A device's name is not an actuation. Require a physical command, and
# distinguish a reach, an added force requirement and a later independent use.
_PART = re.compile(
    r"取出|拿起|拿来|抓取|取下|提起|装入|塞入|放进|放入|放在|放到|拔出|拆开|擦拭|清洗|拿取|"
    r"检测(?!台|机|线|工位|仪|系统|工装|装置|控制|设备|设备上|模块|按钮|开关|键)|目视|辨认|观察|检查|判断|核对|读取|换掉|装配(?![档挡位]|工(?!件|具|装|位|序)|员)|扯开|拆卸|移动到|组装|粘贴|测试用|按钮组件|作为零件|零件本体"
)
_PRESSURE = re.compile(
    r"(?<!不)(?<!无)(?<!不需)(?<!免)(?:额外|附加|额外加|很大|加大)的?(?:用力|力|压力|用劲|施力|按力)|"
    r"(?:需要|必须|得|要|需|用点)用力.{0,16}(?:才能|才可|脱开|啮合|解锁|压下去)|"
    r"精确(?:控制|拨至|转到|控位)|(?<!不)(?<!无)(?:啮合|脱开|解锁|解除锁定|解除定位|脱离定位|拉出止动槽|压入卡槽)|"
    r"(?:两手|双手|两边|左右|双联).{0,20}(?:同时|一起|同步).{0,6}(?:按|拨|拉|压)"
)
_SERIES = re.compile(
    r"(?:推|按|压|拉|旋|转|扭|扳|提|拨).{0,10}(?:再|同时|并|接着|连着|顺势)(?:将其|把它|向[上下左右前后])?(?:推|按|压|拉|旋|转|扭|扳|提|拨)"
)
_CONTINUOUS = re.compile(
    r"同一|连贯|不中断|连续操作|组合|同时|一次完成|随即|不松手|连着|一气|压下再|压再|先压|先推|先按"
)
_STOP = re.compile(
    r"另一个?|另外|取出|拿起|再去|随后去|另一只|同时操作不同|分别|接着另|第二[个只]|再伸|松手后|换手|离开|独立检查|另外操作|更换"
)
_NOTE = re.compile(
    r"^(?:第[一1]次(?:操作)?|首次|第一次动作)(?:操作|只|是|为|就是)?(?:一般|直接|普通|简单|单一)(?:操作|控制|按下|动作)?$"
)
_EMPTY_HAND = re.compile(
    r"(?:(?:先|用|将|把|直接|同时|再|随后|然后|操作者|操作工|操作员|伸|手|臂|脚|左|右|双|指|探|前|拇|食|动|靠|抬|挪|移|到|向|往|过去|出去|出|去|上|下|旁边|前方|里|边|旁|够|了|轻轻|小心))+$"
)
_CONDITION = re.compile(
    r"(?:先|要|须|必须|同时|并|需|用力|让|使|为使|连贯|需要|要求|得|用|为了|还需|操作时|操纵时|施加|额外|动作|有|只有|附加|连续|连贯|同时|确保).{0,24}(?:脱开|啮合|解锁|压下去|按下去|用劲|压力|施力|用力|到位|生效|精确控位|才行|切换|操纵|才能扳动|才能拨动|才能转动)$"
)
_PATH = re.compile(rf"{NUM}\s*(?:厘米|cm|毫米|mm|米|m(?![a-z]))", re.I)
_REBOUND = re.compile(
    r"(?:每次|每一下|每个循环|按下后|按完|压下后|落下后|然后|均需|需再|再)?(?:都|再|均|要|需|手指|指尖|松开|抬起|手|按下|后|又|自己|自动|自行|往上|弹簧|都要|向上)*(?:松开|回到|回至|抬起|弹回|回弹|返回)(?:原位|原来位置|起始高度|原高度|起点|初始位置|最初位置|原来高度|初始高度|到原位|去|来)?$"
)
_STROKE_NOTE = re.compile(
    r"每(?:一?次|一下)(?:操作|循环)?(?:都|先|只|均|要|需|手指|指尖|向下|向上|按钮|按键)*(?:按下|压下|踩下|推下|落下|向下按|点按)(?:去|一下|后)?$"
)


_REQUIREMENT = re.compile(
    r"(?:(?:在|每次|首次|每一下)?(?:按压|按下|扳动|拉动|下压|踩下|拨动|操作|触发|转动)(?:时|后|过程[中内]|的时候))?"
    r"(?:此时|需要|需|必须|应|得|要|还需|还要|要求|用|有|施加|施以|加上|增加|加|一定的){0,4}"
    r"(?:额外|附加|较大|很大|单独|更大)(?:的)?(?:压力|力|推力|用力|施力|按压力|阻力)"
    r"(?:(?:后|才|能|才能|才可|才能够|才可以|以)(?:将其|使其|将它|使它)?(?:触发|启动|开动|压下去|压到底|压下|生效|到位|转动|操作|按下|推动|解锁|脱开|啮合|锁紧))?"
)


# The label of a single pushbutton describes the device response.
_BUTTON_LABEL = re.compile(r"(?:解锁|脱开|啮合)(?=按钮|钮|键|开关)")


def _precise(t):
    t = _BUTTON_LABEL.sub("", t)
    t = re.sub(
        r"(?:不需(?:要)?|无需|不用|没有|不必|不要求)(?:额外|附加|精确)?(?:施力|用力|压力|控位|啮合|解锁|脱开)",
        "",
        t,
    )
    return bool(
        _PRESSURE.search(t)
        or _REQUIREMENT.fullmatch(t)
        or _SERIES.search(t)
        and _CONTINUOUS.search(t)
    )


def _reach(t):
    return bool(
        (_REACH.search(t) or _PATH.search(t) and re.search("距|离|[手指臂脚]|相隔", t))
        and not _ACT.search(t)
        and not _PART.search(t)
        and not re.search("行走|步行|弯腰|坐下|走到|按动|到位后|已完成", t)
    )


def _button(a, t, verb, device, combined=False):
    typ = (
        "组合"
        if combined or _precise(t) or a["parameters"].get("类型") == "组合"
        else "单一"
    )
    if a["actionFamily"] != "B":
        a.update(target="", origin="", method="")
        raw = a["object"]
        obj = (
            raw if device in raw and len(raw) <= 18 and not _ACT.search(raw) else device
        )
        _classify(a, "B", verb, obj, typ)
        a["evidence"] = "uncertain"
        a["assumptions"].append("按执行对象为设备控制件判断，核实控制方式")
    else:
        a["parameters"]["类型"] = typ
    subject = a["object"]
    if device and device in t:
        if device in subject and re.fullmatch(
            r"(?:(?:往|向)[里内外左右上下]|时.{0,16}(?:压力|施力)|并克服.{0,10}压力)",
            subject.split(device, 1)[1],
        ):
            subject = a["object"] = subject[: subject.index(device) + len(device)]
        if a["target"] and device in a["target"] and _PRESSURE.search(a["target"]):
            a["target"] = ""
        if (
            subject.startswith(("住", "着", "紧", "牢"))
            and subject[1:].endswith(device)
            and re.search(
                "按住|压住|抓住|抓着|握住|握着|捏住|拿着|抓紧|握紧|握牢|抓牢|捏牢", t
            )
        ):
            subject = a["object"] = subject[1:]
        if subject and device.endswith(subject) and len(subject) < len(device):
            subject = a["object"] = device
        elif re.match(
            r"^(?:员|者|人)(?:伸手|用|手|脚|操作|按|触|踩|拨|扳)", subject
        ) or direct_consequence(t):
            subject = a["object"] = device
        elif subject.startswith("出") and re.search("拉出|提起|拽出", t):
            subject = a["object"] = subject.removeprefix("出")
    if device and re.fullmatch(
        rf"(?:动|了)?(?:{NUM}(?:次|下))?(?:同一|同一个)?{re.escape(device)}(?:读码|扫码|扫描|读条码)?",
        subject,
    ):
        subject = a["object"] = device
    if device == "扳机" and re.search("扣|扳", t) and not a.get("repeatRole"):
        a["verb"] = "扣动"
    if device and (
        not subject
        or combined
        and (
            device not in subject
            or subject.endswith(("先", "再", "保持", "解除", "按入", "拉出"))
        )
        or re.fullmatch(
            rf"(?:动|(?:了|一下|下|动了|一次|动一次|动一下|了下|{NUM}(?:下|次)))?(?:{device})?",
            subject,
        )
        or re.fullmatch(rf"(?:{NUM}(?:次|下))", subject)
    ):
        # A number, verb tail or stroke direction is not a control name.
        hit = re.search(
            r"(?:自回弹|停止|启动|复位|电源|急停|清零|气动|点动|选择|速度|脉冲|运行|调速|程序|触发|减速|加速|确认|锁定|脚踏|安全|制动|联锁|绿色|黄色|红色|蓝色|双联|调节|操作|切换|换挡|选档){1,3}"
            + re.escape(device),
            t,
        )
        a["object"] = hit[0] if hit else device
    a["linkBasis"] = (
        "同一控制件的连续组合或附加条件" if typ == "组合" else "到达控制件并直接操纵"
    )
    for m in _PATH.finditer(re.split("每次|每一|按下后|行程|手轮直径", t)[0]):
        apply_facts(a, m[0])


def carrying(t):
    # Grasping a handle to position or carry a load is not a machine command.
    return bool(
        re.search(r"手柄|把手|握柄|拉手|提手|拉杆", t)
        and re.search(
            r"手推车|小车|台车|推车|箱子|料箱|行李箱|提箱|提起|端起|搬起|拎起|搬到|推到.{1,10}(?:台|区|旁|库|门|口|位)|拉到.{1,10}(?:台|区|旁|库|门|口|位)",
            t,
        )
        and not re.search(
            r"上电|断电|触发|接通|报警|切换|脱开|啮合|开关|点动|启动|电源|(?:手柄|操纵柄|控制杆).{0,4}(?:解除锁定|解锁)",
            t,
        )
    )


_CONTROL_HAND = re.compile(
    r"(?:每次|每一下|后续)(?:手指|食指|拇指|手腕|脚尖|脚掌|脚跟|脚)(?:都|要|需|又|再|重新|向上){0,3}(?:抬|提|回|移回|抬起|抬回|弹回)$|"
    r"(?:按下|压下|踩下|拨动|向下踩|下踩|踩|按|扣下|下压)(?:去|了|一下|一次)?(?:后|再|接着|然后|都|并|手指|脚尖|松开|抬起|向上){1,4}(?:抬|抬回|抬脚|松开|抬起|复位|返回|回到原位|回到原高度)$"
)
_DIRECTION_NOTE = re.compile(
    r"(?:每次|后续|每一下)?(?:手指|指尖|手|脚|脚尖|食指|拇指)?(?:在原位|在原处|原地)?(?:只需|均需|只|仅|都是|只需|负责|做|均|每次|每次只|继续){0,3}(?:一次|一下)?(?:(?:单向|向下|往下|单方向|(?:朝|向|往)?一个方向)(?:踩下|按下|下压|下踩|按|踩|压下|点按|压|运动|移|移动|动作)|下压|下踩)(?:一次|一下|动作)?"
)


# A simultaneous qualifier can describe the engagement and working motion
# of ONE device. Never clear a genuine parallel pair to accumulate its time.
_FOLLOW = re.compile(
    r"(?:用力|克服阻力|同时|随即|继续|再|并|接着|顺势|紧接着|保持|保持接触|保持控制|保持抓握|保持握持|手不离杆|不松手|不离手地?|[抓握][稳紧住]不放手?|连贯地?|连续|随之|直接|[把将](?:其|它|杆|该杆|此杆|手柄|旋钮|控制杆|开关|操纵杆)){0,3}(?:转向[左右]侧|(?:朝|向|往)?[上下左右里内前后外]?)(?:旋转|旋|转动|推动|扳动|滑动|扳|转|拉|推|拨|拧|挂)(?:它|其|该杆)?(?:到|向|入|至)[^，。；]{0,10}(?:位|档|挡|位置|底|头|上限|下限|刻度|标线|标记|角度|止点|尽头|终点|模式)"
)
_ENGAGE = re.compile(
    r"(?:(?:需|需要|须|必须|得|先|往|向|下|里|内|上|前|外|面|再|用力|提起|提|抬起|拔出|拔|压|按|把它|将其|要|推|拉出|拉|入|到|至|进|才能|达到|使|使其|使它|直到|直至|让它|让其|让|手柄|按键|按钮|开关|齿轮|离合器|限位销|锁销|销子|定位销|滑块)){0,10}(?:啮合|解锁|解除锁定|解除定位|脱离定位|脱开|解扣)(?:位|位置|状态)?(?:后|才行|才可|才能|才可以)?"
)
_ENGAGED = re.compile(
    r"解锁|解除锁定|解除定位|脱离定位|拉出止动槽|压入卡槽|先压下|啮合|脱开|解扣"
)
_DECLARED = re.compile(
    r"(?:装配工|检验员|工人|操作者|操作员|先|随后|接着|再|然后|请|用|手|[左右双]手){0,4}(?:操作|操纵|扳动|握住|抓住|抓紧|抓牢|握紧|握牢|捏牢|捏住|握|按住|推动|控制)(?:[\w-]{0,10})(?:手柄|旋钮|操纵杆|杆|手轮|拨片|开关|踏板)"
)
_REACH_AGAIN = re.compile(
    r"(?:把|将)?(?:手|手指|指尖|拇指|食指|左手|右手|手臂|脚|脚尖)(?:移开|离开|抬起|放开|松开)?(?:后|再|随即|然后|重新|随后|又|接着){0,3}(?:伸向|移向|移到|伸到|伸往)(?:左边|旁边|右边|左侧|右侧|前方|后方|[上下左右]方|[上下左右]侧|另一侧|另一边|[上下左右]面|正前方|另(?:一|一[个台侧])(?:操作面板|操作台|控制台|触摸屏))"
)


_CONTACT = re.compile(
    r"(?:在|始终|一直|中途|全程|操作时|保持|中间|继续){0,3}(?:[左右]手|手|手掌|手指|脚|脚掌)"
    r"(?:仍然?|一直|始终|并)?(?:不离开?|不松开|未离开|没有离开|保持接触|不放开|仍握住)"
    r"(?:该|这个|同一|同一个)?(?P<device>旋柄|手柄|杆|柄|开关|旋钮|操纵杆|操作杆|踏板|拨杆|手轮|曲柄|控制件)(?:时|的情况下|不动)?"
)
_UNLOCK = re.compile(
    r"(?:提起|提拉|上提|拔出|外拉|拉出|抬起)(?:[\w-]{0,6}?(?:手柄|控制杆|操纵杆|[选换][档挡]杆))?(?:使|以便|以|来|让)?(?:控制件|它|其|机构|限位|离合器|锁销|齿轮)?(?:脱开|啮合|解锁|解除锁定)"
)


def _disengage(t):
    # A stroke that explicitly disengages a control is different from
    # physically taking a loose lever out of a bin or disassembling it.
    if not _DEVICE.search(t) or not _UNLOCK.search(t) or carrying(t):
        return False
    if _PART.search(_UNLOCK.sub("", t)) or re.search(
        r"拆|松开手|换上|箱|工具架|取出|放回|拔掉|卸|之后|装好|单独|再去|[。；]", t
    ):
        return False
    return bool(
        _DEVICE.search(t[: _UNLOCK.search(t).start()])
        or re.match(r"(?:先|用[左右]手|向上|往上){0,3}(?:提起|拔出|抬起|拉出)", t)
    )


_GRIP_GAP = re.compile(
    r"(?:随后|接着|然后|再|手|[左右]手|全程|中间|一直|始终|依然){0,4}(?:不(?:放|松)手|未(?:放|松)手|不松开|不放开|没有松手|没有放手|保持握持|保持接触|保持控制)"
)
_CONTROL_NOTE = re.compile(
    r"(?:整个过程|全程|这是|以上|两步|前后|合在一起)?(?:均|只|仅|同为|为|属于|都是|算作|作为|形成|完成)?"
    r"(?:一|同一|1)(?:次|套|个)(?:完整的?|连续的?|连贯的?|组合的?|不中断的?)?(?:操纵|操作|控制|操控)(?:结束|完毕|完成|动作|过程|目的)?"
)
_ENGAGEMENT = re.compile(
    r"拉脱(?:定位槽|定位销|卡槽|限位)?|脱开|啮合|解除锁定|解除定位|脱离(?:定位|锁槽|卡槽|止动槽)|拉出(?:止动槽|定位槽|锁槽)|压入卡槽|解锁|退出定位|按入再保持|维持压下|按下并保持|保持按压"
)
_MAINTAIN = re.compile(
    r"(?:仍|继续|始终|一直)?(?:保持|维持)(?:拉出|外拉|上提|按下|压下|按入|压住|按住|啮合|脱开|推入|解锁|抬起)(?:的)?(?:位置|状态)?"
)


_SWITCH_COMBINATION = re.compile(
    r"(?:操作员|装配工|工人|操作者|[左右]手|用手|手指|同时|先|把|将|用力){0,5}"
    r"(?:设备的?|机器的?|面板上?的?|机床上?的?|控制柜上?的?|加工中心的?)?"
    r"(?:安全|模式|旋转|钥匙|选择|换向|换挡|调节|转换|调速|档位|电源|控制){0,2}"
    r"(?P<device>开关|手柄|旋钮|选择杆|拨杆|操纵杆|控制杆)"
    r"(?:先|往里|向里|向下|往下|向上|往上|向内|往内|用力){0,3}"
    r"(?:压住|按入|压入|压下|下压|按下|拉出|提起|上提|压|按)"
    r"(?:再|后|随即|的?同时|并且?|接着|顺势|随后|连贯地?|紧接着|保持|[将把][其它]|向右|向左|往右|往左|右|左){1,5}"
    r"(?:旋转|转动|扳动|拨动|拧动|拧|转|旋|扳|拨)(?:到|入|至)[\w-]{0,8}(?:档|挡|位|位置|卡槽|标线|止点|档位|挡位|刻度)"
)
_PATH_NOTE = re.compile(
    r"(?:手指|指尖|食指|手掌|手|左手|右手|拇指|脚|脚掌)(?:在(?:该|这个|此)?(?P<member>旋钮|开关|手柄|控制杆|杆|踏板|按钮|按键)上)?"
    r"(?:仍|全程|一直|始终)?(?:保持原位|不离开|位置不变|不中断接触|持续接触|保持接触)|"
    r"(?:保持|维持)(?:按压|施压|压住|按下|握紧)(?:直至|直到|至|到)(?:止点|限位|到底|底部|终点)"
)


_PRESS_PREFIX = re.compile(
    r"(?:操作员|操作者|工人|用手|[左右]手|先|将|把|往里|向里|向下|往下|往内|向内){0,5}"
    r"(?:(?:按入|压入|按住|压住|按下|压下|拉出|上提|下压)[\w-]{0,10}(?:开关|旋钮|手柄|杆)|"
    r"[\w-]{0,10}(?:开关|旋钮|手柄|杆)(?:向下|往下|向内|往里)?(?:按入|压入|按住|压住|按下|压下|拉出|上提|下压|压|按))的?"
)
_PULL_TO_UNLOCK = re.compile(
    r"(?:先|把|将|工人|操作员|[左右]手|用手|车床|机床|设备|机台|机器|变速|切换|换档|的){0,4}"
    r"(?:手柄|旋钮|选择杆|控制杆|操纵杆|开关)(?:先|向外|往外|向上|往上|用力){0,3}(?:拔出|拉出|提起|上提)(?:以|来|使|使其|以便)?"
)


_DIAL_TO = re.compile(
    r"(?:[左右]手|工人|操作员|操作者|先|再|并|随即|然后|接着|随后|继续|另|轻轻){0,4}(?:把|将)?"
    r"(?P<control>[\w-]{0,9}?(?:开关|旋钮|手柄|拨杆|控制杆|操纵杆|选[档挡]杆|手轮))"
    r"(?:轻轻|向[左右前后上下]|往[左右前后上下]|用力|克服阻力){0,2}"
    r"(?P<move>旋转|转动|拨动|扳动|转|旋|拨|扳|推|拉)(?:入|至|到)"
    r"(?P<goal>[\w-]{0,9}?(?:[档挡]位?|[档挡]|模式|止点|极限|限位|手动位|自动位|工作位|空位|开位|停位|启位|零位|标线|刻度|测试位))"
)


def separate_selection(text):
    """A second, explicitly distinct switch head following a press."""
    if "将" not in text and "把" not in text:
        return
    for cut in re.finditer(r"(?:并|再|然后|随后|接着)?(?=[把将])", text):
        if not cut.start():
            continue
        pre, rest = text[: cut.start()], text[cut.end() :]
        if not _PRESS_PREFIX.fullmatch(pre) or not (dial := _DIAL_TO.fullmatch(rest)):
            continue
        if (d := _DEVICE.search(dial["control"])) and (
            d[0] not in pre or _STOP.search(rest)
        ):
            return cut.start()


def _held_selection(a, q, ledger, order, previous):
    """A non-billable grip can supply a device, never a second actuation."""
    if not _FOLLOW.fullmatch(q) or _STOP.search(q) or a.get("parallelGroup"):
        return
    ev = ledger.linked(a)
    if not ev or (i := min(e["order"] for e in ev)) < 1:
        return
    first = ledger.events[i]
    p = ledger.events[i - 1]
    sid = p["sourceSegmentId"]
    seg = ledger.segments[sid]
    here = ledger.segments[first["sourceSegmentId"]]
    if (
        p["standalone"]
        or p["parallelGroup"]
        or p["executionStatus"] != "完成"
        or p["actionConcept"] != "hold"
        or p["actor"] != first["actor"]
        or any(seg.get(k) != here.get(k) for k in ("station", "groupId", "stepId"))
        or not (0 <= order[first["sourceSegmentId"]] - order[sid] <= 1)
        or (p["hand"] and a["hand"] and a["hand"] != p["hand"])
    ):
        return
    title = p["quote"]
    if (
        previous
        and previous["actionFamily"] == "B"
        and _ENGAGEMENT.search(evidence_text(previous))
        and _adjacent(previous, a)
        and (controller := _DEVICE.search(title))
        and controller[0] in evidence_text(previous)
    ):
        return
    if (
        not (d := _DEVICE.search(title))
        or not _DECLARED.fullmatch(title)
        or _PART.search(title)
        or carrying(title)
        or _STOP.search(title)
        or ((other := _DEVICE.search(q)) and other[0] not in title)
    ):
        return
    if sid not in a["segmentIds"]:
        a["segmentIds"].insert(0, sid)
    if (sid, title) not in a["fragments"]:
        a["fragments"].insert(0, (sid, title))
    a["hand"] = a["hand"] or p["hand"]
    _button(a, evidence_text(a), "操纵", d[0], _selection_force(q))
    a.update(
        object=d[0],
        target=re.sub(r"^.*?(?:到|至|入)", "", q),
        linkBasis="前一持握状态明确控制件，本次操纵以选位为目标",
    )


def _selection_force(q):
    return bool(
        re.search("用力|有阻力|卡位|定位档|定位挡|止点|克服|卡入|卡槽", q)
        and not re.search("不用力|无阻力|没有阻力|不需(?:要)?用力|无需用力", q)
    )


def combined_selection(text):
    """One gated selector with a shared pronoun, never two control heads."""
    if not (3 < len(text) <= 56 and re.search("[档挡位置点线槽度]$", text)):
        return
    if len(list(_DEVICE.finditer(text))) > 1 or _STOP.search(text):
        return
    if m := _SWITCH_COMBINATION.fullmatch(text):
        return m.groupdict()
    # Grip or compression comes before the named control in this word order.
    if (m := _PRESS_PREFIX.match(text)) and (rest := text[m.end() :]):
        if (
            _FOLLOW.fullmatch(rest)
            and not _DEVICE.search(rest)
            and not (_PART.search(text) or _STOP.search(rest))
            and (d := _DEVICE.search(m[0]))
        ):
            return {"device": d[0]}


def simultaneous_selection(lead, tail):
    """The pronoun must select a position of this very same control."""
    return bool(
        tail.startswith(("同时将其", "同时把它", "同时将它", "同时把其"))
        and _PRESS_PREFIX.fullmatch(lead)
        and _FOLLOW.fullmatch(tail)
        and not (_DEVICE.search(tail) or _PART.search(lead) or _STOP.search(tail))
    )


def _select_one(p, a, x, q, d):
    """Only one named control, one connected path and one selection.

    Grip and disengagement are part of the control stroke. Pressing another
    key or handling the component as a load is an independent operation.
    """
    if (
        not d
        or a["parallelGroup"]
        or p["parallelGroup"]
        or state(x) != "完成"
        or state(q) != "完成"
        or re.search(
            r"重新|换手|另一|另一个|再次|另行|停顿|单独|独立|同时操作|之后又|暂时|另外",
            q,
        )
        or carrying(x)
    ):
        return False
    if p["actionFamily"] == "B":
        note = _PATH_NOTE.fullmatch(q)
        if note and (not note["member"] or note["member"] in x):
            _merge(p, a, False)
            p["linkBasis"] = "控制过程中保持接触或抵至止点，未见第二个控制动作"
            return True
        if (
            p["parameters"].get("类型") == "组合"
            and re.search("转动|拨动|扳动|旋转|按下", x)
            and re.fullmatch(
                r"(?:使其|使它|使开关|并|随即)?(?:进入|切换到|切至|处于|达到)[\w-]{0,7}(?:挡|档|模式|档位|挡位)(?:两步连贯完成)?",
                q,
            )
            and not _DEVICE.search(q)
        ):
            _merge(p, a, False)
            p["target"] = q.split("，")[0]
            p["linkBasis"] = "挡位说明的是当前操纵的终点"
            return True
    if not _FOLLOW.fullmatch(q) or _STOP.search(q):
        return False
    if (other := _DEVICE.search(q)) and other[0] not in x:
        return False
    force = _selection_force(q)
    contact = bool(_PRESS_PREFIX.fullmatch(x))
    if not (contact or _DECLARED.fullmatch(x)):
        return False
    _join(p, a)
    _button(p, evidence_text(p), "操纵", d[0], contact or force)
    p["object"] = d[0]
    p["target"] = re.sub(r"^.*?(?:到|至|入)", "", q)
    p["linkBasis"] = "持握和选位连续作用于同一控制件，按是否附加施力或组合操作区分"
    return True


def _one_path(p, a, x, q, d):
    """No inference across free motion. A detent unlock and following
    selection must share the same maintained control and target."""
    if (
        not d
        or p["actionFamily"] != "B"
        or _STOP.search(q)
        or p.get("parallelGroup")
        or a.get("parallelGroup")
        or state(q) != "完成"
        or state(x) != "完成"
        or re.search(r"另|重新|分别|不同|以下|追加|第二次|换手|独立|再做|检查|拿取", q)
    ):
        return False
    if (
        held := re.fullmatch(
            r"(?:全程|始终|一直|在整个过程中|手始终|手一直)(?:仍然?|保持)?(?:握紧|握住|握着|抓着|抓牢|握牢|握持)(?:同一|这根|该|此)?(手柄|杆|柄|旋钮|踏板|操纵杆|控制杆)",
            q,
        )
    ) and (held[1] in x or (held[1].endswith("柄") and d[0].endswith("柄"))):
        _merge(p, a, False)
        p["linkBasis"] = "后文描述同一控制件的持续持握，不另计握持"
        return True
    if _CONTROL_NOTE.fullmatch(q):
        _merge(p, a, False)
        p["linkBasis"] = "后文是操纵过程的整体说明，不再累计一次"
        return True
    if (
        (
            release := re.fullmatch(
                r"(?:[左右]手|手|手指)?(?:随即|随后|立即|自然|再|然后){0,2}(?:松开|放开|释放)(?:手中|该|此|同一)?(扳机|踏板|脚踏板|按钮|开关|按键|手柄|旋钮|控制件)",
                q,
            )
        )
        and (release[1] in x or release[1] == "控制件")
        and re.search(r"按|触|踩|扣|扳|拨|压", x)
        and not re.search("力|保持|秒|停顿|持续|另一个", x)
    ):
        _merge(p, a, False)
        p["linkBasis"] = "松开同一控制件，核实是否存在独立的主动回程"
        return True
    if not _ENGAGEMENT.search(x) or (
        (other := _DEVICE.search(q)) and other[0] not in x
    ):
        return False
    if _MAINTAIN.fullmatch(q) or _FOLLOW.fullmatch(
        re.sub(r"^(?:不放手|未松手|按入|按住|压下|拉出|上提)(?:并|再|接着)?", "", q)
    ):
        _join(p, a)
        _button(p, evidence_text(p), "操纵", d[0], True)
        p["target"] = (
            re.sub("^(?:.*?)(?:转|旋|拨|推|拉|扳)(?:动)?(?:到|向|入|至)", "", q)
            if re.search(r"[档挡位]$", q)
            else ""
        )
        p["linkBasis"] = "同一控制件脱开或保持受压后连续选位"
        return True
    return False


# The detent motion can be attached to the selection by the first parse.
# Match a complete physical path, with a declared control as its only owner.
def _detent_path(a, preceding, order, ledger, ids):
    if (
        a.get("parallelGroup")
        or a.get("manualFields")
        or a.get("boundary")
        or a.get("actor") == "机器人"
        or a["evidence"] == "negated"
        or a["actionFamily"] not in ("", "A", "B", "P", "Z")
    ):
        return False
    q = evidence_text(a)
    if not (_ENGAGEMENT.search(q) or "脱开" in q) or state(q) != "完成":
        return False
    lead, sep, tail = q.partition("，")
    if (
        _DECLARED.fullmatch(lead)
        and _DEVICE.search(lead)
        and sep
        and not _PART.search(lead)
    ):
        if re.fullmatch(
            r"(?:将其|把它|向外|向上|先|往外|往上){0,3}(?:拉出|拨出|提出|拔出)(?:定位槽|锁槽|止动槽|卡槽)",
            tail,
        ):
            _button(a, q, "操纵", _DEVICE.search(lead)[0], True)
            a["target"] = ""
            a["linkBasis"] = "持握控制件并解除定位，同一操纵的前段"
        return False
    if (sep and not _FOLLOW.fullmatch(tail)) or not _ENGAGE.fullmatch(lead):
        return False
    prev = preceding[-1] if preceding else None
    first = order[a["segmentIds"][0]]
    if prev and _DECLARED.fullmatch(evidence_text(prev)):
        title = evidence_text(prev)
        if (
            prev.get("parallelGroup")
            or prev.get("boundary")
            or prev.get("manualFields")
            or prev["actionFamily"] not in ("A", "P", "B", "")
            or not _adjacent(prev, a)
            or not 0 <= first - order[prev["segmentIds"][-1]] <= 1
        ):
            return False
    elif first:
        sid = ids[first - 1]
        segment = ledger.segments[sid]
        title = segment["text"]
        if (
            not _DECLARED.fullmatch(title)
            or segment.get("boundary")
            or segment.get("parallelGroup")
            or any(segment.get(k, "") != a.get(k, "") for k in ("station", "groupId"))
            or (prev and order[prev["segmentIds"][-1]] >= first - 1)
            or not any(
                e["actionConcept"] == "hold"
                and not e["standalone"]
                and e["executionStatus"] == "完成"
                and not e.get("parallelGroup")
                and (not a["hand"] or not e["hand"] or a["hand"] == e["hand"])
                for e in ledger.by_id.get(sid, ())
            )
        ):
            return False
        prev = None
    else:
        return False
    device = _DEVICE.search(title)
    if (
        not device
        or _PART.search(title)
        or carrying(title)
        or state(title) != "完成"
        or re.search(
            "料筐|行李|推车|小车|箱子|工具|袋|零件|装卸|拆|脱手|放下|搬运", title
        )
        or _DEVICE.search(lead)
        and _DEVICE.search(lead)[0] not in title
    ):
        return False
    if prev:
        row = _join(prev, a)
    else:
        row = a
        row["fragments"].insert(0, (sid, title))
        row["segmentIds"].insert(0, sid)
        row["sourceText"] = title + "\n" + row["sourceText"]
        row["hand"] = row["hand"] or next(
            (s for s in ("左手", "右手", "双手") if s in title), ""
        )
    _button(row, evidence_text(row), "操纵", device[0], True)
    row["linkBasis"] = "已握持控制件，解除锁定和连续选位共用一次控制"
    return bool(prev)


def _composite_controls(facts, order, ledger):
    ids = tuple(order)
    result = []
    for a in facts:
        if _detent_path(a, result, order, ledger, ids):
            continue
        t = evidence_text(a)
        if (
            not a.get("manualFields")
            and not a.get("parallelGroup")
            and not a.get("boundary")
            and a.get("actor") != "机器人"
            and state(t) == "完成"
            and (combination := combined_selection(t))
        ):
            _button(a, t, "操纵", combination["device"], True)
            a["object"] = combination["device"]
            a["target"] = re.sub(r"^.*(?:到|至|入)", "", t)
            a["linkBasis"] = "按入或提拉并旋至同一控制件的工作档位"
        elif (
            not a.get("manualFields")
            and not a.get("parallelGroup")
            and not a.get("boundary")
            and a.get("actor") != "机器人"
            and a["actionFamily"] in ("A", "B", "P", "Z", "")
            and state(t) == "完成"
            and not (_PART.search(t) or carrying(t))
        ):
            if (dial := _DIAL_TO.fullmatch(t)) and len(
                list(_DEVICE.finditer(dial["control"]))
            ) == 1:
                _button(a, t, dial["move"], dial["control"], _selection_force(t))
                a.update(object=dial["control"], target=dial["goal"])
            elif a["actionFamily"] != "B":
                _held_selection(a, t, ledger, order, result[-1] if result else None)
                t = evidence_text(a)
        if (
            not a.get("manualFields")
            and not a.get("parallelGroup")
            and not a.get("boundary")
            and a.get("actor") != "机器人"
            and a["actionFamily"] in ("A", "P", "B", "Z", "")
            and _disengage(t)
            and state(t) == "完成"
        ):
            _button(a, t, "操纵", _DEVICE.search(t)[0], True)
            a["object"] = _DEVICE.search(t)[0]
        if not result:
            result.append(a)
            continue
        p = result[-1]
        x, q = evidence_text(p), evidence_text(a)
        if (
            _PULL_TO_UNLOCK.fullmatch(x)
            and _ENGAGE.fullmatch(q)
            and _adjacent(p, a)
            and 0 <= order[a["segmentIds"][0]] - order[p["segmentIds"][-1]] <= 1
            and all(
                not (
                    v.get("manualFields")
                    or v["parallelGroup"]
                    or v.get("boundary")
                    or v.get("actor") == "机器人"
                )
                and state(evidence_text(v)) == "完成"
                for v in (a, p)
            )
            and (lever := _DEVICE.search(x))
        ):
            _join(p, a)
            _button(p, evidence_text(p), "操纵", lever[0], True)
            p["object"] = lever[0]
            p["linkBasis"] = "同一控制杆的提拉与解锁属于选挡操作"
            continue
        # The unlocking stroke and its effect can form separate clauses.
        # Only look behind a single direction-only stroke for the controller.
        if (
            len(result) >= 2
            and re.fullmatch(
                r"(?:先|将其|把它|向上|往上|朝上|向外|往外){0,3}(?:提起|抬起|拉起|拉出|上提|按下|压下)",
                x,
            )
            and _ENGAGE.fullmatch(q)
            and not _DEVICE.search(q)
        ):
            grip = result[-2]
            hold = evidence_text(grip)
            if (
                _DECLARED.fullmatch(hold)
                and (device := _DEVICE.search(hold))
                and not _PART.search(hold)
                and not carrying(hold)
                and not re.search("料箱|行李|推车|搬动|箱子|取下|工具", hold)
                and not any(
                    r.get("manualFields")
                    or r.get("boundary")
                    or r.get("parallelGroup")
                    or r["actionFamily"] in ("H", "VA", "PROC", "K")
                    or r.get("actor") == "机器人"
                    or state(evidence_text(r)) != "完成"
                    for r in (grip, p, a)
                )
                and _adjacent(grip, p)
                and _adjacent(p, a)
                and _adjacent(grip, a)
                and 0 <= order[p["segmentIds"][0]] - order[grip["segmentIds"][-1]] <= 1
                and 0 <= order[a["segmentIds"][0]] - order[p["segmentIds"][-1]] <= 1
            ):
                _join(grip, result.pop())
                _join(grip, a)
                _button(grip, evidence_text(grip), "操纵", device[0], True)
                continue
        if (
            any(
                r.get("manualFields")
                or r.get("boundary")
                or r.get("actor") == "机器人"
                or r["actionFamily"] in ("H", "VA", "PROC")
                or r["evidence"] == "negated"
                for r in (a, p)
            )
            or not _adjacent(p, a)
            or (
                _PART.search(x)
                and not _disengage(x)
                and not (
                    p["actionFamily"] == "B"
                    and _ENGAGEMENT.search(x)
                    and _FOLLOW.fullmatch(q)
                    and (
                        _DECLARED.fullmatch(x.split("，")[0])
                        or _PULL_TO_UNLOCK.fullmatch(x.split("，")[0])
                    )
                )
            )
            or (
                _PART.search(q)
                and not (_DECLARED.fullmatch(x) and _ENGAGE.fullmatch(q))
            )
            or order[a["segmentIds"][0]] > order[p["segmentIds"][-1]] + 1
            and not (
                order[a["segmentIds"][0]] == order[p["segmentIds"][-1]] + 2
                and _GRIP_GAP.fullmatch(
                    ledger.segments[ids[order[a["segmentIds"][0]] - 1]]["text"]
                )
            )
        ):
            result.append(a)
            continue
        if (
            a["actionFamily"] == "B"
            and re.fullmatch(
                r"(?:先|同时|用力|向下|往里){0,2}(?:压下|按下|下压|上提|拉出|按入|压入)",
                x,
            )
            and re.fullmatch(
                r"(?:并|同时|再|随后|顺势)?(?:转动|旋转|扳动|拧动)[\w-]{0,14}(?:旋钮|开关|控制杆|手柄)",
                q,
            )
            and p["segmentIds"][-1] == a["segmentIds"][0]
            and not (p.get("parallelGroup") or a.get("parallelGroup"))
            and re.search(
                "同时|并|连续|组合", ledger.segments[a["segmentIds"][0]]["text"]
            )
            and state(q) == state(x) == "完成"
        ):
            _join(p, a)
            _button(p, evidence_text(p), "操纵", _DEVICE.search(q)[0], True)
            p["object"] = a["object"] or _DEVICE.search(q)[0]
            p["linkBasis"] = "按压与旋转共同作用于一个控制件，复核是否连贯操作"
            continue
        d = _DEVICE.search(x)
        if (
            len(result) >= 2
            and (note := _CONTACT.fullmatch(x))
            and _FOLLOW.fullmatch(q)
            and not p.get("parallelGroup")
            and not p.get("boundary")
            and state(x) == "完成"
        ):
            grasp = result[-2]
            lead = evidence_text(grasp)
            if (
                note["device"] in lead
                and _DECLARED.fullmatch(lead)
                and not grasp.get("manualFields")
                and not grasp.get("boundary")
                and all(_adjacent(grasp, v) for v in (p, a))
                and 0 <= order[p["segmentIds"][0]] - order[grasp["segmentIds"][-1]] <= 1
                and _select_one(grasp, a, lead, q, _DEVICE.search(lead))
            ):
                for event in ledger.linked(p):
                    event.update(standalone=False, relation="持续保持")
                _merge(grasp, result.pop(), False)
                continue
        if _select_one(p, a, x, q, d) or _one_path(p, a, x, q, d):
            continue
        contact = _CONTACT.match(q)
        held = bool(
            contact
            and d
            and not p.get("parallelGroup")
            and not a.get("parallelGroup")
            and p["actionFamily"] == "B"
            and (contact["device"] in x or contact["device"] == "控制件")
            and state(q) == "完成"
            and state(x) == "完成"
        )
        if held:
            tail = q[contact.end() :]
            if not tail or _FOLLOW.fullmatch(tail):
                if not tail:
                    for event in ledger.linked(a):
                        event.update(standalone=False, relation="持续保持")
                if a["actionFamily"] == "K":
                    a["issue"] = "；".join(
                        k for k in a["issue"].split("；") if k != "需要实际行走米数"
                    )
                    a["ruleHints"] = [
                        r for r in a["ruleHints"] if r not in ("K01", "K02")
                    ]
                _join(p, a)
                if tail:
                    _button(p, evidence_text(p), "操纵", d[0], True)
                continue
        if (
            not d
            or not _precise(x)
            and not _DECLARED.fullmatch(x)
            and not (p["actionFamily"] == "B" and _ENGAGE.fullmatch(q))
        ):
            result.append(a)
            continue
        if (
            (
                _DEVICE.search(q)
                and not (_ENGAGE.fullmatch(q) and _DEVICE.search(q)[0] in x)
            )
            or state(q) != "完成"
            or state(x) != "完成"
        ):
            result.append(a)
            continue
        combined = (
            (_DECLARED.fullmatch(x) or p["actionFamily"] == "B")
            and _ENGAGE.fullmatch(q)
        ) or (
            _ENGAGED.search(x)
            and _FOLLOW.fullmatch(q)
            and (
                re.search(
                    "顺势|同时|随即|保持|不松|不离|继续|连着|连贯|连续|接着|并|然后",
                    x + q,
                )
                or re.search("指定|档|挡|目标|刻度|限位|止点", q)
                and _precise(x)
                or (
                    a.get("parallelGroup")
                    and a["parallelGroup"] == p.get("parallelGroup")
                )
            )
        )
        if (
            not combined
            or _STOP.search(q)
            or re.search(
                "另一个|另件|别的|另一只|分别|同时用|另一手|松开|松手后", x + q
            )
        ):
            result.append(a)
            continue
        pg = a.get("parallelGroup") or p.get("parallelGroup")
        if pg:
            if (
                a.get("parallelGroup") != p.get("parallelGroup")
                or sum(r.get("parallelGroup") == pg for r in facts) != 2
                or re.search(r"左手.{0,20}右手|右手.{0,20}左手|双手分别", x + q)
            ):
                result.append(a)
                continue
            p["parallelGroup"] = ""
        _join(p, a)
        _button(p, evidence_text(p), "操纵", d[0], True)
    return result


_CONTINUED_GRIP = re.compile(
    r"(?:[左右]手|手指|手|始终|全程|仍|还是|仍然|一直|继续){0,3}(?:保持|仍然|始终|一直|继续|仍)(?:握住|捏住|抓握|握持|握紧|捏着|抓住|控制|不离手|不放手|不松手|接触|夹持)(?:不放|不变|同一手柄|同一控制件)?"
)
_CONTROL_COUNTED = re.compile(
    rf"(?:操作员|作业员|工人|操作者|用|操作者用|以|[左右]手|[左右]脚|右手食指|左手食指|食指|手指|脚|脚尖|拇指|原位|在原位|连|连续|重复|再|先|依次){{0,4}}(?:操作|操纵|触动|触发|踏动|踏|点按|点击|按压|按下|压下|压)(?P<device>[^，。；]{{1,16}}?)(?:连续|共|共计|了|重复|总计|一共|反复){{0,2}}(?P<n>{NUM})(?:下|次)"
)
_OUTCOME = re.compile(
    r"(?:以便|以|使|让|用以|用于|来|从而)?(?:启动|起动|停止|开启|关闭|开动|复位)(?:了)?[\w-]{0,8}(?:机床|冲床|车床|机械|压力机|钻床|设备|机器|工装|装置|机构|电机|系统|输送带|生产线|气缸|转台|程序|循环|台架|风扇|机|泵)"
)


def direct_consequence(q):
    """Only an unbroken control predicate and equipment result share a head."""
    d = _DEVICE.search(q)
    if not d or not _ACT.search(q[: d.start()]):
        return False
    effect = q[d.end() :]
    if not (
        _OUTCOME.fullmatch(effect)
        or re.fullmatch(
            r"(?:以便|使|使得|让|从而|令|带动|促使)(?:设备|机械臂|输送带|工装|机器|机构|系统|程序|装置|机床|冲床|气缸|电机|控制器|[\w-]{1,8}?(?:机|泵|灯|阀|气缸|台|仪器?|装置|控制器|系统|机构))"
            r"(?:自动|自行|开始|立即|随即)?(?:启动|起动|动作|复位|关闭|停止|开启|回位|上升|下降|运转|运行|夹紧|松开|亮起|点亮|熄灭|停机)",
            effect,
        )
    ):
        return False
    return not (
        _DEVICE.search(q[d.end() :])
        or _PART.search(q[: d.start()])
        or re.search(
            "再|后又|另|第二|接着|然后|随后|独立|检查|发现|见到|待机|分别|依次|新的|并按|上有",
            q,
        )
    )


def _held_control(a, q, ledger):
    """Find the immediately preceding suppressed grip within this evidence."""
    sid = a["segmentIds"][0]
    seg = ledger.segments[sid]["text"]
    pos = seg.find(q)
    if pos <= 0:
        return ""
    for event in reversed(ledger.by_id.get(sid, ())):
        quote = event["quote"]
        if event["evidenceSpan"][1] > pos:
            continue
        if (
            event["standalone"]
            or event["executionStatus"] != "完成"
            or event["actionConcept"] != "hold"
            or event.get("parallelGroup")
        ):
            break
        if (
            a.get("hand")
            and event["hand"]
            and a["hand"] != event["hand"]
            or _PART.search(quote)
            or not _DEVICE.search(quote)
        ):
            break
        if re.fullmatch(
            r"(?:[，,。；]|再|先|随即|随后|紧接着|就|并|然后|\s){0,4}",
            seg[event["evidenceSpan"][1] : pos],
        ):
            return quote
        break
    return ""


_SEQUENTIAL_KEYS = re.compile(
    r"(?:[左右]手|用手|手指|操作员|伸手){0,2}(?:依次|先后|分别|逐个)"
    r"(?P<verb>按下|单击|点击|轻触|点按|按动|按)"
    r"(?P<first>[\w-]{1,12}?)(?:和|与|及|、)(?P<second>[\w-]{1,12}?)"
    r"(?P<pair>(?:两|2)个?(?:不同的?|独立的?)?(?:按钮|按键|开关))?"
    r"(?:，?各(?:按|按下|点|点击|操作)?(?:一|1)(?:次|下))?"
)
_KEY = re.compile(r"(?:按钮|开关|电钮|按键|键|钮)$")
_EACH_ONCE = re.compile(
    r"(?:各|每(?:个|只)?(?:按键|键|按钮|开关|电钮)(?:都|均)?(?:只|仅)?)(?:按|按下|点|点击|操作)?(?:一|1)(?:次|下)"
)


def _distribute_keys(actions, order):
    """Two named controls in order are two operations, not a repeated key.
    Preserve two source intervals. Never distribute simultaneous control,
    an unspecified list, different counts or additional engagement strokes.
    """
    from copy import deepcopy

    result = []
    count_note = None
    for i, a in enumerate(actions):
        if (
            len(result) >= 2
            and _EACH_ONCE.fullmatch(evidence_text(a))
            and all(
                b["actionFamily"] == "B"
                and b["quantity"] in (1, None)
                and b.get("object")
                and _KEY.search(b["object"])
                and _adjacent(b, a)
                and not b.get("parallelGroup")
                and not b.get("manualFields")
                for b in result[-2:]
            )
            and result[-2]["object"] != result[-1]["object"]
            and not a.get("manualFields")
            and not a.get("parallelGroup")
            and 0
            <= order[a["segmentIds"][0]] - order[result[-1]["segmentIds"][-1]]
            <= 1
        ):
            _merge(result[-1], a, False)
            continue
        if count_note == i:
            _merge(result[-1], a, False)
            continue
        if (
            a["actionFamily"] != "B"
            or not a["fragments"]
            or len(a["fragments"]) != 1
            or a.get("parallelGroup")
            or a.get("manualFields")
            or a.get("boundary")
            or a["evidence"] == "negated"
            or a["actor"] == "机器人"
            or a["quantity"] not in (None, 1)
        ):
            result.append(a)
            continue
        sid, q = a["fragments"][0]
        match = _SEQUENTIAL_KEYS.fullmatch(q)
        if (
            not match
            or state(q) != "完成"
            or _precise(q)
            or re.search(
                "一起|同时|同一|同步|并|轮流|联动|多次|重复|组合|双手|两手|后再|分别用|[次下]再",
                q,
            )
        ):
            result.append(a)
            continue
        first, second = match["first"], match["second"]
        if match["pair"]:
            suffix = _KEY.search(match["pair"])[0]
            first += "" if first.endswith(suffix) else suffix
            second += "" if second.endswith(suffix) else suffix
        if (
            first == second
            or not (_KEY.search(first) and _KEY.search(second))
            or re.search("取出|再按|检查|另行|各按|共按", first + second)
        ):
            result.append(a)
            continue
        right = deepcopy(a)
        for row, site, phrase in (
            (a, first, q[: match.end("first")]),
            (right, second, q[match.start("second") :]),
        ):
            row.update(
                fragments=[(sid, phrase)],
                object=site,
                target="",
                quantity=1,
                verb=match["verb"],
                standardDescription=f"{row['hand']}{match['verb']}{site}一次。",
                evidence="uncertain",
                linkBasis="按原文顺序，两个不同控制件各操作一次，分别计量",
            )
            row["assumptions"].append("请核实为分次操作及各自的距离")
        if i + 1 < len(actions):
            extra = actions[i + 1]
            if (
                _EACH_ONCE.fullmatch(evidence_text(extra))
                and _adjacent(right, extra)
                and not any(
                    extra.get(k) for k in ("boundary", "parallelGroup", "manualFields")
                )
                and 0 <= order[extra["segmentIds"][0]] - order[sid] <= 1
            ):
                count_note = i + 1
        result.extend((a, right))
    return result


def bind_controls(facts, ledger):
    """Join a single control intention. Repeats are left to professional.split_control."""
    out = []
    ids = tuple(ledger.segments)
    order = {sid: i for i, sid in enumerate(ids)}
    facts = _composite_controls(facts, order, ledger)

    def allowed(a):
        return not (
            a.get("manualFields")
            or a.get("parallelGroup")
            or a.get("boundary")
            or a.get("actor") == "机器人"
            or a["evidence"] == "negated"
            or a["actionFamily"] in ("H", "VA", "PROC")
        )

    for a in facts:
        q = evidence_text(a)
        if carrying(q):
            if a["actionFamily"] == "B" and re.search(
                "移至|移到|推到|推至|拉到|拉至|搬到|搬至", q
            ):
                a.update(
                    actionFamily="P",
                    verb="移放",
                    evidence="uncertain",
                    ruleHints=["P01"],
                )
                a["parameters"].pop("类型", None)
                a["assumptions"].append(
                    "把手用于移动载荷，核实是否需要另计取得控制或行走"
                )
                apply_facts(a, q)
            out.append(a)
            continue
        if allowed(a) and state(q) == "完成":
            prior = out[-1] if out else None
            if (
                prior
                and prior["actionFamily"] == "B"
                and allowed(prior)
                and _adjacent(prior, a)
                and _FOLLOW.fullmatch(q)
                and not _DEVICE.search(q)
                and not _STOP.search(q)
                and _ENGAGED.search(evidence_text(prior))
                and order[a["segmentIds"][0]] - order[prior["segmentIds"][-1]] == 2
            ):
                sid = ids[order[a["segmentIds"][0]] - 1]
                gap = ledger.segments[sid]
                if (
                    not gap.get("boundary")
                    and not gap.get("parallelGroup")
                    and all(
                        gap.get(k, "") == a.get(k, "") for k in ("groupId", "station")
                    )
                    and (
                        not gap.get("hand")
                        or not a.get("hand")
                        or a["hand"] == gap["hand"]
                    )
                    and _CONTINUED_GRIP.fullmatch(gap["text"])
                ):
                    prior["segmentIds"].append(sid)
                    prior["fragments"].append((sid, gap["text"]))
                    prior["sourceText"] += "\n" + gap["text"]
                    _join(prior, a)
                    _button(prior, evidence_text(prior), "操纵", prior["object"], True)
                    continue
            if (
                prior
                and allowed(prior)
                and _adjacent(prior, a)
                and order[a["segmentIds"][0]] <= order[prior["segmentIds"][-1]] + 1
            ):
                previous = evidence_text(prior)
                if (
                    (reach := _CONTROL_REACH.fullmatch(previous))
                    and (dev := _DEVICE.search(reach[1]))
                    and re.fullmatch(
                        rf"(?:然后|再次|再|接着|直接|随即|用力|轻轻|马上|继续){{0,3}}(?:按下?|点按|踩下?|压下|触动|轻点|轻触|点|点压|点击|拍下|点一下|按动|拨动|扣动)(?:了|动)?(?:{NUM}(?:下|次))?(?:它|其|后者|该键|此键|这个|前述按键|(?:该|此|那个|同一)?{re.escape(dev[0])})?",
                        q,
                    )
                    and not re.search(
                        "另一只手|新的|取出|放入|按下|启动了|手持", reach[1]
                    )
                ):
                    prior["quantity"] = a["quantity"]
                    _join(prior, a)
                    prior["object"] = reach[1][: dev.end()]
                    prior.update(verb=a.get("verb") or "操纵", target="")
                    _button(prior, evidence_text(prior), "操纵", dev[0])
                    continue
                if prior["actionFamily"] == "B" and (dev := _DEVICE.search(previous)):
                    if (
                        a["actionFamily"] == "B"
                        and not prior.get("issue")
                        and not a.get("issue")
                        and prior.get("quantity") in (None, 1)
                        and additional_count(previous + "，" + q)
                    ):
                        # Keep first and additional quantities distinct until
                        # split_control assigns the correct execution types.
                        _merge(prior, a, False)
                        continue
                    if (
                        _ENGAGED.search(previous)
                        and _FOLLOW.fullmatch(q)
                        and not _DEVICE.search(q)
                    ):
                        # A stated continuous hold can be an unbilled event
                        # sharing the same source segment with the final throw.
                        sid = a["segmentIds"][0]
                        segment = ledger.segments[sid]["text"]
                        at = segment.find(q)
                        lead = segment[:at].strip("，,。； ") if at > 0 else ""
                        if _CONTINUED_GRIP.fullmatch(lead):
                            a["fragments"].insert(0, (sid, lead))
                            _join(prior, a)
                            _button(prior, evidence_text(prior), "操纵", dev[0], True)
                            continue
                    if _CONTINUED_GRIP.fullmatch(q) and _ENGAGED.search(previous):
                        _merge(prior, a, False)
                        continue
                    if (
                        _OUTCOME.fullmatch(q)
                        and not _DEVICE.search(q)
                        and _ACT.search(previous)
                        and not re.search("再|后又|另一|第二|接着|然后|随后|另行", q)
                        and re.match("以|使|让|来|用", q)
                    ):
                        _merge(prior, a, False)
                        prior["linkBasis"] = (
                            "按动控制件和该设备启动或停止的结果共用一次操纵"
                        )
                        continue
                    if (
                        re.search(r"手轮|曲柄", previous)
                        and re.search(r"圈|整转|整周", previous)
                        and re.fullmatch(
                            rf"(?:手轮|曲柄)?直径(?:为|约)?\s*{NUM}\s*(?:cm|厘米|毫米|mm)",
                            q,
                            re.I,
                        )
                    ):
                        _merge(prior, a, False)
                        continue
                    if (
                        repeated_control(prior, previous) or additional_count(previous)
                    ) and (
                        _MANUAL_REPEAT.fullmatch(q)
                        or _RETURN_CONDITION.fullmatch(q)
                        or DIRECTION.fullmatch(q)
                    ):
                        _merge(prior, a, False)
                        continue
            if (
                (cnt := _CONTROL_COUNTED.fullmatch(q))
                and (dev := _DEVICE.search(cnt["device"]))
                and not _PART.search(cnt["device"])
            ):
                _button(a, q, "操纵", dev[0])
                a["object"] = cnt["device"]
                put(a, "quantity", number(cnt["n"]))
            if _ENGAGE.fullmatch(q) and (held := _held_control(a, q, ledger)):
                a["fragments"].insert(0, (a["segmentIds"][0], held))
                a["object"] = _DEVICE.search(held)[0]
                _button(a, q, "操纵", a["object"], True)
                q = evidence_text(a)
        if not allowed(a) or _PART.search(q) or state(q) != "完成":
            out.append(a)
            continue
        p = out[-1] if out else None
        if (
            p
            and p["actionFamily"] == "B"
            and _adjacent(p, a)
            and not a.get("boundary")
            and _DIRECTION_NOTE.fullmatch(q)
            and repeated_control(p, evidence_text(p))
        ):
            # A spring-return response can be excluded independently as a
            # machine event. Cross this gap only for a stroke description.
            delta = order[a["segmentIds"][0]] - order[p["segmentIds"][-1]]
            if delta == 2:
                gap = ledger.segments[ids[order[a["segmentIds"][0]] - 1]]
                if not gap.get("boundary") and AUTO_RETURN.fullmatch(gap["text"]):
                    _merge(p, a, False)
                    continue
        if (
            not p
            or not allowed(p)
            or not _adjacent(p, a)
            or _STOP.search(q)
            or order[a["segmentIds"][0]] > order[p["segmentIds"][-1]] + 1
        ):
            p = None
        x = evidence_text(p) if p else ""
        if p and _PART.search(x):
            p = None
        d = _DEVICE.search(q)
        act = _ACT.search(q)
        if p and p["actionFamily"] == "B":
            if (
                repeated_control(p, x)
                and (
                    AUTO_RETURN.fullmatch(q)
                    or _DIRECTION_NOTE.fullmatch(q)
                    or re.fullmatch(
                        r"(?:并|再|接着|然后|跟着)(?:松开|抬起|抬回|回位|返回原处)", q
                    )
                    and re.search(
                        r"(?:每次|每一下).{0,12}(?:按下|压下|踩下|按|踩|踏)$", x
                    )
                    or re.match("每次|每一下|各次|后面|每个循环", q)
                    and _CONTROL_HAND.search(q)
                    or _CONTROL_HAND.search(x)
                    and re.fullmatch(
                        "回到原位|回到原点|回到起点|返回原处|回到原高度|回至初始位置|回到初始位置|回到起始位置|回至起始位置|回到起始高度|回到起始点|回到起始位|回到原来位置",
                        q,
                    )
                )
                and not re.search("另外|起身|换手|第二个|其它|别的|不同|再走", q)
            ):
                _merge(p, a, False)
                continue
            if (
                re.search(r"解锁|解除锁定|先压下|啮合|脱开|解扣", x)
                and (
                    re.search("顺势|同时|随即|保持|不松|继续|连着|接着|并|然后", x + q)
                    or (
                        _ENGAGE.fullmatch(x)
                        and _DEVICE.search(p["object"])
                        and _FOLLOW.fullmatch(q)
                    )
                )
                and (
                    _FOLLOW.fullmatch(q)
                    or re.fullmatch(
                        r"(?:接着|顺势|继续|并|同时|随即|紧接着|随后|再){0,3}(?:向[上下左右前后内外])?(?:旋转|旋|转动|推动|扳动|滑动|扳|转|拉|推|拨)(?:到|向|入|至)[^，。；]{1,9}(?:位|档|挡|位置|底|头|上限|下限)",
                        q,
                    )
                )
                and not _DEVICE.search(q)
            ):
                _join(p, a)
                _button(p, evidence_text(p), "操纵", p["object"] or "控制件", True)
                continue
        if (
            not p
            and (a["actionFamily"] == "B" or _ENGAGE.fullmatch(q))
            and not d
            and _precise(q)
        ):
            # A preceding unbilled control grip can name the following command.
            k = order[a["segmentIds"][0]]
            if k > 0:
                sid = ids[k - 1]
                ctx = ledger.segments[sid]
                lead = ctx["text"]
                prior = _DEVICE.search(lead)
                if (
                    prior
                    and prior.end() == len(lead)
                    and re.search("握住|抓住|握紧|手扶|握着|扶着", lead)
                    and not _PART.search(lead)
                    and state(lead) == "完成"
                    and not ctx.get("boundary")
                    and _adjacent(
                        a,
                        {
                            "actor": ctx.get("actor", ""),
                            "hand": ctx.get("hand", ""),
                            "station": ctx.get("station", ""),
                            "groupId": ctx.get("groupId", ""),
                        },
                    )
                    and not any(e["standalone"] for e in ledger.by_id.get(sid, ()))
                ):
                    a["object"] = prior[0]
                    _button(a, q, "操纵", prior[0], True)
                    a["assumptions"].append(
                        "依据上一片段的握持动作补全控制件，请核实中途未换手"
                    )
        if p and _reach(x) and carrying(x + "，" + q) and a["actionFamily"] == "P":
            _merge(a, p, False)
            a["linkBasis"] = "握住搬运对象的把手并移动载荷，不视为设备控制"
            a["assumptions"].append("核实是否有独立取物及行走")
            a["fragments"].sort(
                key=lambda f: (order[f[0]], ledger.segments[f[0]]["text"].find(f[1]))
            )
            out[-1] = a
            continue
        if p and (d0 := _DEVICE.search(x)) and not _PART.search(x):
            if p["actionFamily"] == "B" and not d:
                repeated = repeated_control(p, x) or re.search(
                    rf"(?:按|踩|拨|扳|拉|推|扣)了?(?:{NUM})下", x
                )
                if repeated and re.fullmatch(
                    rf"(?:(?:手指|指尖|食指|手|脚|每次|后续|按钮|踏板|每次手指|实际|单次|往返|一个循环|按压){{1,4}})(?:行程|路程|移动距离)(?:是|约|为)?{_PATH.pattern}",
                    q,
                    re.I,
                ):
                    # Do not overwrite the first reach with a subsequent stroke.
                    _merge(p, a, False)
                    continue
                if repeated and re.fullmatch(
                    rf"(?:后(?:续)?)?(?:{NUM}次)?每(?:次|一下)|(?:每次|后续)?(?:只|均|都)?(?:按|踩|拨|压)(?:一|同一)个?方向",
                    q,
                ):
                    _merge(p, a, False)
                    continue
                if re.fullmatch(
                    r"(?:同一|同一个|同一只)(?:控制件|开关|按钮|手柄|拨杆)(?:连续|连贯|不间断|一气|连续操作)(?:操作|完成|做完|完成操作)",
                    q,
                ):
                    _merge(p, a, False)
                    if _precise(x):
                        _button(p, evidence_text(p), p["verb"], d0[0], True)
                    continue
                if re.fullmatch(
                    r"(?:再|并|顺势|同时|接着|不松手|连续|连着|随即){1,3}(?:向[左右前后上下])?(?:扳|压|拉|按|转|推|拨|旋)(?:到|至|向|动至|入|进).{0,8}(?:位|档|挡|端|底|头|极限)",
                    q,
                ) and re.search(r"压|按|解锁|脱开|啮合|拉起|连续|组合", x):
                    _join(p, a)
                    _button(p, evidence_text(p), "操纵", d0[0], True)
                    continue
            if (
                p["actionFamily"] == "B"
                and not d
                and (
                    _NOTE.fullmatch(q)
                    or _REQUIREMENT.fullmatch(q)
                    or _CONDITION.fullmatch(q)
                    and _precise(q)
                    or (p["quantity"] or 0) > 1
                    and (_REBOUND.fullmatch(q) or _STROKE_NOTE.fullmatch(q))
                )
            ):
                if a["actionFamily"] == "K" and _REBOUND.fullmatch(q):
                    a["issue"] = "；".join(
                        x for x in a["issue"].split("；") if x != "需要实际行走米数"
                    )
                _join(p, a)
                if _precise(q):
                    _button(p, evidence_text(p), p["verb"], d0[0], True)
                continue
            if (
                not d
                and act
                and _reach(x)
                and not re.search(r"取|拿|松开|移开|换手|新|其他|走|装入", q)
            ):
                p["quantity"] = a["quantity"]
                _join(p, a)
                _button(p, evidence_text(p), act[0], d0[0])
                continue
            if _reach(x) and not d and _SERIES.search(q) and _CONTINUOUS.search(q):
                p["quantity"] = a["quantity"]
                _join(p, a)
                _button(p, evidence_text(p), "操纵", d0[0], True)
                continue
        if p and d and act and _REACH_AGAIN.fullmatch(x):
            _join(p, a)
            _button(p, evidence_text(p), act[0], d[0])
            continue
        if d and p and not _DEVICE.search(x) and not _PART.search(x):
            if (
                hit := re.fullmatch(
                    r"(?:直接|轻轻|用手|再|食指|用右手|用左手|先|连续){0,3}(扣动|按下|踩下|点按|拨动|扳动|转动)",
                    x,
                )
            ) and re.fullmatch(
                rf"(?:{NUM}(?:次|下))?(?:开关|扳机|按钮|按键|踏板|拨杆|旋钮)", q
            ):
                p["quantity"] = (
                    a["quantity"] if a["quantity"] is not None else p["quantity"]
                )
                _join(p, a)
                _button(p, evidence_text(p), hit[1], d[0])
                continue
            if (
                _EMPTY_HAND.fullmatch(x)
                and act
                or (
                    _SERIES.search(x)
                    and _CONTINUOUS.search(x)
                    and d.end() == len(q)
                    and not act
                )
            ):
                a["quantity"] = (
                    a["quantity"] if a["quantity"] is not None else p["quantity"]
                )
                p["quantity"] = a["quantity"]
                _join(p, a)
                _button(p, evidence_text(p), act[0] if act else "操纵", d[0])
                continue
        if (
            d
            and act
            and not re.search(
                "夹持|待装|处于|装到|拆下|拆掉|取一|扫描条码|离开|靠近|伸向|生产|焊接|剪断|供货|作为|搬到|更换",
                q,
            )
        ):
            # An instruction to hold or take a tool by a handle is not B.
            if not re.search(
                r"(?:用|拿|持|取).{0,8}(?:扳手|锤子|螺丝刀|毛刷|工具|钢丝剪|夹钳)", q
            ):
                _button(a, q, act[0], d[0])
        out.append(a)
    out = _distribute_keys(out, order)
    # The device response was excluded by scope. Carry that evidence
    # onto its immediately preceding stroke, without creating a hand motion.
    for a in out:
        if a["actionFamily"] != "B" or not allowed(a):
            continue
        i = order[a["segmentIds"][-1]] + 1
        if i >= len(ids):
            continue
        sid = ids[i]
        ctx = ledger.segments[sid]
        note = ctx["text"]
        if (
            ctx.get("boundary")
            or ctx.get("parallelGroup")
            or any(a.get(k, "") != ctx.get(k, "") for k in ("groupId", "station"))
            or not AUTO_RETURN.fullmatch(note)
        ):
            continue
        previous = evidence_text(a)
        if (device := _DEVICE.search(note)) and device[0] not in previous:
            continue
        a["segmentIds"].append(sid)
        a["fragments"].append((sid, note))
        a["sourceText"] += "\n" + note
        a["linkBasis"] = (
            a.get("linkBasis") or "控制件响应与操作相连"
        ) + "，机构回位不另计人工动作"
    return out
