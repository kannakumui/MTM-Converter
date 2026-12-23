"""Resolve operator posture and independent visual goals from literal clauses."""

import math
import re
from copy import deepcopy

from .professional import evidence_text
from .scope import inspection_parts, state, mask_labels
from .semantic import (
    ACTOR,
    BEND,
    PICK,
    PLACE,
    PRESS,
    SIT,
    _body,
    _compatible,
    _merge,
    _set,
)
from .semantic_facts import NUM, number, put

_LEAD = rf"(?:(?:{ACTOR})|随后|然后|接着|最后|再|先|又|只|主动|单独|独立|停稳后|站稳后|到位后|到了以后|抵达后|到达后|结束后|完毕后|完成后|抬眼|低头|抬头|转头|用眼睛|用眼|目光|手停下后)*"
_POSE = re.compile(
    _LEAD + r"(弯下?腰|俯身|下蹲|蹲下|(?:[单双]膝)?跪下|坐下|"
    r"坐[到在][^，。；]{0,16}?(?:椅子?|凳子?|座位)上?)(.*)"
)
_RISE = re.compile(
    _LEAD + r"(?:(?:看|查|检查|读|操作)完后?|[一-龥]{1,5}前(?:又|再)?|随后|随即|又|再)?"
    r"(站起身?来?|站直(?:身体)?|直起(?:身子?|身体|腰)来?|直腰|直身|挺直(?:腰身?|身体|身子)|起身|起立)(?:后|随手|并|就|时|同时|的时候)?"
)
_STAIRS = re.compile(
    _LEAD + rf"(?:登上?|爬上?|上|迈上)({NUM})\s*(?:级|步|阶)"
    r"(台阶|楼梯|踏步|梯子)(?:(?:到|至)([^，。；]{1,16}))?"
)
_SIGHT = re.compile(
    _LEAD
    + r"(?:(?:松手|放手|放开|松开手指|放开手)后)?(?:目视)?(读取|读出|判读|阅读|读|目测|目检|查看|看一下|看|"
    r"观察|核对|比对|比较(?=[^，。；]{1,30}(?:是否|有无|一致|有差|相同|符合))|对比|检查|判断|辨认|辨读|辨别|核实|确认|查验|读下|认出|认读)(?!完|过|着|不清|不到|向|见)([^，。；]+)"
)
_QUESTION = re.compile(r"是否|有无|有没有|是不是|能否|([一-龥])[没不]\1")
_OTHER = re.compile(
    rf"{PICK}|{PLACE}|{PRESS}|对准|对齐|引导|瞄准|并将|随后|然后|伸手|走到|扫码"
)
_WIDTH = re.compile(rf"({NUM})\s*(?:位(?!置)|个?字符|个?字母|个?数字|个?汉字)")
_DEST = re.compile(
    r"(?:去|到|至|前往)?([^，。；]{1,16}?(?:台|区|工位|站|旁|边|处|入口|出口))"
)
_BATCH = re.compile(
    rf"每{NUM}(?:件|个|台|箱|批|盘|组)(?:才|就)?(?:做|执行|进行)?(?:一|1)(?:次|回)"
)


def _related(a, b):
    return (
        a
        and not a.get("parallelGroup")
        and not b.get("parallelGroup")
        and not a.get("boundary")
        and not b.get("boundary")
        and not b.get("manualFields")
        and not a.get("manualFields")
        and all(a.get(k) == b.get(k) for k in ("station", "groupId"))
        and _compatible(a, b)
        and len(b["segmentIds"]) == 1
        and (
            len(a["segmentIds"]) == 1
            or a["segmentIds"][-1] == b["segmentIds"][0]
            or (
                len(a["segmentIds"]) == 2
                and a["actionFamily"] == "K"
                and a["verb"] == "行走"
                and not a["target"]
            )
        )
    )


def _reset(a):
    # Discard only the competing interpretation. Keep the source, actor and frequency.
    a.update(
        object="",
        method="",
        origin="",
        target="",
        tool="",
        parameters={},
        ruleHints=[r for r in a["ruleHints"] if r == "L04"],
        issue="",
        evidence="explicit",
    )
    a["assumptions"] = [
        s for s in a["assumptions"] if not s.startswith(("「", "按独立执行"))
    ]


