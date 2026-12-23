"""Recognize physical work strokes without inferring tool acquisition.

A working edge, a hand path and a device control are different roles. This
module supplies operation types to B01/Z01. Card lookup stays in the encoder.
"""

from . import patterns as re
from copy import deepcopy

from .actuation import _classify
from .cycle_note import condition as cycle_condition, TOTAL
from .professional import evidence_text as text
from .semantic import _merge
from .semantic_facts import NUM, apply_facts, number, put
from .scope import state
from .continuity import compatible, ordered
from .qualifiers import kind as note


_EDGE = re.compile(
    r"描(?:线|出|画|下|(?=一|了|记号|标记))|画(?:线|出|下|(?=一|了|记号|标记))|拉断|拉掉|撕断|扯断|撕掉|撕去|撕下|扯下|撕到|拽下|割断|滚动(?!轴|轮|体)|滚压|盖印|加盖|盖章|盖(?=了?[一二两三四五六七八九十0-9]+[次下遍回])|打点(?!笔|器|机|头)|打孔(?!机|器|台|设备)|打字印|打印记|冲孔(?!机)|印字(?!机)|"
    r"(?<=来回)清理|(?<=往复)清理|(?<=往返)清理|擦拭|擦除|擦去|擦掉|打磨|锉削|锉(?!刀|子)|磨(?!具|头|石|棒|盘|床|机|合|损)|研磨|磨平|抛光|磨光|刷洗|涂抹|涂刷|涂胶|涂油|刮除|刮削|"
    r"敲打|敲击|锤击|打击|推拉(?!车|箱|到|至)|拉推(?!车|箱|到|至)|冲压|按压|压合|压下|剪断|合刃|划开|切开|切断|割开|裁开|锯断|划过|"
    r"焊接|送丝|拧动|扳动|搓动|摇动|缠绕|绕(?!行|道|路|过|线机)|挑开|冲切|压(?=完|印一次|了?[一两三四五六七八九十0-9]+(?:次|下))|剥离|揭去|揭开|剥去|撕开|扯开|扯掉|掰开|折叠|翻折|弯折|对折|折起|折回|"
    r"冲(?=了?[一二两三四五六七八九十0-9]+[下次])|压出|压印|扫(?!码|描|枪|把)|折(?=成|过|起|下|一|两|回)|扭动|拉开|拉伸|挤出|挤压|刮(?!板|刀|片|子|痕)|擦(?!布|片|头|拭布)|"
    r"刷(?!子|头|毛|柄|架)|划(?!痕|线笔)|涂(?!料|层|装)|剪(?!刀|子|钳)|"
    r"敲(?!击器)|搓|抹(?!布)|剥(?!线钳)|(?<!开口)扳(?!手|机)|[撕旋拧锯](?![钮杆子刀具头])"
)
_SINGLE = re.compile(
    r"单向|单程|一个方向|一条|单次|一次性|一次直线|一趟|一记|单敲|一笔|一遍|一次|一个行程|"
    r"一气|一刀|一下|一段|一道|一路|一次完成|只.{0,6}方向|沿.{0,16}(?:擦|刮|撕|划|扯|割|切|涂|刷|折|剥|剪)"
)
_BACK_FORTH = re.compile(
    r"往回.{0,10}(?:再|算)|往返|来回|往复|反复|双向|一去一回|(?:推|拉|刷|擦|锉|磨|刮)过?去.{0,6}(?:推|拉|刷|擦|锉|磨|刮)?回来|去回各|去一趟回一趟|循环|"
    r"(?:推|压|刮|拉|刷|擦|锯|涂|扳|磨|抹|搓|摇|拧).{0,10}(?:再|又|然后|接着|并)?(?:拉|推|抬|刮|擦|锯|刷|涂|扳|磨|抹|搓|摇|拧)(?:回|返)"
)
_TURN = re.compile(
    rf"(?:旋转|转动|扭转|转过|旋动|扭了|拧了|拧动|转了|扭动|旋了|拧|转)(?:了|约|近|将近)?(?:(半|一|1)(?:整)?(?:圈|周|转)|({NUM})(?:度|°))"
)
_ROTATION = re.compile(
    r"单向|方向|手指|手腕|手动|只转|已夹|已抓|事先|原地|顺时针|逆时针|单转|单次"
)
_VOLUME = re.compile(
    rf"({NUM})\s*(?:个?(?:完整)?(?:循环|往返|来回)|趟|遍|记|轮|下|回|次|整圈)(?![方部面端])"
)
_RESET = re.compile(
    r"(?:准确|精确|每次|每一?下|定位|必须|均需|都要|重新|都必须|每[扳拧压转刮]).{0,16}?(?:移回|重新定位|重新套|复位工具|退回原位|重新对准|移到原位|回到起点)"
)
_NEG_RESET = re.compile(
    r"(?:不用|无需|不要|不需要|不需|不必|没有|不)(?:把.{1,8})?(?:再|重新|另行|准确|精确)?(?:退回|回移|移回|移到原位|重新定位)"
)
_SHORT = re.compile(
    r"短(?:程|距|促|行程|动程|劲|一段|的?行程内)|很小(?:的)?角度|(?:转|扳|旋|拧)(?:动)?一点点|一小段|一使劲|最后(?:用力|一下)|末端施力|猛一|猛地(?=松开|扳紧|拧松|拧紧|扳松)|紧一下|松一下"
)
_FASTEN = re.compile(
    r"拧紧|旋紧|压紧|锁紧|压实|锁死|锁住|拧松|松脱|紧固|扣紧|夹紧|卡紧|固定|压到锁住|卡住|紧一下|松一下|扳紧|扳松|(?:螺丝|螺母|螺栓|螺钉|紧固件|夹头|锁紧环|固定螺帽|螺帽|卡扣)(?:完全)?松开|松动.{0,4}(?:螺|栓|锁|夹头)|松开(?=.{0,6}(?:螺|锁|卡扣|夹头|固定件|夹紧件|卡圈|紧固件))"
)
_ACTUATOR = re.compile(
    r"按钮|开关|指令键|电钮|踏板|操作柄|扳机|按键|点动|启动钮|调速杆|控制杆|档杆|挡杆|设备控制|手轮|曲柄|操纵杆|操作杆|操作键|触控屏|显示屏|脚踏|阀门"
)
_SEQUENCE = re.compile(
    r"随后|然后|接着|另一|另取|再取|独立检查|再拿|再放|换成|放入|送入|放在|放到|挂回|移到.{1,14}(?:处|点|槽|台|架)|插入|放回|剪刀架"
)
_NOT_WORK = re.compile(
    r"(?:拿起|取下|取出|拿取|搬运|拎起|放下|定位精度|松配合|精确放置|电动.{0,10}自动|观察|检查|确认是否|读取|看清|目视|行走|走到|步行|上台阶)"
)
_SUPPORT = re.compile(
    r"^(?:左手|右手|一只手|一手|另一手|另一只手|双手)?(?:始终|一直|只是|仅仅|只|仅|持续|继续|仍|仍然|先|辅助|保持|被动|帮忙|原地)*"
    r"(?:压住|按住|压稳|扶稳|扶好|扶着|托稳|托住|稳住|扶住|支撑住|支持住|托牢|扶持|压着|按着)(.{0,16}?)(?:不动|防止.{1,6}|以免.{1,6}|保持不动|保持稳定|防滑|勿动)?$"
)
_SIMPLE = re.compile(
    r"(?:共|仅|算|只做|就是|只需|只有|相当于)?(?:一次|一个|1次)(?:单向|直线|单一|单程|简单)(?:动作|操作|行程|运动|执行|过程)"
)
_ONE_TOOL = re.compile(
    r"钳|斧|锯|扳手|螺丝刀|摆杆|锤|刷子|撬棍|刀柄|锉刀|砂轮|剪刀|手柄|胶枪|板手|棘轮|冲子|套筒|字模|印章|模章|图章|冲头|印模|标记冲|钢印"
)
_MOVE = re.compile(
    r"对准|握住|握紧|握好|握着|拿着|手持|已[握持夹]|已在|手上|手中|捏着|攥着|夹着|抓着|在手"
)


