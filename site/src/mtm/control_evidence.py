"""Recognise a control stroke or short fastening, independently of its wording.

A bounded single-clause grammar protects the instrument, object and result
from being interpreted as a sequence of independent operations. It does not
encode anything or supply counts, hand distances or authorization to bill.
"""

import re
from .scope import state
from .semantic_facts import NUM

_DISTAL = r"手指|食指|拇指|中指|指尖|手腕|腕部"
_FINGER = rf"(?:(?:左手|右手|双手|两手)?(?:的)?(?:{_DISTAL}))"
_PREFIX = rf"(?:最后|随后|接着|再|重新)?(?:[左右双]手)?(?:(?:用|伸出)?{_FINGER})?"
_NOUN = r"[\w-]{0,18}?"
_CONTROL = (
    rf"{_NOUN}(?:按钮|开关|拨杆|踏板|扳机|(?<![平花轴斜楔关])键|(?<![纽扣螺衣锁紧])钮)"
)
_PRESS = r"按下|按压|压下|按动|拨动|推动|扳动|触按|点按|轻点|轻触|点压|扣动|踩下|点击|触动|碰按|拍按|踩踏|点一下|触一下|碰一下|轻触一下|点选|点触|连点|轻按|轻扣|扣下|踏下|连按|按(?!钮|键|照|要求|规定|顺序|图|标记|工艺|规程|程序|指示)"
_PRESS_AFTER = re.compile(
    rf"{_PREFIX}(?:用[左右]?[脚手]|用[左右]?脚尖|[左右]脚|手指|指尖)?(?P<sync>同时|同步)?(?:连续|连着|反复)?(?P<verb>{_PRESS})(?:一次|一下)?(?P<obj>{_CONTROL})(?:(?:共|连续|共计|总计)?{NUM}(?:次|下|回))?"
)
_PRESS_BEFORE = re.compile(
    rf"{_PREFIX}(?:把|将)(?P<obj>{_CONTROL})(?P<direction>向[上下左右前后])?"
    rf"(?P<verb>{_PRESS}|推|拨)(?P<end>(?:向|到|至)(?:[左右上下前后]侧?|第[一二三四五\d]档?格?))?"
)
# A control can be named before the stroke. Keep a qualified "点按"
# intact and require the operator to be acting *on* that control.
_AT_CONTROL = re.compile(
    rf"(?:{_PREFIX}|用同一(?:只|根)?(?:{_DISTAL}|手|脚))在(?:一个|同一只|同一个|同一)?"
    rf"(?:(?:不需(?:要)?|无需|不用)(?:重新)?定位的)?(?P<obj>{_CONTROL})(?:上|处)"
    rf"(?:原位|连续|反复|直接|重复|单向){{0,3}}(?P<verb>{_PRESS}|按|压|踩)(?:了)?(?:{NUM}(?:次|下|回))?"
)
_PANEL_TAP = re.compile(
    rf"(?:{_PREFIX})(?:直接|轻轻)?(?P<verb>点击|点按|点选|轻触|点|按下)(?:一下|一次)?"
    r"(?P<obj>(?:控制屏|触控屏|触摸屏|操作屏|显示屏|屏幕|人机界面|操作面板)(?:上|[左右]?[上下]角|中间|下方|侧边)?的?"
    r"[“‘「\"'][^，；。“”‘’\"'「」\n]{1,18}[”’」\"'](?:键|按钮|图标|控件|选项)?)"
)
_FASTENER = rf"{_NOUN}(?:螺母|螺钉|螺丝|螺栓|螺帽|锁环|锁帽|锁钮|固定帽|压帽|接头|盖)"
_TOOL = rf"(?:用(?P<tool>[\w-]{{0,6}}?扳手|螺丝刀))?"
_SHORT = r"(?:一下|一点|一次)"
_TURN = rf"(?P<stroke>(?:再|只)?(?:小幅|轻轻|稍微)?(?:扳动|转动|转|旋转)了?{_SHORT})?"
_RESULT = r"拧紧|旋紧|锁紧|紧固|拧松|旋松|松开"
_BEFORE = re.compile(
    rf"{_PREFIX}{_TOOL}{_TURN}(?:把|将)(?P<obj>{_FASTENER})(?:再|重新)?(?P<verb>{_RESULT})(?P<short>{_SHORT})?"
)
_AFTER = re.compile(
    rf"{_PREFIX}{_TOOL}(?:最后)?{_TURN}(?P<verb>{_RESULT})(?P<short>{_SHORT})?(?P<obj>{_FASTENER})(?P<tail>{_SHORT})?"
)
# An intervening separate predicate, scope change, repetition or new actor
# invalidates the single-purpose interpretation, even if a suffix matches.
_BREAK = re.compile(
    r"随后|然后|之后|接着|同时|分别|依次|并|再|正在|未|没有|不|准备|可能|多次|每次|反复|往复|移回|"
    r"按下|按动|按压|转动|拨动|松开|推动|拧紧|旋紧|拧松|扳动|检查|观察|取出|拿起|放到|放入|"
    r"左右手|右手|左手|\d+次|下一个|和|以及|[左右]边的另|额外施力|啮合|脱开|附加压力|精确控位|组合|复合"
)
_DISTAL_ONLY = re.compile(
    rf"^(?:{_PREFIX})(?:同时|同步)?(?=按|拨|扳|转|旋|推|把|将|调整|移动|移到|移至)"
)