def _visual(a, text):
    match = _SIGHT.fullmatch(text)
    if not match or _OTHER.search(mask_labels(text)[match.start(2) :]):
        return False
    verb, obj = match.groups()
    reading = (
        "读" in verb
        or bool(
            re.search(
                "字母|字符|汉字|标识|编号|号码?|条码|数字|读数|示值|数值|刻度|代号|代码|字符|标牌|模号",
                obj,
            )
        )
        and verb in ("辨认", "检查", "看", "核对", "查看", "辨别", "查验", "认出")
    )
    negative_result = verb in (
        "核实",
        "判断",
        "检查",
        "确认",
        "目检",
        "核对",
        "查看",
        "观察",
    ) and re.search(
        r"^(?!未完成|没有完成|没有进行|失败|没有执行|未能)[^，。；]{1,17}(?:没有|未见|未出现|未发现|未突出|不合格|无缺陷|无异常|无划痕|无毛刺)",
        obj,
    )
    explicit_attribute = (
        verb in ("确认", "辨认", "辨别", "检查", "核对", "查看", "观察")
        and re.search("独立|单独|目视|逐个|仔细", text[: match.start(2)])
        and re.search(
            "颜色|色差|形状|状态|偏差|亮度|灯色|明暗|亮灭|方向|正反面|合格性|裂纹|外观",
            obj,
        )
    )
    if (
        not reading
        and not negative_result
        and not _QUESTION.search(obj)
        and not explicit_attribute
    ):
        return False
    if reading and re.match(r"码|卡器|数(?:为|是)|写器", obj):
        return False
    if a["actionFamily"] != "VA" or a["evidence"] != "explicit":
        _reset(a)
        item, attribute = inspection_parts(obj)
        _set(
            a,
            "VA",
            "读取" if reading else "目视检查",
            "V01",
            "独立视力控制",
            object=item,
            method=attribute,
        )
    if reading and (width := _WIDTH.search(obj)):
        count = number(width[1])
        if count > 0 and float(count).is_integer():
            put(a, "quantity", math.ceil(count / 3))
    return True


_BOW = re.compile(
    _LEAD
    + r"(?:(?:把|将)?(?:上半身|身体|身子|上身)(?:往下|向下)?(?:俯下|弯下|弯|俯)(?:来|去)?|欠身|俯下身子?|弓下腰|弯下身子?|猫下腰)(?:(?:避开|躲开|避让|让开)[^，。]{1,12})?"
)
_TURN = re.compile(
    rf"(?:[^，。；]{{1,14}}后)?(?:{_LEAD})(?:在原地|原地|身体|整个人|全身|身子|独立|单独|向左|向右|朝左|朝右|人|往左|往右){{1,4}}(?:转身|转过|转动|转体|转)了?(?:约)?{NUM}(?:度|°)(?:后停住|再停下|停下|停住|停稳|停顿)?"
)
_STEPS = re.compile(
    rf"(?:(?:{ACTOR})|负重|空手|逐级|逐阶|[一-龥]{{0,6}}(?:携带|抱着|扛着|提着|拿着|拎着|捧着|搬着|抱持|手持)[^，。；]{{1,26}}?)?"
    rf"(?:爬上?|走上|上|登上?|迈上|跨上|踏上|下|走下|下行|上行)(?:了)?({NUM})(?:级|阶|步)(?:的)?(?:阶梯|台阶|楼梯|梯子|铁梯|踏步|扶梯|木梯|石阶|直梯|楼梯台阶)(?:(?:到达?|抵达|至)([^，。；]{{1,14}}))?"
)
_STEP_INFO = re.compile(
    rf".{{0,20}}(?:有|共|共有|计|总共)?({NUM})(?:级|阶|步)(?:的)?(?:台阶|楼梯|阶梯|梯子|铁梯|木梯|石阶|直梯)"
)
_STEP_CLIMB = re.compile(
    _LEAD
    + r"(?:徒手|空手|逐级|逐阶|沿着|顺着|一步一步|直接|一阶一阶|一层一层){0,3}(?:上去|下去|走上去|爬上去|走下去|上楼|下楼|登上去|爬上|爬下|登到顶|走到底|走到顶)"
)
_STEP_DETAIL = re.compile(
    r"(?:(?:每|逐)(?:走|上|登)?(?:一)?(?:级|阶|步)(?:时)?(?:都)?(?:把)?(?:后脚|双脚|两脚)?(?:跟上|跟进|靠拢|合拢)?(?:并脚|并齐|并拢|站稳)|上到顶|下到底|登到顶|到达顶部|走到顶|上到平台|走到底)"
)
_BEND_PAIR = re.compile(r"(?:俯身弯腰|弯腰俯身|弯腰俯下身|屈膝下蹲|下蹲屈膝)")


_CROSSING = re.compile(
    _LEAD
    + rf"(?:人|工作人员|作业人员|该员工|这名员工|操作工人)?(?:穿过|走过|横穿|通过|穿越|横跨)(?:一段|一条|这段|这条)?(?:宽度为?|长约|长度为?|宽约|长|宽|约)?({NUM})\s*(米|m|厘米|cm)(?:宽|长)?(?:的)?"
    r"[^，。；]{0,6}?(?:过道|马路|道路|车道|走道|通道|走廊|车间|生产线|路面|厂房|人行道|平台|天桥|廊道|路段|甬道)(?:(?:到达|抵达|到|走到|至|来到)([^，。；]{1,12}))?",
    re.I,
)