def support(t):
    """Only explicit stabilisation, without a separate applied-force stroke."""
    if (
        re.fullmatch(
            r"(?:将|把)?(?:[左右]手|另一只手|一只手|手掌)(?:持续|一直|仅)?(?:放在|放到|贴在|按在|压在|搭在)[^，。；]{1,18}(?:辅助|以|来|并|仅|只|并且)?(?:扶稳|按住不动|扶住|扶持|托稳|稳住|防止滑动|保持不动)",
            t,
        )
        and not _ACTUATOR.search(t)
        and not re.search(
            r"用力|施力|按下|压下|调整|独立|精确|再|开关|另取|抓取|拿取|取出|摩擦|压紧|拧|旋|拉|剪断",
            t,
        )
    ):
        return True
    # A movement to be prevented is not performed by the supporting hand.
    t = re.sub(
        r"(?:防止|避免|以免|防其|不让)(?:其|它|物体|零件|工件|产品)?(?:意外|突然|发生|自行)?(?:移动|滚动|翻转|旋转|转动|掉落|倾倒|滑动|松动|脱开|松脱|滑落|松开)$",
        "保持不动",
        t,
    )
    m = _SUPPORT.fullmatch(t)
    if (
        not m
        or _ACTUATOR.search(t)
        or _SEQUENCE.search(t)
        or _EDGE.search(m[1])
        or re.search(
            "用力|施力|压紧|拧|按下|启动|打开|再|按动|独立|移动|调整|高控制|定位|开关|键|插|翻|向[左右上下前后]|[一二两三四五六七八九十0-9]*(?:次|秒)|装入|推入",
            t,
        )
    ):
        return False
    return bool(
        re.search(
            r"压稳|扶稳|扶住|托住|扶好|辅助|始终|保持|不动|防止|以免|支撑|托稳|持续|稳住",
            t,
        )
    )


def independent(t):
    """A preceding grip is not sufficient to demote a visible work stroke."""
    return bool(
        (
            _EDGE.search(t)
            and (
                _SINGLE.search(t)
                or _BACK_FORTH.search(t)
                or _VOLUME.search(t)
                or _RESET.search(t)
                or re.search(
                    "连续|重复|(?:从|由)[前后内外左右上下](?:侧|边|方|端|头)?(?:往|向|到|朝|至)[前后内外左右上下](?:侧|边|方|端|头)?(?:擦|磨|锉|刷|涂|刮|推|拉|锯|抹)",
                    t,
                )
            )
        )
        or _MOVE.search(t)
        and re.search(r"(?:移|送|推|递|挪)(?:动|了|到|进|入|至)|点到|放[至进入到]", t)
    )


def _evidence(a, ledger):
    for e in ledger.linked(a):
        if (
            e["executionStatus"] == "完成"
            and e["actionConcept"]
            in ("hold", "unknown", "body", "move", "force", "tool", "release")
            and (
                e["actionConcept"] != "release"
                or _FASTEN.search(e["quote"])
                and _SHORT.search(e["quote"])
            )
            and (
                _EDGE.search(e["quote"])
                or _TURN.search(e["quote"])
                or _FASTEN.search(e["quote"])
            )
        ):
            e.update(standalone=True, relation="独立动作", actionConcept="force")


def _work(a, ledger, subtype, basis, q=None):
    q = q or text(a)
    edge = (
        (
            re.search("扳紧|扳松|拧紧|拧松|旋紧|松开|松脱|压紧|夹紧|锁紧|锁死|扣紧", q)
            if subtype == "固定或松开"
            else None
        )
        or _EDGE.search(q)
        or _TURN.search(q)
        or _FASTEN.search(q)
    )
    verb = edge[0] if edge else a["verb"] or "执行"
    # A real compound grip can appear before the working predicate.
    obj = a["object"]
    if obj and (
        len(obj) > 24
        or _BACK_FORTH.search(obj)
        or _EDGE.search(obj)
        or _VOLUME.fullmatch(obj)
        or re.fullmatch(
            r"(?:过|回|上|下|向前|来|往|退|拉|推|去){0,3}(?:去|来|回|到位)", obj
        )
    ):
        obj = ""
    same = a["actionFamily"] == "Z"
    if not same:
        a.update(target="", origin="", method="")
        a["quantity"] = None
    if subtype == "固定或松开" and verb.endswith("松开") and len(verb) > 2:
        obj = obj or verb.removesuffix("松开").removesuffix("完全")
        verb = "松开"
    if subtype == "固定或松开" and edge:
        # Short fastener predicates must keep the result complement.
        # "用力" supplies force and does not name a tool.
        if current := re.search(r"(?:将|对|使|把|让)([\w-]{1,10})$", q[: edge.start()]):
            obj = current[1]
        elif target := re.fullmatch(
            r"(?:了)?([\w-]{0,7}(?:螺栓|螺母|锁母|螺钉|螺丝|螺帽|卡扣|夹头|插销|压板|卡箍|夹具|接头|紧固件))",
            q[edge.end() :],
        ):
            obj = target[1]
        if a["tool"] in ("力", "劲", "短促", "力将", "力把"):
            a["tool"] = ""
    if a["tool"] and re.search("沿|施力|用力|最后|对准|向下|顺着|通过", a["tool"]):
        from .instruments import _HEAD

        if (tool := _HEAD.search(a["tool"])) and re.match(
            "沿|施力|用力|最后|对准|向下|顺着|通过", a["tool"][tool.end() :]
        ):
            a["tool"] = tool[0]
    _classify(a, "Z", verb, obj, subtype)
    if subtype != "固定或松开":
        for m in re.finditer(rf"{NUM}\s*(?:厘米|cm|毫米|mm)", q, re.I):
            if not re.search(
                r"直径|工件长|物料长|材料厚|长度为|宽度|半径|间隙|公差",
                q[max(0, m.start() - 6) : m.start()],
            ):
                apply_facts(a, m[0])
    else:
        a["parameters"] = {"类型": subtype}
    for match in _VOLUME.finditer(q):
        part = q[: match.start()]
        if (
            part.endswith(
                ("每", "第", "每扳", "一去", "最后", "后", "前", "按", "说", "先")
            )
            or "完整" not in match[0]
            and re.search("每.{0,6}$", part)
        ):
            continue
        if (
            match[0] in ("一次", "一遍", "一趟", "一回", "1次", "1遍", "1趟", "1回")
            and cycle_condition(q[: match.end()].rsplit("，", 1)[-1]) == "unit"
        ):
            continue
        if match[0] in ("一回", "一下", "一遍", "一次", "一记") and re.search(
            "再|循环|每|重复|又|必须|算|一去一回|操作|连续", q
        ):
            continue
        n = number(match[1])
        if n >= 1 and n == int(n):
            put(a, "quantity", n)
    # A per-cycle method (e.g. each cycle contains one stroke) does not
    # conflict with an explicit total. Preserve conflicting independent totals.
    total = re.findall(
        rf"(?:重复|共(?:做|执行)?|总计|操作|连续做|循环|合计)(?:动作|执行)?({NUM})(?:次|趟|遍|个循环|回)",
        q,
    )
    if (
        len(total) == 1
        and re.search("每|再做一次|一次的方式", q)
        and not re.search(r"另|追加|共.+再|又|再重复|再增加", q)
    ):
        n = number(total[0])
        if n >= 1 and n == int(n) and a["quantity"] in (1, n, None):
            a["quantity"] = n
            a["issue"] = "；".join(
                x for x in a["issue"].split("；") if x != "数量存在冲突"
            )
    a["linkBasis"] = basis
    if not same:
        a["evidence"] = "uncertain"
        a["assumptions"].append(basis)
    _evidence(a, ledger)