def single_operation(text):
    if (
        not text
        or len(text) > 64
        or not re.search("按|压|拨|推|扳|拧|旋|紧|松|点|触|碰|踩|踏|扣", text)
        or state(text) != "完成"
    ):
        return None
    # Time or force conditions describe how the control was actuated.
    # They are not additional manipulations of another object.
    if "时" in text and (
        match := re.fullmatch(
            r"(.{1,26})时(?:须|必须|需|需要|要)(?:另行|另外|再)?(?:施加|加上|克服|增加)?(?:额外|附加)的?(?:压力|力|施力|用力)(?:(?:以|才能|来)?(?:使|让)?(?:它|其|机构)?(?:脱开|啮合|解锁|触发|压下))?",
            text,
        )
    ):
        if (m := _PRESS_AFTER.fullmatch(match[1])) and not _BREAK.search(m["obj"]):
            return "B", m["verb"], m["obj"], "组合", "", match[0][match.end(1) :]
    if m := _PANEL_TAP.fullmatch(text):
        return "B", m["verb"], m["obj"], "单一", "", ""
    if (
        m := _AT_CONTROL.fullmatch(text)
        or _PRESS_AFTER.fullmatch(text)
        or _PRESS_BEFORE.fullmatch(text)
    ):
        obj = m["obj"]
        if _BREAK.search(obj) or re.search(
            "按钮|开关|按键|拨杆|零件|装入|放上|是否|如果|未|有无|上面|离开|换掉|取来|取下|拿来|装配到|待装|零件|作为|朝向|取出|点触|点按|点击|轻触|换手|连点|再去|定位到|复查|核对",
            obj[:-2],
        ):
            return None
        sync = m.groupdict().get("sync")
        pair = re.search(r"两[个只枚]|2[个只枚]|左右", obj)
        if bool(sync) != bool(pair):
            return None
        verb = {"推": "推动", "拨": "拨动"}.get(m["verb"], m["verb"])
        method = "".join(
            m.groupdict().get(k) or "" for k in ("sync", "direction", "end")
        )
        return "B", verb, obj, "组合" if sync else "单一", "", method
    if m := _BEFORE.fullmatch(text) or _AFTER.fullmatch(text):
        if not (m["stroke"] or m["short"] or m.groupdict().get("tail")):
            return None
        if _BREAK.search(m["obj"]) or _BREAK.search(m["tool"] or ""):
            return None
        return (
            "Z",
            m["verb"],
            m["obj"],
            "固定或松开",
            m["tool"] or "",
            m["stroke"] or "",
        )
    return None


def refine_control(action, text):
    found = single_operation(text)
    if not found:
        return False
    family, verb, obj, kind, tool, method = found
    action.update(actionFamily=family, verb=verb, object=obj, tool=tool, method=method)
    action["ruleHints"].append(family + "01")
    # Keep the configured B subtype for an unqualified single operation.
    if kind != "单一":
        action["parameters"]["类型"] = kind
    return True


def location_only(text, control):
    """A nearby switch or a button housing is not itself the patient."""
    last = next(reversed(list(re.finditer(control, text))), None)
    if not last:
        return False
    return bool(
        re.match(
            r"(?:旁边?|附近|下方|上方|左右两侧|侧面|右侧|左侧|背面|边上|上|下)的.+|"
            r"(?:的)?(?:外壳|保护盖|盖板|底座|支架|面板|密封圈|盒|包装|固定螺钉)$",
            text[last.end() :],
        )
    )


def apply_body_distance(actions):
    """D01 applies only to the immediate finger/wrist action in the same operation."""
    for prev, a in zip(actions, actions[1:]):
        if prev["actionFamily"] != "K" or a["actionFamily"] not in ("P", "B", "Z"):
            continue
        if any(prev.get(k) != a.get(k) for k in ("station", "groupId")):
            continue
        if any(
            x.get("parallelGroup") or x.get("evidence") != "explicit" for x in (prev, a)
        ):
            continue
        if prev["issue"] not in ("", "需要实际行走米数", "核实台阶步数"):
            continue
        p = a["parameters"]
        if p.get("类型") == "固定或松开" or "距离档" in p or "距离cm" in p:
            continue
        if not a["fragments"] or a.get("repeatRole") == "following":
            continue
        text = a["fragments"][0][1]
        lead = _DISTAL_ONLY.match(text)
        if (
            not lead
            or not re.search(_DISTAL, lead[0])
            or re.search("伸手|手臂|前臂|伸臂|探身|够到", text)
        ):
            continue
        a["ruleHints"].append("D01")