def _recognize(a, text):
    if re.fullmatch(
        _LEAD
        + rf"(?:从[\w-]{{1,10}})?(?:徒步|向前|往前|空手|负重)?(?:前进|退后|退回|往后退)(?:了|约)?{NUM}\s*(?:米|m)(?:到(?:达)?[^，。；]{1, 12})?",
        text,
    ) and not _OTHER.search(text):
        _reset(a)
        _body(a, text, "行走")
        if "退" in text:
            a["method"] = "向后"
        a["linkBasis"] = "人员移动距离按实际行走路程处理"
    elif (cross := _CROSSING.fullmatch(text)) and not _OTHER.search(cross[3] or ""):
        _reset(a)
        _body(a, text, "行走")
        a["target"] = cross[3] or ""
        a["linkBasis"] = "操作者穿越明确长度或宽度的通行路径"
    elif _BOW.fullmatch(text) and not _OTHER.search(text):
        _reset(a)
        _body(a, text, "弯腰")
    elif _TURN.fullmatch(text) and not re.search(
        r"工件|手腕|手臂|转轴|车床|加工|工作台|平台|手轮|旋钮|把手|机器|机头|设备|电机|纸箱|工装|零件",
        text,
    ):
        _reset(a)
        _body(a, text, "转身")
    elif (
        (stair := _STEPS.fullmatch(text))
        and not _OTHER.search(stair[2] or "")
        and not re.search(
            "台阶高度|零件|取出|拿起|然后|接着|放下|搬到|先后",
            text.removeprefix("然后"),
        )
    ):
        _reset(a)
        _body(a, text, "上梯子" if re.search("梯子|铁梯|直梯|木梯", text) else "上台阶")
        a["target"] = stair[2] or ""
    elif (m := _STAIRS.fullmatch(text)) and not _OTHER.search(m[3] or ""):
        _reset(a)
        _body(a, text, "上梯子" if m[2] == "梯子" else "上台阶")
        a["target"] = m[3] or ""
    elif m := _POSE.fullmatch(text):
        pose, rest = m.groups()
        if rest:
            sid, _ = a["fragments"][0]
            sight = deepcopy(a)
            sight["fragments"] = [(sid, rest)]
            sight["actionFamily"] = ""
            if not _visual(sight, rest):
                return [a]
            a["fragments"] = [(sid, text[: m.start(2)])]
            a["quantity"] = None
        _reset(a)
        verb = "坐下" if pose.startswith("坐") else pose.replace("弯下腰", "弯腰")
        _body(a, pose, verb)
        if rest:
            return [a, sight]
    else:
        _visual(a, text)
    return [a]


_TRIP_LENGTH = re.compile(
    rf"(?:实际|总计)?(?:本段|共|合计|一共|行程|路程|行走距离|步行距离|这段路|全程|全长|距离)(?:一共|共|约|为|是|约为|长)?\s*({NUM})\s*(米|厘米|cm|m)",
    re.I,
)
_WALK_TO = re.compile(
    r"(?:(?:一直|直接|正好|恰好|刚好|就|沿途))?(?:走到|走至|行至|来到|抵达|到达|到|至)([^，。；]{1,16}?)(?:后|时|停下|站定)?"
)
_ROUTE = re.compile(
    r"(?:(?:往|朝|向|面向)[^，。；]{1,12}?(?:方向|那边|一侧)|(?:转过|绕过|经过)[^，。；]{0,10}?(?:弯道|转角|拐角|弯|路口)|沿[^，。；]{1,10}(?:通道|标线|过道|路线|走道))"
)