def _safe(a):
    return (
        a["actionFamily"] in ("", "A", "P", "Z", "B", "K")
        and not a.get("manualFields")
        and not a.get("parallelGroup")
        and not a.get("boundary")
        and a.get("actor") != "机器人"
        and a["evidence"] != "negated"
    )


def _direction(t):
    if _NEG_RESET.search(t):
        return None
    if _RESET.search(t) and (_ONE_TOOL.search(t) or _EDGE.search(t)):
        return "移回和一个动作"
    if _FASTEN.search(t) and _SHORT.search(t):
        return "固定或松开"
    if _BACK_FORTH.search(t) and _EDGE.search(t):
        return "动作次序"
    if (
        _EDGE.search(t)
        and (_SINGLE.search(t) or _VOLUME.search(t) and _MANUAL_IMPRINT.search(t))
    ) or (
        (m := _TURN.search(t))
        and _ROTATION.search(t)
        and (m[1] or 0 < number(m[2]) <= 360)
    ):
        return "一个动作"
    return None


_INITIAL = re.compile(
    r"(?P<first>.{0,18}?(?:[扳敲拧拉压刮刷摇划剪]|转动|扳动|拧动)(?:完|了|动|过|下)?(?:第一|一|1)(?:记|次|下|遍|趟|圈))"
    r"(?P<later>(?:再|后|接着|随后|然后|并)?(?:准确|精确|重新|需|必须){1,3}(?:移回|退回|重新套|重新定位).{0,28}?(?:扳|敲|压|拧|拉|刷|刮|转|摇|划|剪)(?:动)?第[二2](?:记|次|下|遍|趟|圈))"
)
_OPPOSE = re.compile(
    r"(?:推.{0,12}拉|拉.{0,12}推|上提.{0,12}下压|压下.{0,12}提起|左移.{0,12}右移|向右.{0,12}向左|顺时针.{0,12}逆时针)"
)
_PATH_PAIR = re.compile(
    rf"(?:推和拉|推拉|来回|拉和推|去回|往返|两个方向|两个单程|正反|往程和返程)(?:各|分别|各自)(?:是|为|走|移动|走了)?({NUM})(cm|mm|厘米|毫米)",
    re.I,
)
_STROKE_EXPLANATION = re.compile(
    r"(?:动作|工具|手|手指|手腕|扳手|手臂)?(?:不必|无需|不需|不用|不|无须|不需要)(?:再|另行|准确|精确|重新)?(?:移回|退回|回移|回位|移回原位|移回去|退回原位)"
)


def _split(a, ledger, q):
    # A completed first stroke followed by an explicitly numbered second
    # stroke with repositioning has two independently evidenced entry types.
    if len(a["fragments"]) != 1 or not (pair := _INITIAL.fullmatch(q)):
        return None
    sid = a["fragments"][0][0]
    if ledger.segments[sid]["text"].count(q) != 1:
        return None
    result = []
    for part, typ in zip(pair.groups(), ("一个动作", "移回和一个动作")):
        b = deepcopy(a)
        b.update(
            fragments=[(sid, part)],
            quantity=1,
            parameters={},
            issue="",
            evidence="uncertain",
        )
        _work(b, ledger, typ, "首次独立执行与准确移回后的下一次执行分别判定", part)
        result.append(b)
    return result


# One clause may give both a destination and a stroke count. Split
# before classifying the count; the destination is visited once.
_POINT_WORK = re.compile(
    r"(?P<move>(?:随后|继续|再|然后|接着|并|又|[左右双]手){0,3}(?:(?:将|把)?(?P<patient>[\w·-]{1,12}?))?(?:移|送|贴|挪|移动|转移|换|平移|横移|转|伸|靠|移送)(?:到|至|向|往|去|近|在)(?P<site>[\w·-]{1,18}?))"
    r"(?P<work>(?:后|并|再|随后|接着|然后|继续|同样|进行|作|做|用力|轻轻|又){0,3}(?:来回|往返|往复|反复|单向|连续|用力|用短促的力|短促用力|循环|向下|向上)?"
    r"(?:刷|压|喷|划|抹|擦|锉|敲|冲|切|剥|剪|推拉|打磨|磨|研磨|滚动|抛光|拉动|拧|旋|扳|涂|刮|锤|扫)(?!枪|刷子|刀|柄|片|头|手|把)[\w·-]{0,18})"
)
_POINT_STROKE = re.compile(
    r"(?:用|以)?(?:同一把|这把|这支|此)?(?:工具|锉刀|毛刷|刷子|扳手|清洁刷|砂纸|抹布|锤子|该工具)?(?:在|对|将)?(?:[\w-]{0,9}?(?:上|内|处|表面|外壁))?(锉削|擦拭|涂刷|打磨|磨削|刷洗|清扫|刮除|锯切|磨去|去除)(?!完)[\w-]{1,10}"
)


