"""Bounded clause roles shared by segmentation and the quick parser.

Only a complete, single assertion can protect internal nouns from a second
predicate scan. No table codes or times are assigned here.
"""

import re
from .semantic import ACTOR, CONTROL, HAND, PICK, PLACE, WAIT, _set
from .scope import state, inspection_parts
from .semantic_facts import NUM

_LEAD = rf"(?:(?:{ACTOR})|(?:{HAND})|随后|然后|接着|再|先)?"
_STAIRS = re.compile(
    rf"{_LEAD}(?:从(?:踏台|台阶|平台|梯子))?(?P<verb>[迈登走跨踏][上下])(?P<count>{NUM})级(?:台阶|踏台|楼梯|阶梯)"
)
_WALK_TO = re.compile(
    rf"{_LEAD}(?P<verb>步行|行走|走)(?:向|回|至|到达?)(?P<site>[\w-]{{1,28}}?"
    r"(?:台|车|架|位|区|站|机|口|板|旁|前|边|侧|处|后方|下方|附近|面前))"
)
_SEPARATE = re.compile(
    r"然后|接着|再|随后|接下来|并|之后|拧|装入|放回|拉出|踩下|按压|推动|打开|关闭|拔出|移至|按键后|同时|切换到|拿起|取出|抓起|放入|放到|放在|按下|按动|"
    r"启动了|转动|确认|使用|走到|走向|走至|将|把|[左右双]手|走了|到达|拿取|碰到|等待|进行|以便|为了|[，。；]"
)
_QUERY = re.compile(
    rf"{_LEAD}(?:依次|先后|逐[件个张片一只项]|连续{NUM}次)?(?P<verb>目视检查|目视确认|观察|查看|检查|确认|核对|目检)"
    r"(?P<query>[^，。；？!?]{1,32}?(?:是否|有没有|有无|是不是)[^，。；？!?]{1,30})"
)
_NONVISUAL = re.compile(
    r"气味|异味|温度|噪声|声音|响声|听|手感|温热|触感|扭矩|力矩|重量|压力|通电|绝缘|振动|计算|分析|测量|权限|授权|同意|收到|通知"
)
_VISIBLE = re.compile(
    r"外观|面|边|角|色|灯|屏|图|线|标|号|指针|亮|显示|可见|齐|高出|伸出|露出|朝|动|变形|缺|孔|裂|痕|毛刺|损|断|合上|张开|打开|位置|方向|遮|夹在|倒置|区间|越过|弹出|消失|位于|出现|碎屑|油|图案|字迹|印迹|内是否有|表面|对准|合拢|断开|朝向|痕迹"
)
# A turn in place is distinct from transferring to a destination or
# positioning against a mating feature. No inference of fastening or force.
_ROTATION = re.compile(
    rf"{_LEAD}(?:用(?:手指|指尖|手腕|手))?(?:把|将)(?P<obj>[\w-]{{1,22}}?)"
    r"(?P<direction>顺时针|逆时针|上下|左右|向上|向下|向外|向内)?"
    r"(?P<verb>翻转|翻面|翻过来|翻过去|掉转方向|调转方向|转向|转到|翻到|朝向|转过|转动|旋转|转|翻回)"
    r"(?P<end>另一面|反面|背面|正面|光源|灯光|灯管|操作者|半圈|一圈|一周|半周|(?:[1-9]\d?|[12]\d{2}|3[0-5]\d|360)度|"
    r"(?:[\w-]{0,8})?朝[上下前后内外左右]|[上下前后内外左右][侧方]?)?"
)
_NO_TURN = re.compile(
    rf"{CONTROL}|{WAIT}|{PICK}|{PLACE}|对准|对齐|调整|旋紧|拧紧|拧松|螺纹|多次|反复|往返|连续|多圈|重复|每次|自动|同时|一起|分别|依次|[两三四五六七八九\d]+[只个件次圈]|转动|旋转|翻转|松开|检查|观察|转向|翻到|并|再|未|不"
)