def _walk_detail(prev, a, first, text):
    """A measured trip can have separate route, length and destination
    fragments. Do not join another leg, two destinations or two lengths."""
    if (
        prev["actionFamily"] == "K"
        and prev["verb"] == "转身"
        and re.fullmatch(
            r"(?:转身|转体)?(?:明显|单独|独立|实际)?(?:(?:影响|占用|占去)(?:了)?(?:作业|操作|生产|工作)?时间|耗时)",
            text,
        )
    ):
        _merge(prev, a, False)
        prev["linkBasis"] = "补充说明转身占用独立时间"
        return True
    if (
        a["actionFamily"] == "K"
        and a["verb"] == "行走"
        and a.get("quantity")
        and (
            re.fullmatch(
                _LEAD
                + r"(?:从[^，。；]{1,14})?沿着?(?:地面|脚下|地上的?)?(?:划线|标线|地标|标记线|通道线路|导向线|引导线)",
                first,
            )
            or (
                prev["actionFamily"] == "K"
                and prev["quantity"] is None
                and re.fullmatch(
                    r"(?:一?边走一?边|走动中|行走中|行走时)(?:始终|一直|保持)?(?:抱牢|抱紧|握紧|握住|保持抓握|提着|抱着|抓牢|抓紧)(?:不放|它|工件|零件)?",
                    first,
                )
            )
        )
    ):
        _merge(a, prev, False)
        a["linkBasis"] = "行走的路径标识或持物状态，计该段实际路程"
        return "route"
    if prev["actionFamily"] == "K" and prev["verb"] == "行走":
        if (
            prev["quantity"]
            and not prev["target"]
            and a["actionFamily"] in ("K", "P", "")
            and a.get("quantity") is None
            and not re.search(
                r"随后|再|另|然后|接着|回程|之后|继续|重新|掉头|转身|第二|回走|往返|起身|绕行|又|先后|下一",
                a.get("sourceText", ""),
            )
            and (
                end := re.fullmatch(
                    r"(?:回到|回至|返回|走回|回|归至)([^，。；]{0,16})", text
                )
            )
            and not re.search(
                r"步行|行走|拿|放(?!(?:料|置)(?:台|架|站|区|口|间|点|位)$)|取(?![料件样货](?:台|架|站|区|口|间|点|位)$)|搬|按|用手|查|抬|握|穿|返回键|向[左右]|控制|转身|回到.*后|米|\dm|按钮",
                text,
            )
            and not re.search(
                r"到达|到位|停下|抵达|停住|停步|走到|走回|返回|转身|终点", first
            )
        ):
            prev["target"] = end[1] or "原处"
            _merge(prev, a, False)
            prev["linkBasis"] = "回程终点补足前述行走距离，未另述第二段行程"
            return True
        if (m := _TRIP_LENGTH.fullmatch(text)) and prev["quantity"] is None:
            distance = number(m[1]) / (100 if m[2].lower() in ("厘米", "cm") else 1)
            if not 0 < distance:
                return False
            prev["quantity"] = distance
            prev["issue"] = "；".join(
                x for x in prev["issue"].split("；") if x != "需要实际行走米数"
            )
            _merge(prev, a, False)
            prev["linkBasis"] = "行走距离取自同一段路径的补充说明"
            return True
        if (
            prev["quantity"]
            and not prev["target"]
            and a["actionFamily"] in ("", "K", "P")
            and (end := _WALK_TO.fullmatch(text))
            and not _OTHER.search(end[1])
            and not re.search(
                r"再次|另|下一|第二|走回|步行|再走|继续|随后|然后|重新|转身|上楼|下楼|伸手|按下|拿起|取出|停下后|放[置在到下入]|米|[0-9]m",
                text,
            )
        ):
            prev["target"] = end[1]
            _merge(prev, a, False)
            prev["linkBasis"] = "前文已给行走距离，后文补足该段终点"
            return True
    if (
        a["actionFamily"] == "K"
        and a["verb"] == "行走"
        and prev["actionFamily"] in ("", "P")
        and _ROUTE.fullmatch(first)
        and not re.search("转身|身体|度|放|拿|把|将|手|臂|零件|工件|推动|推车", first)
    ):
        a["method"] = "、".join(filter(None, (first, a["method"])))
        _merge(a, prev, False)
        a["linkBasis"] = "行走方向或途经路线不单列移放"
        return "route"
    return False