def point_work(q):
    if (
        len(q) > 80
        or not (m := _POINT_WORK.fullmatch(q))
        or state(q) != "完成"
        or (
            m["patient"]
            and re.search(
                "按|开关|旋钮|控制杆|取下|取出|转动|拿|换手|先|后|再|自动|动|放下",
                m["patient"],
            )
        )
    ):
        return None
    if m["patient"] and not q[: m.start("patient")].endswith(("把", "将")):
        from .instruments import _HEAD, _TAIL

        patient = re.sub(r"^(?:手持|持|握着|拿着)", "", m["patient"])
        if not (
            _HEAD.fullmatch(patient)
            or _TAIL.fullmatch(patient)
            or re.fullmatch(
                r"它|工具|该工具|刷子|钳子|枪头|刀尖|笔尖|手中工具", patient
            )
        ):
            return None
    if re.search(
        "旋钮|调节|开关|按键|手柄|打开|换手|自动|取出|放下|启动|检查|松手|扳动|拉动|脱开|啮合|放回|拧紧|扳手|打磨|厘米|毫米",
        m["site"],
    ):
        return None
    if re.search(
        "另行|松手|放下|放回|挂回|检查|取出|移到|移至|扫码|再拿|启动|随后去|插回",
        m["work"],
    ):
        return None
    return m if _direction(m["work"]) else None


def _point_work(a, ledger, q):
    if not a["fragments"] or a["actionFamily"] not in ("P", "", "Z"):
        return None
    if len(a["fragments"]) > 1:
        if not (a["actionFamily"] == "P" and a.get("heldConfirmed")):
            return None
        q = a["fragments"][-1][1]
    if not (m := point_work(q)):
        return None
    sid = a["fragments"][-1][0]
    if ledger.segments[sid]["text"].count(q) != 1:
        return None
    kind = _direction(m["work"])
    move = deepcopy(a)
    move.update(
        actionFamily="P",
        verb="移至",
        target=m["site"],
        fragments=[*a["fragments"][:-1], (sid, m["move"])],
        ruleHints=["P01", "N02"],
        quantity=None,
        method="",
        parameters={},
        evidence="uncertain",
        issue="",
        linkBasis="先移动到使用点，工作行程的次数不作用于移动",
    )
    if not move["object"] or move["object"] in q and move["tool"]:
        move["object"] = move["tool"]
    apply_facts(move, m["move"])
    a.update(
        fragments=[(sid, m["work"])],
        segmentIds=[sid],
        object=m["site"],
        target="",
        quantity=None,
        parameters={},
        method="",
        issue="",
        ruleHints=["N02"],
    )
    _work(a, ledger, kind, "在该使用点独立执行，行程数量据原文", m["work"])
    return move, a


_TOTAL = re.compile(
    rf"(?:总共|合计|共计|连续|累计|总计|一共|共|总数为|总次数为|次数为|重复|再重复)?"
    rf"(?:做|执行|进行|重复|打|压|滚|刮|擦|磨|敲|盖|冲|转动|拉|推|刷|划|涂|写|锯|剪|印|盖印)?({NUM})(?:次|下|回|遍|趟|个?循环|个?来回|个?往返)"
)
_MANUAL_IMPRINT = re.compile(
    r"字模|印模|印章|压印器|钢印|模章|图章|打点笔|标记冲|手动打孔|打字印|打印记|冲孔|敲印|手工盖章|打标记"
)


# Connect modification, action and effect in either direction. A second
# named target, an additional turn or another operation is a hard boundary.
_FORCE_LEAD = re.compile(
    r"(?:(?:使用|用|以)(?:已经?|仍然?|手中|手[上里]|在手[上里中]|握住|拿好|握好|的){0,5}(?:.{0,6}扳手|套筒|螺丝刀|起子|手指|指尖|手掌))?"
    r"(?:最后|末端|再|突然|一次|略微|略|在末端|作一个|做一个|进行一次)?(?:短距离|短行程|短促地?|短程)?"
    r"(?:用力|使劲|施力|加力|施加(?:扭矩|扭力|力矩|压力)|克服阻力)(?:地)?"
    r"(?:(?:转动|旋动|拧动|推动|扳动|按压)(?:一小段|很短一段|短距离))?"
)
_INITIAL_GRIP = re.compile(
    r"(?:[左右双]手)?(?:把|将)?(?:手中|手上|手里)?(?:已|已经|原先已|事先|原本)(?:握住|拿稳|拿在手中|抓紧|握紧|捏住|抓住|拿好|拿住)的"
    r"(?P<obj>[\w-]{1,14}?)(?P<method>(?:先|然后|用手|徒手|再){0,2}(?:顺时针|逆时针|往[左右]|向[左右]|(?:在)?(?:很短的?|较短的?|短)行程(?:内|中)?(?:用力|施力)))"
)
_ANGLE_ONLY = re.compile(
    r"(?:只|仅|最后|再|稍稍|略微|轻轻|向[左右]|往[左右]|顺时针|逆时针){0,3}(?:转|转动|旋|扳动|旋转|拧动)(?:了)?(?:很小的?角度|一小段|一点点|一点|一下)"
)
_FINISH = re.compile(
    r"(?:使其|以便|来|而|从而|将其|以|达到|完成|完全|使之|确保|实现){1,3}(?:固定|锁紧|锁住|紧固|松开|松脱|夹紧|卡紧|固定到位|脱开|锁定|紧固到位)"
)
_RETURN_STROKE = re.compile(
    r"^(?:再|又|并|然后)?(?:从|由)?(左|右|上|下|前|后|近|远|内|外)(?:边|侧|方|头|端)?(?:向|往|到|朝|至)(左|右|上|下|前|后|近|远|内|外)(?:边|侧|方|头|端)?(?:沿原路|原路)?(擦|磨|锉|刷|涂|刮|推|拉|锯|抹)(?:回|回来|回去|一遍|一下)?$"
)
_REVERSED = {
    "左右",
    "右左",
    "上下",
    "下上",
    "前后",
    "后前",
    "内外",
    "外内",
    "近远",
    "远近",
}


# A force qualifier can be segmented as an acquisition when the
# transitive preposition precedes an object and its predicate is delayed.
_FORCE_OBJECT = re.compile(
    r"(?:用|以)?(?:[左右双]手|手指|拇指|食指|指尖|手掌|腕部|手腕)?"
    r"(?:在原处|在原位置|向下|向上|用|施加|最后){0,3}(?:短促|短行程|短程|短距离)(?:的|地)?(?:用力|施力|加力|力|力量|使劲)"
    r"(?:把|将|使|让|对)(?P<obj>[\w-]{1,16})"
)
_COMPLETED = re.compile(
    r"(?P<verb>清理|清洁|清扫|打磨|锉削|擦拭|研磨|刷洗|抛光|切割|锯切|喷涂|打孔|冲孔|划线|盖章|敲击|印刷|操作)"
    r"(?:完成|结束|完毕|好了|完了|完)(?:以后|之后|后)?"
)