def intent(text):
    if len(text) > 72 or re.search("机器人|机器自动|设备自动", text):
        return None
    if (m := _STAIRS.fullmatch(text)) and state(text) == "完成":
        return "body", m
    if (
        (m := _WALK_TO.fullmatch(text))
        and not _SEPARATE.search(m["site"])
        and state(text) == "完成"
    ):
        if not re.search(
            r"检查(?!位|区|台|架|站|板|机|点)|观察(?!位|台|窗)|操作(?!台|盒|面板|位|区)|后(?:去|做|用|看|读)|\d+米",
            m["site"],
        ):
            return "body", m
    if (m := _QUERY.fullmatch(text)) and state(text) == "完成":
        q = m["query"]
        if re.search(
            r"然后|之后|接着|随后|并(?:将|把|再|未|按|取)|再(?:次|将|把|按|取)|但|[左右双]手|同时|以便|是否执行|是否需要|是否应该|是否允许|执行后|并且|[，,；;]|后(?:按|拿|取|放|将|把|走)|是否.+是否",
            q,
        ):
            return None
        if m["verb"] in ("确认", "核对") and (
            not _VISIBLE.search(q) or _NONVISUAL.search(q)
        ):
            return None
        if not re.search(
            r"按下|拿起|取出|放入|将|把|控制件|确认键", inspection_parts(q)[0]
        ):
            return "inspect", m
    if (
        (m := _ROTATION.fullmatch(text))
        and state(text) == "完成"
        and not _NO_TURN.search(m["obj"])
    ):
        if not m["end"] and m["verb"] not in (
            "翻转",
            "翻面",
            "翻过来",
            "翻过去",
            "掉转方向",
            "调转方向",
        ):
            return None
        if m["verb"] in ("翻到", "转到", "翻回") and not re.search(
            "面|朝", m["end"] or ""
        ):
            return None
        return "orient", m
    if (
        (m := _AXIAL.fullmatch(text))
        and not _NO_TURN.search(m["obj"])
        and state(text) == "完成"
    ):
        if not re.search(
            "拧|锁紧|手轮|曲柄|手柄|旋钮|机器|自动|设备|电机|按钮|开关|力矩|循环|重复|手动调节",
            text,
        ):
            return "orient", m
    if (
        (m := _STROKE.fullmatch(text))
        and state(text) == "完成"
        and not _NO_TURN.search(m["obj"])
    ):
        if not re.search(
            "移回|校准|精确|锁紧|紧固|松开|夹紧|多次|每次|另行|按钮|开关|控制|手柄|手轮|杠杆|拉杆|推杆|滑台|自动|反复",
            text,
        ):
            return "force", m
    if (
        (m := _TRANSFER.fullmatch(text))
        and state(text) == "完成"
        and not re.search(
            rf"{HAND}|{ACTOR}|{PICK}|按|搬|推|拉|将|把|从|握|持|用|观察|查看|检查|送到|抬|手|拿|取|移到|物料员|人|下一个动作",
            m["obj"],
        )
    ):
        return "process", m
    if (
        (m := _MACHINE.fullmatch(text))
        and state(text) == "完成"
        and not re.search(
            r"按|推开|让|使|等待|启动|关闭|将|把|停下|拉|手|观察|检查|操作|人|控制|转动|拿|取",
            m["obj"],
        )
    ):
        return "process", m
    return None


# Verb-first rotations need an angle or a stated change of orientation.
_AXIAL = re.compile(
    rf"{_LEAD}(?:另一只?手|用手指|用手)?(?P<direction>反向|顺时针|逆时针)?"
    r"(?P<verb>转动|旋转|调转|翻转)(?P<obj>[\w-]{1,18}?)"
    r"(?P<end>半圈|一圈|一周|半周|方向|调整[\w-]{0,6}方向|使[\w-]{1,6}朝[上下左右前后])"
)
_STROKE = re.compile(
    rf"{_LEAD}(?:把|将)(?P<obj>[\w-]{{1,18}}?)"
    r"(?P<direction>向[前后左右上下内外]|往[前后左右上下内外]|前后往返|左右往返|来回|往返|前后|左右|上下)"
    r"(?P<verb>拉动|推动|摇动|晃动|摆动|拉|推|折|压|刷|擦|刮|拨动|翻开|折下|推开|拉开|翻下)"
    r"(?:了?(?P<count>[一二两三四五六七八九十]+|[1-9]\d?)(?:次|遍|下))?"
)
# An intransitive material flow lacks an operator or custody change. Keep
# the event visible without attributing a manual cycle to the operator.
_TRANSFER = re.compile(
    r"(?P<obj>[\w-]{0,10}(?:盘|箱|盒子?|零件|工件|产品|载具|料车|物料|滑块|转台|工装|传送带|线体))"
    r"(?:自动|逐个|依次|自行)?(?P<verb>转到|滑入|滑到|移动到|移到|进入|输送至|流入)"
    r"(?:下[一两二三四五]?个?|第[一二三四五0-9]+)?(?:工位|格|站|出口|入口|工段|料道|输送线|区域)"
)
_MACHINE = re.compile(
    r"(?P<obj>[\w-]{0,8}?(?:指示灯|蜂鸣器|电批|电机|设备|打印机|读卡器|探头|机器|气缸|滑台|推杆|线轴))"
    r"(?:自动|开始|自行)?(?P<verb>响了?一声|发出一声(?:提示音|蜂鸣声)|由[红黄绿蓝]变[红黄绿蓝]|"
    r"亮起(?:红|绿|黄|蓝)?光|闪烁|转动|旋转(?:后停止)?|停止(?:转动)?|缩回|向[前后左右上下](?:伸出|移动))"
)


def apply_intent(action, parsed):
    kind, m = parsed
    if kind == "process":
        if m.re is _TRANSFER:
            action["assumptions"].append("仅见物体位移，待核实是否存在人工移送")
        return _set(action, "PROC", m[0], "L05")
    if kind == "inspect":
        obj, attribute = inspection_parts(m["query"])
        if m["verb"] in ("确认", "核对"):
            action["assumptions"].append(
                "依据可见属性和独立判断目标推断目视检查，核实实际检查方式"
            )
        return _set(
            action,
            "VA",
            "目视检查",
            "V01",
            "独立视力控制",
            object=obj,
            method=attribute,
        )
    if kind == "force":
        from .semantic_facts import number

        motion = m["direction"]
        cyclic = motion.startswith(("来回", "往返", "左右", "上下", "前后"))
        if m["count"]:
            action["quantity"] = number(m["count"])
        action["assumptions"].append(
            "依据方向与受事区分单向行程和往返，核实实际路径、重复次数和独立操作目的"
        )
        return _set(
            action,
            "Z",
            m["verb"],
            "Z01",
            "动作次序" if cyclic else "一个动作",
            object=m["obj"],
            method=motion,
        )
    if kind == "orient":
        action["assumptions"].append(
            "按同一工件的一次独立转向试算，核实实际路径、控制状态及是否仅为放置末段"
        )
        return _set(
            action,
            "Z",
            "翻转" if "翻" in m["verb"] else "转动",
            "Z01",
            "一个动作",
            object=m["obj"],
            method=(m["direction"] or "") + (m["end"] or m["verb"]),
        )