def refine_observations(facts):
    out, posture = [], None
    for a in facts:
        text = evidence_text(a)
        prev = out[-1] if out else None
        if _related(prev, a) and state(text) == "完成":
            first = evidence_text(prev)
            if trip := _walk_detail(prev, a, first, text):
                if trip == "route":
                    out[-1] = a
                continue
            if (
                prev["actionFamily"] == "VA"
                and re.fullmatch(
                    r"[^，。；]{0,16}?(?:都|均|位于|处于|在|属于){0,3}(?:同一|同一个|相同|一个)(?:正常)?(?:视野|视野范围|画面|视线范围|视区)(?:之?内|之?中)?(?:只|仅|仅需|只需|统一|一起|同时|一起只|只用|共)?(?:作|做|做出|进行)?(?:(?:判断|辨认|检查|辨别|确认|看|核实)(?:一次|一眼|1次)|(?:一次|1次)(?:判断|辨认|检查|辨别|确认|核实))",
                    text,
                )
                and not re.search(
                    "读|数值|字符|数字|逐[件一]|分别|多次|[四五六七八九十4-9]|\\d{2,}",
                    first,
                )
            ):
                _merge(prev, a, False)
                prev["quantity"] = 1
                prev["linkBasis"] = "原文明示同一视野的一次判断，核实是否还有独立检查项"
                continue
            if (
                prev["actionFamily"] in ("VA", "")
                and re.fullmatch(
                    r"(?:快速|抬眼|抬头|用眼|用眼睛|先|顺便|目光|眼睛|向上|低头){0,3}(?:看一眼|扫一眼|瞥一眼|看一下|目视|望向|看向|瞄一眼|注视|查看|观察)[^，。；]{1,28}",
                    first,
                )
                and re.fullmatch(
                    r"(?:以|来|并|再|接着|以便|从而|独立)?(?:判断|辨认|确定|确认|查看|辨别|分辨)(?:是否|有无|是|有没有|为|对不对|能否|仍|是不是|(?:其|表中|上面|其中|上方|标注|所示|显示|改版|版本|警告|日期){0,3}(?:标记|标识|编号|批号|版本|有效期|日期|型号|符号|字样|数字|窗口|文字|灯号|内容|读数|顺序)(?:是否|有无|有没有|是不是)).{1,20}",
                    text,
                )
                and not re.search(
                    "再|另|第二|下一个|不同|先后|独立|是否|有无|判断|确认|有没有|数字|读数|多次|分别|逐[项个]|核对|序号|编号|字符|批号|颜色|数值",
                    first,
                )
            ):
                _merge(prev, a, False)
                _reset(prev)
                _set(
                    prev,
                    "VA",
                    "目视检查",
                    "V01",
                    "独立视力控制",
                    object=re.sub(
                        r"^.*?(?:一眼|一下|目视|望向|看向|注视|查看|观察)", "", first
                    ),
                    method=text,
                )
                prev["linkBasis"] = "视线朝向和紧随其后的一次判断共同构成目视检查"
                continue
            if (
                prev["actionFamily"] == "K"
                and re.fullmatch(
                    r"(?:到达|走到|到|抵达|登上|爬到|至)[^，。；]{1,12}?(?:就|即|才|后|随即|便)?(?:停住|停下|停止|停|站好|站定|站稳)",
                    text,
                )
                and not re.search(
                    "再走|米|跨|取|拿|按下|迈|第二|另|额外|检查|观察", text
                )
            ):
                _merge(prev, a, False)
                prev["linkBasis"] = "说明同一步行或登高过程的终点"
                continue
        if (
            prev
            and (prev["actionFamily"] == "K" or _STEP_CLIMB.fullmatch(text))
            and all(prev.get(k) == a.get(k) for k in ("station", "groupId"))
            and not any(
                item.get("boundary")
                or item.get("manualFields")
                or item.get("parallelGroup")
                for item in (prev, a)
            )
            and _compatible(prev, a)
            and state(text) == "完成"
        ):
            last = evidence_text(prev)
            if (
                _STEP_CLIMB.fullmatch(text)
                and _STEP_INFO.fullmatch(last)
                and not re.search("走|上了|爬|登|迈|踩|跨|核对|检查", last)
            ):
                _merge(prev, a, False)
                _reset(prev)
                _body(prev, last, "上台阶")
                prev["linkBasis"] = "沿用紧邻说明中的台阶数"
                continue
            if (
                prev["actionFamily"] == "K"
                and prev["verb"] in ("上梯子", "上台阶")
                and _STEP_DETAIL.fullmatch(text)
            ):
                _merge(prev, a, False)
                continue
            if (
                prev["actionFamily"] == a["actionFamily"] == "K"
                and _BEND_PAIR.fullmatch(last + a["fragments"][0][1])
                and not re.search("直起|抬起|起身|再|又|重新", last)
            ):
                _merge(prev, a, False)
                prev["linkBasis"] = "同一姿态变化的连续表述"
                posture = None if len(a["fragments"]) > 1 else prev
                continue
        if posture and not _related(posture, a):
            posture = None
        if (
            len(a["fragments"]) != 1
            or a.get("manualFields")
            or a.get("parallelGroup")
            or a.get("actor") == "机器人"
            or a["evidence"] == "negated"
            or a["actionFamily"] in ("H", "PROC")
            or a["actionFamily"] in ("B", "P")
            and not (
                (
                    _CROSSING.fullmatch(text)
                    or _SIGHT.fullmatch(text)
                    and mask_labels(text) != text
                )
                and state(text) == "完成"
            )
        ):
            out.append(a)
            if a["actionFamily"] == "K":
                posture = None
            continue
        if (
            (rise := _RISE.fullmatch(text))
            and posture
            and state(text) == "完成"
            and not (posture["parameters"]["类型"] == SIT and "腰" in text)
        ):
            if (
                prev
                and prev is not posture
                and not prev["actionFamily"]
                and evidence_text(prev)
                in ("做完", "用完", "结束", "完毕", "操作完", "检查完", "看完")
                and _related(prev, a)
            ):
                _merge(posture, prev, False)
                out.pop()
            _merge(posture, a, False)
            posture["verb"] += "并" + rise[1]
            posture = None
            continue
        prev = out[-1] if out else None
        if _related(prev, a) and prev["actionFamily"] == "K":
            if (
                prev["verb"] == "行走"
                and (dest := _DEST.fullmatch(text))
                and (
                    text.startswith(("去", "到", "至", "前往"))
                    or evidence_text(prev).endswith(("到", "至"))
                )
                and not _OTHER.search(text)
            ):
                _merge(prev, a, False)
                prev["target"] = dest[1]
                continue
            if re.fullmatch(r"(?:给|为)[^，。；]{1,16}让位", text):
                _merge(prev, a, False)
                continue
        if (
            _related(prev, a)
            and prev["actionFamily"] == "VA"
            and not a["actionFamily"]
            and text in ("标记", "标志", "标识", "符号", "字样", "字符")
            and re.search(r"显示|印有|带有|出现|有无", prev["method"])
        ):
            prev["method"] += text
            _merge(prev, a, False)
            continue
        # The polarity of a queried property is separate from that of the inspection.
        question = _QUESTION.search(text)
        asserted = (
            text[: question.start()] if question and _SIGHT.search(text) else text
        )
        parts = _recognize(a, text) if state(asserted) == "完成" else [a]
        if a["actionFamily"] == "K":
            posture = (
                a
                if a["parameters"].get("类型") in (SIT, BEND) and not _RISE.search(text)
                else None
            )
        elif a["actionFamily"] == "VA" and _related(prev, a):
            if prev.get("frequency") and _BATCH.fullmatch(evidence_text(prev)):
                put(a, "frequency", prev["frequency"])
                a["ruleHints"].append("L04")
                _merge(prev, a, False)
                a.update(
                    {
                        key: prev[key]
                        for key in ("segmentIds", "fragments", "sourceText")
                    }
                )
                out.pop()
        out.extend(parts)
    return _observed_goals(out)