def _method_pair(p, a, x, q, ledger, order):
    if (
        p
        and p["actionFamily"] in ("", "A", "Z")
        and a["actionFamily"] in ("", "Z")
        and (held := _FORCE_OBJECT.fullmatch(x))
        and not (_ACTUATOR.search(x + q) or _NOT_WORK.search(x))
        and not re.search("取|拿|放|移至|转动|圈|松手|抓|换手|另|后再", held["obj"])
        and re.fullmatch(
            r"(?:最后|彻底|完全|稍微|用力|使劲){0,2}(?:拧紧|扣紧|锁死|扳紧|卡紧|夹紧|压紧|压实|松脱|扳松|拧松|锁紧|旋紧|紧固)(?:了|到位)?",
            q,
        )
        and state(x) == state(q) == "完成"
    ):
        _merge(a, p, False)
        ordered([a], order)
        a.update(object=held["obj"], tool="")
        _work(a, ledger, "固定或松开", "短程施力与受力对象共同修饰紧固或松脱动作", q)
        return "later"
    if (
        p
        and p["actionFamily"] == "Z"
        and a["actionFamily"] in ("", "Z")
        and (closed := _COMPLETED.fullmatch(q))
        and closed["verb"] in x
    ):
        _merge(p, a, False)
        return True
    if (
        p
        and p["actionFamily"] in ("A", "")
        and a["actionFamily"] in ("Z", "")
        and (held := _INITIAL_GRIP.fullmatch(x))
        and not re.search(
            "放|转交|递给|另外|取出|检查|换手|拿起|接过|放下|随后|安装|旋转",
            held["obj"],
        )
        and not _ACTUATOR.search(x + q)
        and state(x) == "完成"
        and state(q) == "完成"
        and (
            (_TURN.fullmatch(q) and _direction(held["method"] + q) == "一个动作")
            or (_SHORT.search(x) and _FASTEN.search(q) and not _SEQUENCE.search(q))
        )
    ):
        _merge(p, a, False)
        p["object"] = held["obj"]
        _work(
            p,
            ledger,
            "固定或松开" if _SHORT.search(x) else "一个动作",
            "已持有的工件和工作方向是后续行程的条件",
        )
        return True
    if (
        not p
        or p["actionFamily"] not in ("", "Z")
        or state(x) != "完成"
        or state(q) != "完成"
        or _ACTUATOR.search(x + q)
        or _NOT_WORK.search(q + x)
        or re.search("另|新取|又做|重复一次|第二个|再拿|同时|下一处|再用|换手", q)
    ):
        return False
    mode = p["parameters"].get("类型")
    if (
        a["actionFamily"] in ("", "Z")
        and (_FORCE_LEAD.fullmatch(x) or _ANGLE_ONLY.fullmatch(x))
        and _FASTEN.search(q)
        and (
            _SHORT.search(x + q)
            or _ANGLE_ONLY.fullmatch(x)
            or a["parameters"].get("类型") == "固定或松开"
        )
        and not re.search("圈|移回|来回|反复|转过|再做|再用|再转|继续", q)
        and not _NEG_RESET.search(x + q)
    ):
        _merge(a, p, False)
        ordered([a], order)
        _work(a, ledger, "固定或松开", "短程施力与紧固或松脱是同一操作", q)
        return "later"
    if (
        p["actionFamily"] == "Z"
        and _FASTEN.search(x)
        and (
            _FINISH.fullmatch(q)
            or (
                x.endswith(("以", "来", "使其", "从而"))
                and _FINISH.fullmatch(x[-1] + q)
            )
        )
    ):
        _merge(p, a, False)
        p["linkBasis"] = "紧固或松脱的结果说明，不另计一次施力"
        if p["object"] in ("以", "来", "其", "一小段", "很短一段"):
            p["object"] = ""
        return True
    if a["actionFamily"] not in ("", "Z"):
        return False
    # A described pair of opposed paths is one cycle only if the same
    # work edge returns along the reciprocal path.
    if (
        (rev := _RETURN_STROKE.fullmatch(q))
        and rev[1] + rev[2] in _REVERSED
        and not _VOLUME.search(x)
        and not _BACK_FORTH.search(x)
        and re.search(
            rf"(?:从|由)?{rev[2]}(?:边|侧|方|头|端)?(?:向|往|到|朝|至){rev[1]}(?:边|侧|方|头|端)?{rev[3]}$",
            x,
        )
    ):
        _merge(p, a, False)
        _work(p, ledger, "动作次序", "同一工作端沿逆向路径返回，往返按一次循环")
        return True
    if (
        re.fullmatch(
            r"(?:在.{1,12})?(?:一推一拉|一去一回|推拉|一来一回|正反(?:各一次)?)(?:算作?|记作?|视为|为)(?:一|1)(?:次|个?循环|趟|遍|回)",
            x,
        )
        and _BACK_FORTH.search(q)
        and _EDGE.search(q)
    ):
        _merge(a, p, False)
        ordered([a], order)
        _work(a, ledger, "动作次序", "循环定义附属于后述往返作业", q)
        return "later"
    if mode == "动作次序" and re.fullmatch(
        r"(?:合算|算作?|记作?|为|作为|视为)(?:一|1)(?:次|个?循环|趟|遍|回)", q
    ):
        _merge(p, a, False)
        _evidence(p, ledger)
        return True
    if (
        p["actionFamily"] == "Z"
        and not _VOLUME.search(x)
        and mode in (None, "一个动作")
        and (
            (
                path := re.fullmatch(
                    r"(?:只|仅|就是|共|只需|共计)?(?:单向|单程|沿一个方向|顺一个方向)(拉|推|擦|刷|涂|撕|剪|压|刮|磨|锉|扯|划|切)(?:一次|一下|一遍|一记)",
                    q,
                )
            )
            and _EDGE.search(x)
            and (path[1] in x or path[1] in "拉扯" and re.search("撕|剥|揭|扯", x))
            and not re.search(
                "另|再|又|然后|接着|继续|随后|重新",
                a.get("sourceText", "").split(q)[0][-3:],
            )
            or (
                detail := re.fullmatch(
                    r"(?:一气|一下|一刀|一遍|一次)(撕|擦|划|剪|切|刮|割|锉|涂|刷|压|扯)(?:到底|到头|到位|断|开|完|除|穿)",
                    q,
                )
            )
            and detail[1] in x
        )
    ):
        _merge(p, a, False)
        _work(p, ledger, "一个动作", "单向行程说明沿用同一动作")
        return True
    return False