_OVERVIEW = re.compile(
    rf"(?:先|分别|依次|逐个|分开)?(?:用眼|目视|人工)?(?:看|查看|检查|核对|观察|查验|目检|检验|辨别|读取)(?:共|以下|这|下列)?"
    rf"(?P<count>{NUM})(?:个|只|张|项|处|点|种|组|块|条|片)(?P<obj>[^，。；]{{1,10}})"
)
_COUNT_GOALS = re.compile(
    rf"(?:从|针对|分|有)?(?P<count>{NUM})(?:个|项|处)?(?:不同的?|独立的?)?(?P<obj>位置|角度|方向|部位|项目|指示|目标|标志|标记|显示区|特征|要点|地方|方面)(?:要|需要|依次|分别|逐个|逐一){{0,2}}(?:检查|检验|确认|查看|观察|核对|查验|判断)(?:如下)?[：:]?"
)
_SUMMARY = re.compile(
    rf"(?:以上|合起来|总共|一共|合计|分别|两处|这里|两者)?(?:分成|分为|分|需分|共计|共)(?P<count>{NUM})(?:次|次独立|处|个)"
    r"(?:读出|读取|独立读取|判断|辨别|确认|核实|独立判断|目检|目视检查|查验|检查|观察)(?:完成|完毕)?"
)


_RESULT_NOTE = re.compile(
    r"(?:经|已|现|因此|从而|由此|结果|随即)?(?:确认|核实|判定|判断|核对|检查|观察|查看|比对)?"
    r"(?:无误|无问题|无异常|合格|不合格|通过|符合要求|符合标准|没有问题|没有异常|显示正常|一切正常)(?:之后|以后|后|时)?(?:另|再|便|又|先|才)?"
)
_DISTINCT_DISPLAYS = re.compile(
    rf"(?:依次|分别|逐一|逐个|逐项|单独)(?:目视)?(?:读取|查看|确认|核对|观察|检验|检查|读出|查验|目检|判读)"
    rf"[^，。；]{{0,16}}?({NUM})(?:个|块|只|处|台)(?:独立|不同|单独)的?"
    r"(?:表头|表盘|压力表|仪表|显示屏|显示器|指示器|窗口|显示窗|指示灯|灯|标识|位置|点位|焊点|接头|接缝|孔|部位|视窗|项目|测试点|标签)[^，。；]{0,16}"
)


def _overview_target(name, details):
    if any(name in d for d in details):
        return True
    # The detail normally shortens the class name (left/right windows,
    # upper/lower lamps). Require the declared kind in *every* detail.
    types = {
        "窗口": "窗",
        "指示灯": "灯",
        "指示表": "表",
        "仪表": "表",
        "显示屏": "屏",
        "显示器": "屏|显示",
        "表盘": "表",
        "刻度线": "刻度|线",
        "焊点": "焊点",
        "定位孔": "孔",
        "标记点": "点",
    }
    return name in types and all(re.search(types[name], d) for d in details)