def _cycle_detail(p, a, x, q, ledger):
    """A complete count and a reset method can be on either side of a
    stroke. Never overwrite an incompatible total or combine extra runs."""
    if (
        not p
        or p["actionFamily"] not in ("", "Z")
        or a["actionFamily"] not in ("", "Z", "P")
        or state(q) != "完成"
        or state(x) != "完成"
        or _ACTUATOR.search(q + x)
        or _NOT_WORK.search(q)
        or _SEQUENCE.search(q)
        or re.search(
            "另外|换手|另一次|再重复|又|追加|随后|下一个|下一处|换到|换成|再去|新位置|工件上取",
            q,
        )
    ):
        return False
    if (
        _RESET.search(x)
        and not _NEG_RESET.search(x)
        and re.search(r"每|均|重复|循环", x)
        and re.fullmatch(
            r"(?:才|才能|方可|以便|然后才能)(?:再|继续)?(?:做|执行|进行|扳动?|冲|压|敲|刷|盖印?|印|剪|打点|锉|划|拧)(?:下一个?动作|下一次|一下|一遍|一次|一记)",
            q,
        )
    ):
        # The subordinate clause describes what each reset permits.
        # An explicit extra repetition (e.g. 又做一次) remains separate.
        _merge(p, a, False)
        p["linkBasis"] = "准确移回后才可再次执行，沿用原定循环次数"
        return True
    target = _TOTAL.fullmatch(q)
    mode = p["parameters"].get("类型") or _direction(x)
    if (
        target
        and (p["actionFamily"] == "Z" or _MANUAL_IMPRINT.search(x) or _RESET.search(x))
        and (mode or _EDGE.search(x) or _RESET.search(x))
    ):
        n = number(target[1])
        if not (n >= 1 and n == int(n)):
            return False
        if (
            _RESET.search(x)
            and not _NEG_RESET.search(x)
            and (
                _ONE_TOOL.search(x)
                or _MANUAL_IMPRINT.search(x)
                or re.search("每.{0,6}(?:回|移|次).{0,9}再", x)
            )
        ):
            mode = "移回和一个动作"
        if not mode and _EDGE.search(x):
            mode = "一个动作"
        if not mode or mode == "固定或松开" and p["quantity"] not in (n, None):
            return False
        previous = p["quantity"]
        _merge(p, a, False)
        _work(p, ledger, mode, "次数说明适用于同一工作行程")
        if previous not in (n, None) and not (
            previous == 1 and re.search("每|一次须|每一下", x)
        ):
            p["quantity"] = previous
            put(p, "quantity", n)
        else:
            p["quantity"] = n
        return True
    if (
        _RESET.search(q)
        and not _NEG_RESET.search(q)
        and (p["actionFamily"] == "Z" or _MANUAL_IMPRINT.search(x) or _EDGE.search(x))
        and re.search(r"每|再|下一次|先|循环|才能|均需", q)
        and not re.search("另|换|接着|新取|第二|再拿", q)
    ):
        _merge(p, a, False)
        _work(p, ledger, "移回和一个动作", "同一工作行程需在再次执行前准确移回工具")
        return True
    return False


def bind_cycles(actions, ledger, order):
    """Attach only isolated return or count conditions to a neighboring stroke."""
    out = []
    for a in actions:
        role = cycle_condition(text(a))
        p = out[-1] if out else None
        if (
            p
            and not role
            and len(a["fragments"]) == 2
            and compatible(p, a)
            and p["actionFamily"] == "Z"
            and p["parameters"].get("类型") == "动作次序"
            and cycle_condition(a["fragments"][0][1]) == "unit"
            and not a["fragments"][1][1].startswith("再")
            and (cnt := _TOTAL.fullmatch(a["fragments"][1][1]))
            and 0 <= order[a["segmentIds"][0]] - order[p["segmentIds"][-1]] <= 1
        ):
            role = "unit"
            put(p, "quantity", number(cnt[1]))
        if (
            p
            and compatible(p, a)
            and 0 <= order[a["segmentIds"][0]] - order[p["segmentIds"][-1]] <= 1
            and not _ACTUATOR.search(text(p))
            and not _NOT_WORK.search(text(p))
            and state(text(p)) == "完成"
            and p.get("actor") != "机器人"
        ):
            if (
                p["actionFamily"] == "Z"
                and p["parameters"].get("类型") == "移回和一个动作"
                and re.fullmatch(
                    r"(?:才|方)(?:可|能)?(?:继续|重复)(?:操作|工作|加工|下一次|下次|执行)",
                    text(a),
                )
            ):
                _merge(p, a, False)
                continue
            # A count alone does not distinguish a one-way stroke from
            # precise repeated repositioning. Use the adjacent method.
            if (
                role == "indexed"
                and not p["actionFamily"]
                and _EDGE.search(text(p))
                and _VOLUME.search(text(p))
                and not _SEQUENCE.search(text(p))
            ):
                _work(p, ledger, "移回和一个动作", "重复施工作用有明确的准确回程条件")
        if (
            not role
            or not p
            or not compatible(p, a)
            or p["actionFamily"] != "Z"
            or p["parameters"].get("类型") == "固定或松开"
            or not 0 <= order[a["segmentIds"][0]] - order[p["segmentIds"][-1]] <= 1
            or state(text(p)) != "完成"
            or _ACTUATOR.search(text(p))
        ):
            out.append(a)
            continue
        if role == "indexed" and not (
            _EDGE.search(text(p))
            or _ONE_TOOL.search(text(p))
            or _MANUAL_IMPRINT.search(text(p))
            or p["tool"]
        ):
            out.append(a)
            continue
        _merge(p, a, False)
        if role == "indexed":
            p["parameters"]["类型"] = "移回和一个动作"
            p["linkBasis"] = "每次工作行程后须准确移回，不拆出独立移放"
        elif role in ("unit", "total"):
            if p["parameters"].get("类型") != "移回和一个动作":
                p["parameters"]["类型"] = "动作次序"
            if m := TOTAL.fullmatch(text(a)):
                put(p, "quantity", number(m[1] or m[2]))
            p["linkBasis"] = "相邻说明界定同一工作循环的往返或总次数"
        for e in ledger.linked(a):
            e.update(standalone=False, relation="伴随动作")
    return out


def refine(actions, ledger):
    """Group a cycle with its method/count, preserving a later independent goal."""
    out = []
    order = {sid: i for i, sid in enumerate(ledger.segments)}
    for a in actions:
        if not _safe(a):
            out.append(a)
            continue
        q = text(a)
        if (
            a["actionFamily"] in ("A", "")
            and state(q) == "完成"
            and (
                held := re.fullmatch(
                    r"(?:(?:另)?一只手|另一手|[左右双]手)?(?:把|将)?已(?:经)?(?:抓住|捏住|握住|拿稳|拿好|握紧)的"
                    r"(?P<obj>[\w-]{1,10}?)(?P<job>(?:单向|来回|往复|反复|往返|双向)(?:擦|撕|剥|切|刷|刮|锉|锯|拉|敲|打磨|磨|折|推拉)[\w-]{0,12})",
                    q,
                )
            )
            and not (
                _ACTUATOR.search(q)
                or _NOT_WORK.search(q)
                or re.search("接着|先|再|然后|松手|放回|移到|送至|放到", q)
            )
            and (typ := _direction(held["job"]))
        ):
            a["object"] = held["obj"]
            _work(
                a,
                ledger,
                typ,
                "动作对象已在手中，按实际加工方向和行程判断",
                held["job"],
            )
            out.append(a)
            continue
        if (
            cycle_condition(q) == "unit"
            and out
            and compatible(out[-1], a)
            and _safe(out[-1])
            and out[-1]["actionFamily"] == "Z"
            and _BACK_FORTH.search(text(out[-1]))
            and out[-1]["parameters"].get("类型") == "动作次序"
            and 0 <= order[a["segmentIds"][0]] - order[out[-1]["segmentIds"][-1]] <= 1
        ):
            _merge(out[-1], a, False)
            for event in ledger.linked(a):
                event.update(relation="伴随动作", standalone=False)
            out[-1]["linkBasis"] = "计次定义说明一次往返的组成，不重复累计"
            continue
        if cycle_condition(q):
            out.append(a)
            continue
        if (
            a["actionFamily"] == "B"
            and _MANUAL_IMPRINT.search(q)
            and re.search(r"字模|钢印|印模|印章|图章|冲子|冲头", q)
            and re.search(r"打印记|打字印|压印|敲印|盖章|盖印", q)
            and not (_ACTUATOR.search(q) or _NOT_WORK.search(q) or _SEQUENCE.search(q))
            and state(q) == "完成"
            and (direction := _direction(q))
        ):
            _work(a, ledger, direction, "手工印记作用于工件，未见独立操纵设备控制件")
        p = out[-1] if out else None
        if (
            not p
            or not _safe(p)
            or not compatible(a, p)
            or order[a["segmentIds"][0]] > order[p["segmentIds"][-1]] + 1
        ):
            p = None
        x = text(p) if p else ""
        if (
            p
            and p["actionFamily"] == "Z"
            and _BACK_FORTH.search(x)
            and (_EDGE.search(x) or _ONE_TOOL.search(x) or p["tool"])
            and re.fullmatch(
                rf"(?:加工|研磨|摩擦|作业|进行)(?:共)?{NUM}(?:次|趟|遍|回)", q
            )
        ):
            _merge(p, a, False)
            _work(p, ledger, "动作次序", "往返动作与加工次数是同一循环")
            continue
        if (
            p
            and p["actionFamily"] == "Z"
            and re.fullmatch(
                r"(?:共计|合计|一共|连续|总共|累计|执行|完成|完毕|操作完成|作业完成|操作完毕|做完)",
                q,
            )
        ):
            _merge(p, a, False)
            continue
        # Direction sometimes follows the operative predicate, for
        # example as a separate count. A new site or new stroke is excluded.
        if (
            p
            and p["actionFamily"] in ("", "Z", "P")
            and _EDGE.search(x)
            and not _NOT_WORK.search(x)
            and not _ACTUATOR.search(x)
            and re.fullmatch(
                rf"(?:单向|来回|往返|往复|反复|双向)(?:共|合计|重复|连续)?{NUM}(?:趟|下|遍|次|回|个?循环)",
                q,
            )
            and state(x) == "完成"
            and state(q) == "完成"
        ):
            _merge(p, a, False)
            _work(
                p,
                ledger,
                "动作次序" if _BACK_FORTH.search(q) else "一个动作",
                "按后文给出的工作方向及循环次数",
            )
            continue
        if (
            p
            and p["actionFamily"] == "Z"
            and _TURN.search(x)
            and x.endswith(("到", "至", "直至", "直到"))
            and re.fullmatch(
                r"(?:接触|碰到|抵住|贴合|贴紧|抵到)(?:端面|底面|下表面|支撑面|限位面|止点|限位|挡块|端部|底部|螺母|垫片)",
                q,
            )
        ):
            _merge(p, a, False)
            p["linkBasis"] = "接触面是旋转行程的终点，不单列一次拿取"
            continue
        if join := _method_pair(p, a, x, q, ledger, order):
            if join == "later":
                out[-1] = a
            continue
        if _cycle_detail(p, a, x, q, ledger):
            continue
        if pair := _point_work(a, ledger, q):
            out.extend(pair)
            continue
        if a["actionFamily"] == "P" and a["fragments"]:
            from .instruments import _separate_work

            if operation := _separate_work(a, ledger):
                out.extend((a, operation))
                continue
        if p and p["actionFamily"] == "Z" and _BACK_FORTH.search(x):
            if re.fullmatch("共|一共|合计|累计|共计|总共", q):
                _merge(p, a, False)
                continue
            effect = _POINT_STROKE.fullmatch(q)
            if (
                effect
                and re.search(r"推|拉|移动|运[用动]|带动|来回|往复", x)
                and re.search(r"锉刀|刷|海绵|抹布|工具|锯|砂纸|刮刀", x)
                and not re.search("另|再|继续|同时|换|独立|取", q)
            ):
                _merge(p, a, False)
                p["method"] = q
                p["linkBasis"] = "加工说明补充同一工具往返的目的"
                continue
        if (
            p
            and p["actionFamily"] == "Z"
            and len(out) >= 2
            and out[-2]["actionFamily"] == "Z"
            and compatible(out[-2], p)
            and out[-2]["parameters"].get("类型") != "固定或松开"
            and (
                both := re.fullmatch(
                    rf"(?:两|二|2)(?:次|个)(?:工作|动作|执行|工作动作)?(?:行程|距离)(?:都|均|各)(?:为|是|走)?({NUM}\s*(?:cm|mm|厘米|毫米))",
                    q,
                    re.I,
                )
            )
        ):
            apply_facts(out[-2], both[1])
            out[-2]["assumptions"].append(
                "距离沿用两次执行等行程的共同说明，请核实适用范围"
            )
        if p and p["actionFamily"] == "Z" and note(q) == "stroke":
            _merge(p, a, False)
            for m in re.finditer(rf"{NUM}\s*(?:cm|mm|厘米|毫米)", q, re.I):
                apply_facts(p, m[0])
            if re.search("单程|每趟", q):
                from .semantic_facts import review

                review(p, "请核对完整往返的执行距离")
            continue
        if (
            p
            and re.search(
                r"的(?:锁紧|紧固|夹紧)(?:套|螺母|销|环|垫圈|螺钉)(?:短程|短距离|短促)?$",
                x,
            )
            and re.match(
                r"(?:用力|使劲|施力|短程|最后)?(?:拧紧|旋紧|拧松|压紧|锁紧)", q
            )
            and not re.search("取出|装入|放到|压下|套上|转到|再|移到", x)
        ):
            _merge(a, p, False)
            ordered([a], order)
            _work(
                a, ledger, "固定或松开", "紧固件名称与本次紧固动作共用同一施力证据", q
            )
            out[-1] = a
            continue
        if (
            p
            and re.fullmatch(
                r"(?:用|以)?(?:很|一次|一个|最后)?(?:短促|短程|短距离)(?:的)?(?:力|力量|劲)?(?:作|进行|做)?",
                x,
            )
            and _FASTEN.search(q)
        ):
            _merge(a, p, False)
            ordered([a], order)
            _work(a, ledger, "固定或松开", "短程施力和紧固目的在同一操作中")
            out[-1] = a
            continue
        if (
            p
            and p["actionFamily"] == "Z"
            and re.fullmatch(
                rf"(?:(?:整个|本次|上述|该|这段)?(?:动作|操作|行程|循环|过程))?(?:连续|一共|总共|总计|共|合计|连续共|完成)(?:做|操作|进行|执行|完成)?({NUM})(?:[个次趟]?(?:完整)?(?:循环|来回|往返)|次|下|遍|回|趟|记)",
                q,
            )
        ):
            _merge(p, a, False)
            # The total is separate from the one stroke in each operation.
            n = number(re.search(NUM, q)[0])
            if n >= 1 and n == int(n):
                if re.search("每|一去一回|算一|一趟", x) and p["quantity"] == 1:
                    p["quantity"] = None
                put(p, "quantity", n)
            if re.search(r"往返|来回", q) and p["parameters"].get("类型") == "一个动作":
                p["parameters"]["类型"] = "动作次序"
            continue
        if (
            p
            and p["actionFamily"] == "Z"
            and re.fullmatch(
                r"(?:这|这样|一去一回|以上|两程)?(?:合起来|总共)?(?:算|为|是|组成|构成)(?:一|1)个?(?:往返|回合|双向动作|完整循环|循环)",
                q,
            )
        ):
            _merge(p, a, False)
            if p["parameters"].get("类型") in (None, "一个动作", "动作次序"):
                p["parameters"]["类型"] = "动作次序"
            continue
        if p and p["actionFamily"] == "Z" and _STROKE_EXPLANATION.fullmatch(q):
            _merge(p, a, False)
            for e in ledger.linked(a):
                e.update(standalone=False, relation="伴随动作")
            continue
        if (
            p
            and p["actionFamily"] == "Z"
            and p["parameters"].get("类型") == "动作次序"
            and (paired := _PATH_PAIR.fullmatch(q))
        ):
            _merge(p, a, False)
            unit = 0.1 if paired[2].lower() in ("mm", "毫米") else 1
            put(p, "距离cm", number(paired[1]) * unit * 2)
            continue
        if a["actionFamily"] == "K" and (
            a.get("verb")
            in ("转身", "弯腰", "站起", "直起", "下蹲", "坐下", "上台阶", "上梯子")
            or re.search("原地.{0,6}转|身体.{0,6}转|转身|直起腰|屈膝", q)
        ):
            out.append(a)
            continue
        if (
            _ACTUATOR.search(q)
            or _NOT_WORK.search(q)
            or _SEQUENCE.search(q)
            or state(q) != "完成"
            or note(q)
        ):
            out.append(a)
            continue
        if split := _split(a, ledger, q):
            out.extend(split)
            continue
        if p and p["actionFamily"] == "Z" and _SIMPLE.fullmatch(q):
            _merge(p, a, False)
            _work(p, ledger, "一个动作", "原文明确为一次独立工作行程")
            continue
        if p and not _ACTUATOR.search(x) and not _NOT_WORK.search(x):
            if (
                len(x) + len(q) < 100
                and _OPPOSE.search(x + "，" + q)
                and re.search(
                    r"算一(?:回|次|遍|趟|个循环)|组成一次|算一个往返|为一周期", q
                )
            ):
                _merge(p, a, False)
                _work(p, ledger, "动作次序", "往、返是同一工件的一个完整循环")
                p["quantity"] = None
                if (
                    len(out) > 1
                    and _safe(out[-2])
                    and compatible(out[-2], p)
                    and not out[-2]["actionFamily"]
                    and re.fullmatch(
                        r"[^，]{1,18}(?:做|作|进行)(?:耐久|磨合|试行|往复)(?:试验|测试|动作)?",
                        text(out[-2]),
                    )
                ):
                    lead = out.pop(-2)
                    _merge(p, lead, False)
                    ordered([p], order)
                    p["method"] = text(lead)
                continue
            if (
                _RESET.search(q)
                and not _NEG_RESET.search(q)
                and (p["actionFamily"] == "Z" or _EDGE.search(x))
                and not re.search("另|换|重新取|再拿|后将|改用|随后|下一", q)
                and re.search(r"每|都|均|必须|再[扳拧压刮]", q)
            ):
                _merge(p, a, False)
                _work(
                    p, ledger, "移回和一个动作", "同一执行循环包含准确移回再作用的要求"
                )
                continue
            if (
                _RESET.search(x)
                and not _NEG_RESET.search(x)
                and _EDGE.search(q)
                and re.search(r"每|准确|精确", x)
                and not re.search("换|从|另|随后|另外", q)
            ):
                _merge(p, a, False)
                _work(
                    p,
                    ledger,
                    "移回和一个动作",
                    "工具准确移回和本次执行共同构成一次循环",
                )
                continue
            if p["actionFamily"] == "Z" and re.fullmatch(
                rf"(?:来回|往返|往复|反复|重复|双向)?(?:共|一共|连着|做|共做|为|算)?(?:{NUM})?(?:个?完整)?(?:回|个循环|次|往返|趟)",
                q,
            ):
                if _BACK_FORTH.search(q) or _BACK_FORTH.search(x):
                    _merge(p, a, False)
                    _work(p, ledger, "动作次序", "方向或次数为同一往返动作的补充")
                    continue
        if (a["actionFamily"] == "B" and not _FASTEN.search(q)) or (
            a["actionFamily"] == "K" and re.search("行走|走到|步行|转身|弯腰", q)
        ):
            out.append(a)
            continue
        typ = _direction(q)
        if (
            not typ
            and re.fullmatch(
                r"(?:向|往|朝)[左右](?:转|拧|扭|旋|转动|旋转)(?:半|1|一)整?(?:圈|周|转)",
                q,
            )
            and (i := order[a["segmentIds"][0]]) > 0
        ):
            ctx = ledger.segments[tuple(ledger.segments)[i - 1]]
            if (
                not ctx.get("boundary")
                and not ctx.get("parallelGroup")
                and all(ctx.get(k, "") == a.get(k, "") for k in ("station", "groupId"))
                and not (
                    a["hand"]
                    and re.search("[左右]手", ctx["text"])
                    and a["hand"] not in ctx["text"]
                )
                and (
                    held := re.fullmatch(
                        r"(?:手[中上里]|[左右]手|已经?|事先|操作者|工人|牢牢|仍|始终|一直|保持){0,4}"
                        r"(?:捏着|握着|抓住|捏住|握住|拿着|手持|拿稳|控制住)(?:一[枚只个件颗])?([\w-]{0,9}?(?:环|套|螺母|螺钉|螺丝|螺帽|螺栓|盖|工件|部件|零件|扳手|螺丝刀))",
                        ctx["text"],
                    )
                )
            ):
                typ = "一个动作"
                a["object"] = held[1]
                a["assumptions"].append("沿用前述手中物体，按一次手部旋转判断")
        if (
            typ
            and not (
                a["actionFamily"] == "Z"
                and a["parameters"].get("类型") == "固定或松开"
                and typ != "移回和一个动作"
            )
            and not (
                a["actionFamily"] == "A" and re.search("取|新拿|拿起|抓起|取下|取出", q)
            )
        ):
            if typ == "一个动作" and not _EDGE.search(q) and not _TURN.search(q):
                out.append(a)
                continue
            if (
                a["actionFamily"] != "Z"
                or a["parameters"].get("类型") != typ
                or a["quantity"] is None
            ):
                _work(a, ledger, typ, "根据施力目的、运动方向和移回条件判断工作行程")
            else:
                # A fully typed stroke may still be anchored to a grip.
                _evidence(a, ledger)
        out.append(a)
    return ordered(out, order)