_LOOK_TOWARD = re.compile(
    r"(?:[左右]手|作业员|先|然后|接着|随后|再|最后|于是|用眼|低头|抬眼|抬头|将|把){0,3}"
    r"(?:(?:移动|转移|移开|转动)(?:目光|视线|眼光)(?:到|至|向|看向)|(?:目光|视线|眼光|视野)(?:先|再|随后|慢慢)?(?:转移到|转至|移到|转向|移向|移至|投向|对着|对准|集中到|落在|停留在|放在|朝向|转到)|"
    r"(?:对照|参照|根据|对着|照着|比着))(?P<place>[^，。；]{1,16})"
)
_INSPECT_EACH = re.compile(
    r"(?:接着|然后|还要|分别|要|需要|进行|对|先){0,2}(?:逐[项一]检查|分项检查|分项核对|依次检验|分别查验|逐项核对|进行逐项检查|分开检查)"
    r"[^，。；]{1,14}"
)


def _inspect_prelude(row, following):
    """Gaze direction and comparison reference belong to the next check.
    For an unnumbered overview require a list of ordered decisions."""
    q = evidence_text(row)
    if not following or row.get("manualFields") or row.get("parallelGroup"):
        return False
    first = following[0]
    if (
        first["actionFamily"] != "VA"
        or not _related(row, first)
        or first.get("manualFields")
    ):
        return False
    if re.search(
        r"是否|有无|有没有|是不是|读|判断|检验结果|目测|核对后|检查完|检查后|分别对照|再对照|另行|独立",
        q,
    ):
        return False
    t = evidence_text(first)
    if _LOOK_TOWARD.fullmatch(q) and not re.search(
        r"再次|重新|复查|核对完|随后又|再核对|另一个", t
    ):
        return True
    if _INSPECT_EACH.fullmatch(q) and len(following) > 1:
        second = following[1]
        return (
            second["actionFamily"] == "VA"
            and _related(row, second)
            and first["sourceText"].startswith(("先", "第一", "首先"))
            and second["sourceText"].startswith(("接着", "然后", "再", "第二", "随后"))
            and all(_QUESTION.search(evidence_text(item)) for item in (first, second))
        )
    return False


def attach_guidance(facts, ledger, excluded):
    """Bind a V01-only fragment as evidence, never as another timed unit.

    Only a unique neighbour inside the same source and operator context
    is eligible. Leave parallel, manually bounded and uncertain cases alone.
    Explicit exclusions remain available to the evidence inspector.
    """
    from .scope import visual_guidance

    notes = [
        item
        for item in excluded
        if item.get("ruleIds") == ["V01"] and item.get("completion") == "伴随"
    ]
    if not notes:
        return
    segments = ledger.segments
    ids = list(segments)
    positions = {sid: i for i, sid in enumerate(ids)}
    by_segment = {}
    for a in facts:
        for sid in a["segmentIds"]:
            by_segment.setdefault(sid, []).append(a)
    for item in notes:
        sid = item["segmentId"]
        source = segments[sid]
        text = source["text"]
        if (
            sid in by_segment
            or text != item["quote"]
            or source.get("boundary")
            or source.get("parallelGroup")
            or not visual_guidance(text)
        ):
            continue
        i = positions[sid]
        following_first = not re.search("只是|仅|只有|之用|属于|作用|而已", text)
        for pos in (i + 1, i - 1) if following_first else (i - 1, i + 1):
            if not 0 <= pos < len(ids):
                continue
            k = ids[pos]
            if k.split("~")[0] != sid.split("~")[0]:
                continue
            other = segments[k]
            if any(
                source.get(f) != other.get(f) for f in ("station", "groupId")
            ) or other.get("boundary"):
                continue
            neighbours = by_segment.get(k, [])
            if len(neighbours) != 1:
                continue
            a = neighbours[0]
            if (
                a["actionFamily"] not in ("A", "P", "H", "Z", "B")
                or a.get("parallelGroup")
                or a.get("manualFields")
                or a.get("boundary")
                or source.get("hand")
                and a.get("hand")
                and source["hand"] != a["hand"]
            ):
                continue
            a["segmentIds"].append(sid)
            a["fragments"].append((sid, text))
            if "V01" not in a["ruleHints"]:
                a["ruleHints"].append("V01")
            break


def _observed_goals(rows):
    """Bind a preview/count to an explicit enumeration of visual targets.

    Require as many independent contiguous checks as the overview declares.
    Never deduplicate two actual checks solely because they share an object.
    """
    out = []
    count = 0
    for i, a in enumerate(rows):
        q = evidence_text(a)
        prev = out[-1] if out else None
        if (
            a.get("parallelGroup")
            or a.get("manualFields")
            or a.get("boundary")
            or a.get("evidence") == "negated"
        ):
            count = 0
            out.append(a)
            continue
        if _inspect_prelude(a, rows[i + 1 : i + 3]):
            first = rows[i + 1]
            _merge(a, first, False)
            for key in ("segmentIds", "fragments", "sourceText"):
                first[key] = a[key]
            first["linkBasis"] = "视线转向、对照依据或分项总述随独立判断计量"
            count = 0
            continue
        if prev and prev["actionFamily"] == "VA" and _related(prev, a):
            m = _SUMMARY.fullmatch(q)
            same_subject = re.fullmatch(
                r"(?:用|使用|借助|借着|利用)(?:灯光|照明|光线|自然光|日光|辅助光|背景光)(?:仅|只|只是|主要)?(?:为了|为|便于|以便)(?:看清|看清楚|辨认|观察|辨清)([^，。；]{1,10})",
                q,
            )
            if (
                (m and number(m["count"]) == count and count > 1)
                or _RESULT_NOTE.fullmatch(q)
                or re.fullmatch(
                    r"(?:核实|确认|判定)(?:到位|在位|已就位|一致|正常)(?:后|之后|以后)?(?:才|再|另)?",
                    q,
                )
                and re.search(
                    "在不在|有没有到|是否|到没到|是否在位|一致|有无|有没|是不是|正不正常",
                    evidence_text(prev),
                )
                or re.fullmatch(
                    r"(?:该项|本项|这次|本次)?(?:检查|查看|核对|判断|读数|观察|确认|目检|检验|辨别)(?:结束|完毕|完了|完成|完)(?:后|以后|之后|时)?",
                    q,
                )
                or same_subject
                and same_subject[1] in evidence_text(prev)
            ):
                _merge(prev, a, False)
                prev["linkBasis"] = "读数次数汇总、观察条件或完成说明，没有新增判断目标"
                continue
        if a["actionFamily"] != "VA":
            out.append(a)
            count = 0
            continue
        # One explicit predicate applied separately to n independent goals.
        # Preserve a single row with its true quantity. Enumerated clauses are
        # handled below, so that no extra quantity leaks onto the first detail.
        if (
            (items := _DISTINCT_DISPLAYS.fullmatch(q))
            and not (
                i + 1 < len(rows)
                and rows[i + 1]["actionFamily"] == "VA"
                and _related(a, rows[i + 1])
            )
            and not _WIDTH.search(q)
            and not re.search("同一|同时|一起|共同|一眼", q)
        ):
            n = number(items[1])
            if n >= 2 and n == int(n) and a.get("quantity") in (None, 1, n):
                a["quantity"] = n
                a["linkBasis"] = "原文明确分别判断多个独立目标，按目标计量"
        m = _OVERVIEW.fullmatch(q) or _COUNT_GOALS.fullmatch(q)
        if (
            m
            and 2 <= (n := number(m["count"])) <= 6
            and n == int(n)
            and i + n < len(rows)
        ):
            details = rows[i + 1 : i + 1 + int(n)]
            texts = [evidence_text(d) for d in details]
            if (
                all(
                    d["actionFamily"] == "VA"
                    and _related(a, d)
                    and not d.get("manualFields")
                    and not d.get("boundary")
                    for d in details
                )
                and not re.search(
                    "是否|有无|能否|完成|字母|数字|字符|读数|有没有|确认|判断", m["obj"]
                )
                and (
                    _overview_target(m["obj"], texts)
                    or m["obj"]
                    in (
                        "指示",
                        "位置",
                        "角度",
                        "项目",
                        "部位",
                        "要点",
                        "显示区域",
                        "方面",
                        "目标",
                        "方向",
                        "地方",
                        "特征",
                        "标志",
                    )
                )
                and len(set(texts)) == n
                and all(
                    re.search(
                        r"是否|能否|有没有|有无|是不是|判定|辨别|读取|读出|检查|确认|数字",
                        t,
                    )
                    for t in texts
                )
                and not any(
                    re.search("复查|再次|重[新复]|另行|额外|另一个", t) for t in texts
                )
            ):
                # Put the overview first in the evidence list and retain
                # only the first real check's parameters and quantity.
                first = details[0]
                _merge(a, first, False)
                for key in ("segmentIds", "fragments", "sourceText"):
                    first[key] = a[key]
                first["linkBasis"] = "总述后逐项说明各个视觉判断，按分项分别计量"
                count = 0
                continue
        count = (
            count + 1
            if prev and prev["actionFamily"] == "VA" and _related(prev, a)
            else 1
        )
        out.append(a)
    return out
