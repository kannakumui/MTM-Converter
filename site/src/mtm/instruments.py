"""Bounded H01 association, using actual pickup, use and return evidence.

The word “tool” inside the name of a rack or toolbox is not a patient.
An actual stroke remains separate, as does a move to another application point.
"""

import re

from .professional import evidence_text as text
from .semantic import _lexicon, _merge
from .semantic_facts import apply_facts, review, _precision, NUM
from .sequence import identity
from .ledger import alias
from .qualifiers import kind as note

# Productive instrument heads; a head alone cannot initiate a tool cycle.
_HEAD = re.compile(
    r"(?:[开活]口|棘轮|力矩|扭矩|梅花|两用|套筒|内六角|活动|呆)?扳手|"
    r"(?:标签|贴标|条码|扫描|扫码|读码|吹尘|焊接|点胶|吹气|气动|电动|热熔|打胶|铆钉|扭矩|拧紧|喷油|喷气|喷|风|胶|气|焊|钉|油|水|铆|螺丝)枪|"
    r"(?:钢丝|清洁|油漆|铜丝|硬|软|硬毛|滚筒|毛|漆|板|小|软毛|除尘|清洗|防静电|钢|铜|尼龙|棕毛?)刷|刷子|"
    r"(?:钢丝|尖嘴|斜口|压接|卡簧|剥线|水口|端子|压线|密封|封口|夹|剪|切|铅封|压|老虎|电工)?钳(?:子)?|"
    r"(?:十字|一字|电动|气动)?螺丝刀|(?:游标|数显|千分|钢卷|卷|钢直|钢|直|卡|塞|角)尺|"
    r"(?:美工|裁纸|切纸|刮|锉|铲|切|裁|小|剪|修边|剃|雕刻|打磨|刻|钩)刀|"
    r"(?:钢丝|铁皮|电工|手动|斜口|塑料)剪|"
    r"(?:半圆|圆|扁|平|尖|细|粗|方|三角|整形|什锦|钢)锉(?:刀|子)?(?!削)|"
    r"(?:标记|油性|记号|铅|签字|水性|油漆|粉|钢|红|蓝|黑|马克|描线|标线|划线|打点|标签|点漆|扫描|读码|涂胶|测试|探|电)笔|"
    r"(?:百洁|棉|干|湿|清洁|无尘|抛光|砂|纱|抹|擦拭|擦车|擦洗|擦机|打磨)布|(?:砂|清洁|擦拭|无尘|研磨)纸|(?:橡胶|橡皮|铁|胶|铜|木|羊角|榔|小)?[锤槌](?:子)?|"
    r"套筒工具|海绵块?|角磨机|手电钻|螺丝批|电批|电钻|冲子|压印器|盖章器|打码器|印章|(?:防错|合格|检验|检定|检修|确认|审核|验收|检验合格)章|胶辊|刮板|镊子|錾子|铲子|剪刀|锉子|千分表|百分表|量规|塞规|通规|止规|研磨棒|印模|烙印模|字模|测量仪|扫描仪|读码器|手电筒|抛光块|研磨块|打磨块|磨块|砂块|锯弓|弓锯|滚轮|滚筒刷|打标冲|喷码器|喷壶|压辊|喷涂器|印刷辊|模章|图章|钢印|手锯|刮片"
)
_TAIL = re.compile(
    r"枪|笔|刷|刀|钳|剪|尺|锤|槌|扳手|钳子|刮板|冲子|印模|锉|海绵|仪器|镜|表|布"
)
_BACK = re.compile(
    r"(?:放|挂|插|摆|搁|收|移|递|装|送|还|塞|推|放置|摆放|退|扔|丢|投|归|甩)回|归还|归位|归架|放归|还原位|还到(?:原|架|台|盒|箱|工具|桌|挂|工装|存放)"
)
_TAKE = re.compile(r"拿|取|抓起|提起|掏出|抽出|捡起|捞出|拾起|拎起|接过|拔出|摘下")
_RELEASE = re.compile(
    r"(?<!未)(?<!没)(?:松手|放手|脱手|丢下|松开手|搁下|放下|转交|交给|交到|递给|收好后|放到一旁|搁在一旁|放在一旁|放在旁边)"
)
_USE_POINT = re.compile(
    r"对准|对正|对中|对齐|贴到|贴在|贴住|夹住|夹好|夹在|贴近|抵近|移近|靠近|落到|落在|瞄准?|就位|定位|套上|送到|移至|移到|放到|移近|放至|贴上|放在|靠上|靠到|抵住|靠在|套到|压在|对着|伸向|套在|接触|[靠插卡挂]进|卡在|紧密|指向|端.{0,6}挂在|口.{0,6}朝向|插好"
)
_POINT_ONLY = re.compile(
    r"(?:就位|大致就位|靠上|定位|瞄准|对好|[大粗]致对正|对准|对正|找正|对齐|紧密配合)"
)
_NEW_SITE = re.compile(
    r"另一|另外|下一|再一个|别处|第[二三四五六七八九十2-9]|新(?:的)?[位目工使]|另行|另找|转到|换到|重新去"
)
_NEW_TASK = re.compile(
    r"松开工具|交给|换手|中断|去做|改用|另拿|又拿|重拿|换成|另外取|归还后|放置后|暂存|将.{0,10}放到一边"
)
_AUTO = re.compile(r"自动|自行|设备|机器")
_STOW = re.compile(
    r"托架|工具托|抽屉|挂点|架|座|板|支座|挂钩|原位|原处|原来|盒|箱|柜|台|筒|袋|腰|钩|槽|夹|套|盘|车|口袋|篓|筐|篮|包|篷|水盆"
)
_NAME_PREFIX = re.compile(
    r"^(?:再|最后|随后|然后|接着|现在|就|用完|操作完|完毕|完成|工作|同时|重新|将|把|手中|手里|[左右双]手|原来|原先|(?:按|在)?原[位处]|[这该那此][把件支块个条柄只片张]?|它|其|原|先|工具|整把|立即|马上|立刻|的|用好|随手|直接|小心|轻轻|使用后)+"
)
_EQUIVALENTS = (
    {"扫码枪", "扫描枪", "读码枪", "条码枪"},
    {"卷尺", "钢卷尺"},
    {"印模", "烙印模"},
    {"海绵", "海绵块"},
)


def instrument(a, supplied):
    # Prioritize the patient over incidental source/target equipment.
    q = text(a)
    words = (
        a["object"],
        re.split("放[入到在]|送到|移动到|对着|对准|瞄准|挂回|移到", q, 1)[0],
        a["tool"],
    )
    for slot in words:
        if not slot:
            continue
        for m in _HEAD.finditer(slot):
            if not re.match(
                r"架|座|套(?!到|至|住|上|进|入|向|在|于)|箱|盘|柜|盒|钩|柄|把|管|头|口|挂钩|筒|盖|零件|外壳",
                slot[m.end() :],
            ):
                return m[0]
    for slot in words:
        if not slot:
            continue
        for m in supplied.finditer(slot):
            if m[0] in (
                "工具",
                "辅助工具",
                "手工具",
                "夹具",
                "工装",
                "钩子",
                "量具",
            ) or re.match(
                r"架|座|箱|台|盒|套(?!到|至|住|上|进|入|向|在|于)|钩|柜|筒|柄|口|部件|外壳",
                slot[m.end() :],
            ):
                continue
            return m[0]
    return ""


def same_tool(name, mentioned):
    if name == mentioned or alias(name, mentioned):
        return True
    if any(name in pair and mentioned in pair for pair in _EQUIVALENTS):
        return True
    # A return can name the generic tool family after a specific subtype.
    # Do not equate two different subtypes.
    if mentioned in ("锉刀", "锉", "锉子") and re.fullmatch(
        r".{0,3}锉(?:刀|子)?", name
    ):
        return True
    simple = mentioned.removesuffix("子")
    return bool(_TAIL.fullmatch(simple) and name.removesuffix("子").endswith(simple))


# Unambiguously terminal lay-down with a named tool and storage
# surface. "放到工件上" can be another application point.
_STOW_TOOL = re.compile(
    r"(?:用完后?|随后|再|最后|然后|接着|随手|放下|顺手|[左右双]手){0,3}(?:将|把)?(?P<item>[\w-]{1,12}?)"
    r"(?:往|向|在|移至|放在|搁在|放到|挂在|挂到|插到|送到|归到|丢到)(?P<site>[\w-]{0,10}?(?:工具架|工具台|工具箱|工具柜|挂架|原处|原位|原座|笔筒|桌|存放架|刀架|挂钩|收纳盒|支座|工具车|一边|一旁|旁边))"
    r"(?:上|里|中|内|旁|边)?(?:一?(?:搁|放|挂|插|丢|摆)(?:下|好|上|稳|着)?)?"
)


def return_of(q, name):
    if stow := _STOW_TOOL.fullmatch(q):
        patient = stow["item"]
        return patient in {"它", "其", "该工具", "工具"} or same_tool(name, patient)

    back = _BACK.search(q)
    if back and "自动" in q[: back.start()] and "后" in q[back.end() :]:
        back = _BACK.search(q, q.index("后", back.end()) + 1)
    if not back:
        return False
    lead = q[: back.start()]
    lead = re.split(r"后|完毕|完|结束|随后|然后|已经|，", lead)[-1]
    lead = _NAME_PREFIX.sub("", lead.removeprefix("了")).strip("的")
    if not lead:
        # A postposed patient (“放回零件”) must also agree.
        tail = q[back.end() :]
        return not tail or bool(
            _STOW.search(tail)
            or re.match("去|来|到|至|原|了|并|时|手|走|处", tail)
            or same_tool(name, tail)
        )
    if re.search(r"另[一把个只件]|零件|工件|物料|产品|料盒|包装|垫片", lead):
        return False
    if re.search("换|改|其他|不同", lead):
        return False
    explicit = _HEAD.search(lead)
    if explicit:
        return same_tool(name, explicit[0])
    return (
        same_tool(name, lead)
        or lead in ("笔", "枪", "钳", "刀", "毛刷")
        and name.endswith(lead)
    )


def _same(a, b):
    from .continuity import compatible

    return compatible(a, b) and identity(a) == identity(b)


def _safe_gap(a, b, ledger, order, ids):
    from .scope import visual_guidance
    from .process_scope import passive_wait

    begin = order[a["segmentIds"][-1]]
    end = order[b["segmentIds"][0]]
    if end < begin or end - begin > 10:
        return False
    if end > begin + 1:
        # A worker releasing the tool or a manual cut must not disappear
        # merely because it does not contribute to hand time.
        from .cycle_note import condition as cycle_condition

        for sid in ids[begin + 1 : end]:
            record = ledger.segments[sid]
            if (
                not _AUTO.search(record["text"])
                and cycle_condition(record["text"]) != "free"
                and not visual_guidance(record["text"])
                and not passive_wait(record["text"])
                or _RELEASE.search(record["text"])
                or record.get("boundary")
            ):
                return False
    return True


def _position(t):
    return bool(
        (_POINT_ONLY.fullmatch(t) or _USE_POINT.search(t))
        and not _NEW_SITE.search(t)
        and not re.search(
            "检查|核对|按下|扳动|放回|剪断|单向|擦去|反复|来回|重新拿|另取|松手", t
        )
    )


def _use(t):
    return bool(
        re.search(
            r"(?:喷|吹|焊|刷|压|测|切|划|擦|写|敲|扫|锉|锯|印|磨|量|打|剪|用|操作)(?:完|毕|后|好)",
            t,
        )
    )


def _complete(take, back, name, points, ops, ledger):
    for p in points:
        _merge(take, p, False)
        take["target"] = p["target"] or take["target"]
        apply_facts(take, text(p))
    # Use point after the tool name takes priority over a noun
    # introduced by a storage rack. Keep distances as parameters, not sites.
    first_point = take["target"]
    for _, clause in take["fragments"]:
        if site := re.search(
            r"(?:瞄准|对准|对正|套到|套在|靠上|对齐|夹住|夹好|抵住|贴到|贴住|贴在|贴近|对着|靠在|抵在)([^，；。]{1,20})$",
            clause,
        ):
            if not re.search(
                r"厘米|毫米|cm|mm|再|然后|并|取下|按下|用力|施力|旋转|拧|压紧", site[1]
            ):
                first_point = site[1]
    if first_point and first_point != name:
        take["target"] = first_point
    _merge(take, back, False)
    take.update(
        actionFamily="H",
        verb="放回",
        tool=name,
        object=name,
        method=take["method"] or "定位",
        ruleHints=["H01"],
    )
    for k in ("重量kg", "重量档", "抓取", "难搬", "类型"):
        take["parameters"].pop(k, None)
    apply_facts(take, text(back))
    _precision(take, text(take))
    take["linkBasis"] = "同一工具的取用、首个使用点和归还合计，工作行程另列"
    take["assumptions"].append("按同一工具连续控制，核实未中途松手后改做其他任务")
    take["evidence"] = "uncertain"
    point = take["target"]
    subsequent = False
    for op in reversed(ops):
        if op["actionFamily"] == "P" and op["target"]:
            subsequent = True
            point = re.sub(
                r"(?:然后|再次|再|也|同样)?(?:用力|施力|使劲|短促用力)$",
                "",
                op["target"],
            )
            if not op["object"] or name in op["object"]:
                op["object"] = name
                op["target"] = point or op["target"]
            if _SITE_CHANGE.fullmatch(text(op)):
                # A planned change of use point on a held tool is not a
                # handoff. Mark it independent only inside a verified H path.
                for event in ledger.linked(op):
                    if (
                        event["executionStatus"] == "完成"
                        and event["actionConcept"]
                        in ("transfer", "move", "orient", "place", "unknown")
                        and not event["parallelGroup"]
                        and event["relation"] not in ("重复观察", "未执行")
                    ):
                        event.update(
                            standalone=True,
                            relation="独立动作",
                            actionConcept="place",
                            tool=name,
                        )
                        if op["issue"] == "请确认动作类别与独立操作目的":
                            op["issue"] = ""
        if (
            point
            and op["actionFamily"] == "Z"
            and (not op["object"] or name in op["object"])
            and name not in point
            and len(point) <= 22
        ):
            op["object"] = point
        if not op["tool"] and op["actionFamily"] in ("Z", "B", "P"):
            op["tool"] = name
        if (
            not subsequent
            and not take["target"]
            and op["object"]
            and op["actionFamily"] == "Z"
            and not same_tool(name, op["object"])
            and not re.match("每|来回|往返|扳完", op["object"])
        ):
            take["target"] = op["object"]
    if not take["target"]:
        review(take, "需核对工具使用点及首次定位精度")


def _feedback(ops):
    """A read-out or a signal from the same tool can be observed while
    it is still held. A separate inspection of another part is a boundary."""
    executed = False
    for op in reversed(ops):
        t = text(op)
        if op["actionFamily"] == "B":
            if re.search(r"扳机|触发|喷枪|扫码|读码|开关|按钮|启动键", t):
                executed = True
        elif op["actionFamily"] == "VA" and not re.search(
            "读|示值|刻线|数值|刻度|数字|测量", t
        ):
            if not executed or not re.search(
                r"指示灯|[红绿黄蓝白橙色]灯|信号灯|状态灯|显示灯|提示灯|[量源压度]灯|提示信号|显示结果",
                t,
            ):
                return False
            if re.search(r"另一|其他|别处|机床|设备上|墙上|远处|离开|转身|放下", t):
                return False
    return True


def _return_subject(out, back, order):
    """A prenominal tool name can have its own segment before the return.
    Reattach literal evidence only for a bare, unqualified instrument."""
    if not out or not _BACK.search(text(back)):
        return
    name = out[-1]
    term = text(name)
    if (
        not _same(name, back)
        or order[back["segmentIds"][0]] - order[name["segmentIds"][-1]] not in (0, 1)
        or not _HEAD.fullmatch(term)
        or name["parameters"].get("类型")
        or name["quantity"] not in (None, 1)
        or not re.match(
            r"^(?:随后|然后|再|用完后|最后|接着|立即|随即)?(?:(?:放|挂|丢|搁|收|插|摆|送|归|移|退)回|归还|归位|放归|归架)",
            text(back),
        )
        or re.search("工件|产品|零件|另一个", text(back))
    ):
        return
    if not any(
        x["actionFamily"] in ("A", "H") and term in text(x) for x in out[-12:-1]
    ):
        return
    out.pop()
    _merge(back, name, False)
    back["object"] = term
    back["fragments"].sort(key=lambda f: order[f[0]])
    back["segmentIds"].sort(key=order.get)


# Recover a work predicate governed by an actual tool noun. A missing
# return must leave an open A or P; this stage never creates H on its own.
_MARK = re.compile(
    rf"(?P<line>划|画|绘|标|描)(?:上|出|了)?(?:一|1)(?:道|条|个|笔)?(?:直|短|横|竖|斜|纵|细|长|竖直|平行|垂直|水平|标记|定位|记号|标识)?(?:线条?|记号|标记|标识|横|竖|道|杠|点|圆圈|圈)|"
    rf"(?P<print>盖章|盖印|盖|印|压印|印上|盖上|打印记|打标|打点|贴上?|打孔|冲孔|[冲打](?=(?:{NUM})(?:个?孔|下))|敲击|敲打|点涂|点胶|点(?=(?:{NUM})(?:次|下|个|点)(?:[红黄白蓝绿黑]?漆|油|胶)))(?:了)?(?:{NUM})(?:次|下|遍|记|个|张|枚|处|点|孔)(?:标签|标贴|标记|印记|印章|钢印|记号|合格章|图案|孔|标识|点|[红黄白蓝绿黑]?漆|油|胶)?"
)
_RUB = re.compile(
    r"(?:来回|往复|往返|反复|单向|顺向|单程|连续单向|从左向右|从右向左)(?:摩擦|磨擦|打磨|磨|清理|擦洗|擦拭|擦|刷洗|刷|刮|锉削|锉|研磨|抛光|滚压|涂|喷涂|切割|锯)[\w-]{0,12}|"
    rf"(?:锉削|打磨|刷洗|研磨|擦拭|摩擦|磨擦|抛光|滚压|切割|擦洗|锯切)(?:了|共|各)?{NUM}(?:个|次|趟|轮)?(?:来回|往返|往复)"
)
_SITE_CHANGE = re.compile(
    r"(?:再|随后|继续|然后|又|接着|把它|将它|将其|[左右双]手){0,3}(?:转移|移动|移|挪|送|换|转|平移|横移|伸|靠)(?:到|至|向|往|去|近)([\w-]{1,16}?)"
)
_SITE_START = re.compile(
    r"(?:随后|再|然后|接着|继续|先|用它|用其)?(?:在|沿着?|朝|对着|对准|对正|往|于|贴着|对|靠在|到|向)([\w-]{1,18}?)"
)
_DETAIL = re.compile(
    r"(?:每次|每一趟)?(?:回程|回位|移回|返回|退回|复位)(?:时|的)?(?:不用|无需|不需要|不需|无须|不须|不要求|不必|不)(?:再|精确|准确)?(?:定位|对准|对位|精度)|(?:不必|无需|不需|不用|没有|不要求)(?:回程|移回|回位|返回)(?:定位|精度|对准)"
)
_BINDING = re.compile(
    r"(?:使用|用|拿起|拿|拿取|取出|取下|抓起|取起|取|摘下|拔出|抽出|取来|提起|捡起)(?:一[支只把个条张块枚件]?|1[支只把个条张块枚件]?|一个|一柄|了|一根|一卷|该|这把|这支|小|大|专用|一只|一片){0,3}$"
)


def work_roles(q, rows):
    """Restore distinct physical evidence when a tool name swallowed its
    predicate. Feed the ordinary ledger before resolving tool continuity."""
    if len(rows) != 1 or rows[0]["actionConcept"] not in (
        "unknown",
        "acquire",
        "place",
        "move",
        "tool",
    ):
        return
    mark = _MARK.search(q)
    m = mark or _RUB.search(q)
    if not m or m.end() != len(q) or _AUTO.search(q):
        return
    row = rows[0]
    head = _HEAD.search(q, 0, m.start())
    prefix = q[: m.start()]
    lead = prefix[head.end() :] if head else prefix
    lead = lead.rstrip("后并再又")
    move = _SITE_CHANGE.fullmatch(lead)
    site = _SITE_START.fullmatch(lead)
    if (lead and not (site or move)) or (
        head and not _BINDING.search(q[: head.start()])
    ):
        return
    if head and row["actionConcept"] != "acquire":
        return
    if not head and (not (move or site) or not mark):
        return
    if not head and not move and row["actionConcept"] != "unknown":
        return
    if move and not head and row["actionConcept"] not in ("move", "place"):
        return
    if _RELEASE.search(lead) or re.search(
        "放下|取出|拿起|取走|再次抓|停下|操作员|启动|检查|核对|自动", lead
    ):
        return
    tool = head[0] if head else ""
    if head:
        row.update(object=tool)
    elif move:
        row.update(targetLocation=move[1])
    elif site:
        rows.clear()
    verb = (
        (mark["line"] or mark["print"])
        if mark
        else re.sub(
            r"^(?:往返|来回|往复|反复|单向|单程|连续单向|从左向右|从右向左)", "", m[0]
        )[:1]
    )
    rows.append(
        dict(
            actionConcept="force",
            originalVerb=verb,
            position=q.find(verb, m.start()),
            object=site[1] if site else move[1] if move else "",
            hand=row["hand"],
            sourceLocation="",
            targetLocation="",
            tool=tool,
            hypotheses=["force"],
            lexemes=[],
        )
    )


def _separate_work(a, ledger):
    """A work verb can be captured inside the target of a held move.
    Preserve the earlier hold and all move parameters on the placement.
    Only divide an evidenced stroke at a bounded work point.
    """
    if a["actionFamily"] != "P" or not a["target"] or not _HEAD.search(a["object"]):
        return None
    sid, last = a["fragments"][-1]
    work = _MARK.search(last) or _RUB.search(last)
    if not work or work.end() != len(last):
        return None
    prefix = last[: work.start()]
    point = _SITE_CHANGE.fullmatch(prefix)
    if (
        not point
        or not point[1]
        or a["target"] not in (point[1], point[1] + work[0])
        or re.search(
            "后再|然后|另外|归还|按下|取出|拿起|松开|确认|自动|用于|准备|计划|待|是否|避免|不|未",
            last,
        )
    ):
        return None
    from .semantic import _new
    from .scope import state
    from .strokes import _direction, _work

    if state(last) != "完成":
        return None
    op = _new(ledger.segments[sid], work[0], a["hand"])
    op.update(tool=a["object"], object=point[1])
    for key in ("actor", "station", "groupId", "stepId"):
        if key in a:
            op[key] = a[key]
    _work(
        op,
        ledger,
        _direction(work[0]) or "一个动作",
        "持有工具移至明确工作点后单独执行，移放与工作分别计量",
    )
    if work.re is _MARK:
        op["verb"] = work["line"] or work["print"]
    a["fragments"][-1] = (sid, prefix)
    a.update(target=point[1], tool=a["object"])
    if a["quantity"] == op["quantity"] and not re.search(NUM, prefix):
        a["quantity"] = None
    return op


def _recover_use(actions, ledger, names):
    """Recover lost work and site boundaries, preserving exact input quotes.

    Commit a combined fragment only if every part can be accounted for.
    Distinct physical predicates map to disjoint spans, even on the same line.
    """
    from .semantic import _new, _set
    from .strokes import _work, _safe, _direction
    from .scope import state

    out = []
    restored = False
    for pos, a in enumerate(actions):
        if not _safe(a) or not a["fragments"] or len(a["fragments"]) > 6:
            out.append(a)
            continue
        sid, first = a["fragments"][0]
        # A second site bracketed by work on the held instrument remains
        # an independent placement, even if the tool noun is elided.
        if (
            not a["actionFamily"]
            and len(a["fragments"]) == 1
            and out
            and pos + 1 < len(actions)
            and (point := _SITE_CHANGE.fullmatch(first))
            and _same(out[-1], a)
            and _same(a, actions[pos + 1])
            and out[-1]["actionFamily"] == "Z"
            and actions[pos + 1]["actionFamily"] == "Z"
            and not re.search(
                "拿|换手|动作|按键|开关|工具|压紧|另做|检查|确认|更换|松手|放下|接着",
                point[1],
            )
            and re.search("侧|角|面|点|孔|处|边|端|位|壁|第|[上下左右]方", point[1])
            and state(first) == "完成"
        ):
            _set(
                a,
                "P",
                "移至",
                "P01",
                object=out[-1]["tool"],
                target=point[1],
                heldConfirmed=True,
            )
            a.update(
                evidence="uncertain",
                linkBasis="两次执行之间明确更换使用点，核实是否一直使用同一工具",
            )
        if (
            out
            and _same(out[-1], a)
            and out[-1]["actionFamily"] == "Z"
            and out[-1]["parameters"].get("类型") == "动作次序"
            and _DETAIL.fullmatch(text(a))
        ):
            _merge(out[-1], a, False)
            out[-1]["linkBasis"] = "原文说明回程无需精确定位，作为同一往复行程的条件"
            continue
        if not (
            _MARK.search(first)
            or _RUB.search(first)
            or (a["actionFamily"] in ("Z", "") and _TAKE.search(first))
        ):
            out.append(a)
            continue
        title = instrument(a, names)
        start = first.find(title) if title else -1
        pickup = (
            start > 0
            and _BINDING.search(first[:start])
            and not _BACK.search(first)
            and a["actionFamily"] in ("", "Z", "A")
            and not _RELEASE.search(first)
        )
        end = start + len(title) if pickup else 0
        if not pickup:
            # Resolve an otherwise omitted tool only locally. A different
            # named tool, second acquisition or intervening task ends it.
            anchored = False
            for prev in reversed(out[-6:]):
                if (
                    not _same(prev, a)
                    or _RELEASE.search(text(prev))
                    or _BACK.search(text(prev))
                ):
                    break
                if prev["actionFamily"] == "A":
                    prior = instrument(prev, names)
                    if prior and (not title or same_tool(prior, title)):
                        title = prior
                        anchored = True
                        break
                    break
                if prev["actionFamily"] not in ("P", "Z"):
                    break
            if not anchored:
                out.append(a)
                continue
        chunks = []
        if pickup:
            prefix = first[:end]
            take = _new(ledger.segments[sid], prefix, a["hand"])
            take.update(
                station=a.get("station", ""),
                groupId=a.get("groupId", ""),
                stepId=a.get("stepId", ""),
            )
            _set(take, "A", "拿取", "A01", object=title, tool=title, origin=a["origin"])
            apply_facts(take, prefix)
            chunks.append(take)
        for j, (s, raw) in enumerate(a["fragments"]):
            if not j:
                raw = raw[end:]
            if not raw:
                continue
            if chunks and chunks[-1]["actionFamily"] == "Z" and _DETAIL.fullmatch(raw):
                chunks[-1]["fragments"].append((s, raw))
                if s not in chunks[-1]["segmentIds"]:
                    chunks[-1]["segmentIds"].append(s)
                continue
            # The first pass can have joined the tool return to its
            # acquisition across a work clause. Restore the original span
            # before asking the ordinary H01 checks to close the cycle.
            if (
                pickup
                and j == len(a["fragments"]) - 1
                and j
                and chunks
                and chunks[-1]["actionFamily"] == "Z"
                and state(raw) == "完成"
                and not (_TAKE.search(raw) or _RELEASE.search(raw))
                and (stow := _BACK.search(raw))
                and return_of(raw, title)
                and not re.search(
                    "每次|回程|自动|拆卸|换手|另外|另一|判读|检查|计算|同时|取下|交给",
                    raw,
                )
            ):
                back = _new(ledger.segments[s], raw, a["hand"])
                _set(
                    back,
                    "P",
                    stow[0],
                    "P01",
                    object=title,
                    tool=title,
                    target=raw[stow.end() :],
                    heldConfirmed=True,
                )
                apply_facts(back, raw)
                chunks.append(back)
                restored = True
                continue
            if (
                pickup
                and j
                and chunks[-1]["actionFamily"] == "Z"
                and state(raw) == "完成"
            ):
                held = re.fullmatch(
                    r"(?:持|握着|拿着)([\w·-]{1,10}?)((?:移|挪|送|转|移动|换)(?:到|至|向)[\w·-]{1,16})",
                    raw,
                )
                if (
                    held
                    and same_tool(title, held[1])
                    and (change := _SITE_CHANGE.fullmatch(held[2]))
                    and not re.search(
                        "取出|拿起|换手|另取|检验|观察|按下|压入|松手|自动|扫码|单独|放下|[擦划涂刷锉敲磨]",
                        change[1],
                    )
                ):
                    move = _new(ledger.segments[s], raw, a["hand"])
                    _set(
                        move,
                        "P",
                        "移至",
                        "P01",
                        object=title,
                        tool=title,
                        target=change[1],
                        heldConfirmed=True,
                    )
                    move.update(
                        evidence="uncertain",
                        linkBasis="工具离开前一使用点，后续移放单列",
                    )
                    chunks.append(move)
                    continue
            mark = _MARK.search(raw)
            m = mark or _RUB.search(raw)
            if (
                not m
                or m.end() != len(raw)
                or state(raw) != "完成"
                or _AUTO.search(raw)
            ):
                break
            location = raw[: m.start()]
            lead = location.rstrip("后并再又")
            point = _SITE_CHANGE.fullmatch(lead)
            at = _SITE_START.fullmatch(lead)
            if (
                lead
                and not point
                and not at
                and not re.fullmatch(
                    r"(?:轻轻|用力|再|先|一次|单向|随后|接着|然后|直接|快速){1,3}", lead
                )
            ):
                break
            if re.search(
                "按下|取出|拿起|检查|先后|交给|移回|转回|放入|放下|松手|同时|独立|核对",
                lead,
            ):
                break
            if point:
                move = _new(ledger.segments[s], lead, a["hand"])
                _set(
                    move,
                    "P",
                    "移至",
                    "P01",
                    object=title,
                    tool=title,
                    target=point[1],
                    heldConfirmed=True,
                )
                move.update(
                    evidence="uncertain",
                    linkBasis="在新位置再次使用同一工具，移至下一使用点单列",
                )
                chunks.append(move)
                raw = raw[len(lead) :]
            op = _new(ledger.segments[s], raw, a["hand"])
            op["tool"] = title
            if at:
                op["object"] = at[1]
            typ = "一个动作" if mark else _direction(m[0])
            if not typ and not mark:
                typ = (
                    "动作次序" if re.search("来回|往复|往返|反复", m[0]) else "一个动作"
                )
            _work(
                op, ledger, typ, "工具使用的工作行程单独计量，复核方向和具体次数", raw
            )
            if mark:
                op["verb"] = mark["line"] or mark["print"]
            chunks.append(op)
        else:
            if (
                not pickup
                and len(chunks) == 1
                and a["actionFamily"] == "Z"
                and chunks[0]["object"]
                and not a["object"]
            ):
                a["object"] = chunks[0]["object"]
            if chunks and (
                len(chunks) > 1
                or (not pickup and a["actionFamily"] in ("", "A", "P"))
                or (
                    not pickup
                    and a["actionFamily"] == "Z"
                    and not a["parameters"].get("类型")
                    and _MARK.search(first)
                )
                or (pickup and a["actionFamily"] in ("Z", ""))
            ):
                for child in chunks:
                    for key in ("groupId", "station", "stepId", "actor", "boundary"):
                        if key in a:
                            child[key] = a[key]
                out.extend(chunks)
                continue
        out.append(a)
    if restored:
        positions = {sid: i for i, sid in enumerate(ledger.segments)}
        out.sort(key=lambda a: positions[a["segmentIds"][0]])
    return out


_HELD_PREFIX = re.compile(
    r"(?:用|以|使用|手[中里上]|[左右]手|手|的|已|经|原先|事先|仍|保持|持|抓着|握|握住|拿着|握着|捏住|拿稳|抓住|一[支块把个张]){1,8}"
)
_HELD_SUFFIX = re.compile(r"(?:(?:已|已经)(?:就位|定位|对好位置))?")


def _held_tool(q, with_work=False):
    """A single instrument must be the patient of a positive hold."""
    if (
        not q
        or len(q) > 68
        or not re.search("手|持|抓|握|捏|拿稳|拿着|就位|已经定位", q)
    ):
        return None
    hits = list(_HEAD.finditer(q))
    if len(hits) != 1:
        return None
    m = hits[0]
    prefix = q[: m.start()]
    if not (
        _HELD_PREFIX.fullmatch(prefix)
        or (not prefix and re.search("已(?:经)?(?:就位|定位)", q))
    ):
        return None
    tail = q[m.end() :]
    if with_work:
        if not tail or re.search(
            "工位|机床|挂回|架上|盒中|箱内|挂钩|收回|换手|转交|取出|放下|还给|放回|同时|松手|夹具|自动|另取",
            tail,
        ):
            return None
    elif not _HELD_SUFFIX.fullmatch(tail):
        return None
    return m[0], tail


def _infer_tool(a, ledger, ids, order):
    """Find a supported tool for a work stroke without creating a pickup.

    Stop at the previous immediately adjacent clause, actor change, conflict
    or handover. These annotations do not make a candidate a confirmed row.
    """
    from .strokes import _safe, _EDGE, _work, _direction
    from .scope import state

    if a["actionFamily"] not in ("", "Z") or a["tool"] or not _safe(a):
        return
    q = text(a)
    if not q or state(q) != "完成":
        return
    if (explicit := _held_tool(q, True)) and _EDGE.search(explicit[1]):
        name, work = explicit
        if not a["actionFamily"]:
            if not re.fullmatch(
                r"(?:沿着?|在|对|朝|向)?[\w-]{0,10}?(?:擦洗|锉削|打磨|刷洗|研磨|擦拭|除尘|刮除|压印|打点|擦|涂|敲|磨|锉|刮|锯|刷|画|划|拧|剪|冲)[\w-]{0,14}",
                work,
            ) or re.search(
                "不|未|没|用于|用来|以便|准备|应该|可能|打算|防止|避免|禁止|计划|是否|读|判断|检查|启动|按钮|开关|然后|接着|放到|拿起|走到|安装|调节|更换|去取|再",
                work,
            ):
                return
            _work(
                a,
                ledger,
                _direction(work),
                "工具已经在手，保留独立工作行程并核对运动方向",
                work,
            )
        a["tool"] = name
        return
    if a["actionFamily"] != "Z" or a["object"] or _HEAD.search(q):
        return
    sid = a["segmentIds"][0]
    idx = order[sid]
    here = ledger.segments[sid]
    at = here["text"].find(a["fragments"][0][1]) if a["fragments"] else -1
    prefix = here["text"][:at].rstrip("，,；;。") if at > 0 else ""
    if not prefix and idx == 0:
        return
    ctx = here if prefix else ledger.segments[ids[idx - 1]]
    old = prefix or ctx["text"]
    if (
        ctx.get("parallelGroup")
        or ctx.get("boundary")
        or not all(ctx.get(k, "") == a.get(k, "") for k in ("station", "groupId"))
        or (a["hand"] and re.search("[左右]手", old) and a["hand"] not in old)
    ):
        return
    if held := _held_tool(old):
        a["tool"] = held[0]
        a["assumptions"].append("按紧邻的持有或就位状态关联工具，核实工具未更换")


def _completion_note(q, previous, segment):
    # A separate stroke may be real. Only absorb an explicit temporal
    # reference to the operation or a phrase closing an existing use.
    if re.fullmatch(
        r"(?:用|使用|操作|喷|吹|焊|刷|压|测|切|划|擦|写|敲|扫|锉|锯|印|磨|量|打|剪|扫码|读码|喷气|涂刷|划线)(?:完|完毕|好|完了|结束|完成)(?:后)?",
        q,
    ):
        return True
    return bool(
        re.fullmatch(
            r"打磨|锉削|擦拭|研磨|刷洗|抛光|切割|锯切|喷涂|打孔|冲孔|划线|盖章|敲击", q
        )
        and q in text(previous)
        and re.match(re.escape(q) + r"(?:完|后|结束|完成)", segment)
        and _BACK.search(segment)
    )


def link(actions, ledger, rules, order):
    """Close only evidenced cycles. Do not absorb changed goals or work strokes."""
    from .continuity import ordered

    out = []
    ids = tuple(ledger.segments)
    names = _lexicon(rules)[2]
    from .strokes import bind_cycles

    for back in bind_cycles(_recover_use(actions, ledger, names), ledger, order):
        _return_subject(out, back, order)
        q = text(back)
        if (
            out
            and back["actionFamily"] in ("", "P", "A")
            and _same(out[-1], back)
            and out[-1]["actionFamily"] in ("B", "Z")
            and _completion_note(
                q, out[-1], ledger.segments[back["segmentIds"][0]]["text"]
            )
            and any(
                x["actionFamily"] == "A" and instrument(x, names) for x in out[-5:-1]
            )
        ):
            _merge(out[-1], back, False)
            continue
        family = back["actionFamily"]
        # An earlier parser may already have linked a return to the pickup.
        if family == "H":
            if found := instrument(back, names):
                back["tool"] = found
        if (
            out
            and out[-1]["actionFamily"] == "H"
            and _same(out[-1], back)
            and family in ("", "P", "A")
            and not _TAKE.search(q)
            and _position(q)
        ):
            take = out[-1]
            begin, end = (order[take["segmentIds"][i]] for i in (0, -1))
            if begin <= order[back["segmentIds"][0]] < end and (
                not take["target"]
                or _POINT_ONLY.fullmatch(q)
                or re.search("瞄准|对着", q)
            ):
                _merge(take, back, False)
                take["target"] = back["target"] or take["target"]
                apply_facts(take, q)
                take["linkBasis"] = "归还前的首次工具定位沿用同一处理周期"
                continue
        ending = _BACK.search(q) or _STOW_TOOL.fullmatch(q)
        billable_work = family == "Z" and not (
            ending
            and not back["parameters"].get("类型")
            and not re.search(
                "摩擦|锉|切割|压紧|冲压|擦拭|松紧|旋紧|连续|往复|往返|再|转动|另一个|拧",
                q,
            )
        )
        if (
            not out
            or not ending
            or family not in ("", "P", "A", "Z")
            or billable_work
            or note(q)
        ):
            out.append(back)
            continue
        points = []
        ops = []
        closed = False
        for i in range(len(out) - 1, max(-1, len(out) - 13), -1):
            take = out[i]
            if not _same(take, back) or _NEW_TASK.search(text(take)):
                break
            typ = take["actionFamily"]
            value = text(take)
            if typ == "A" and _TAKE.search(value):
                name = instrument(take, names)
                if (
                    not name
                    or (
                        len(back["fragments"]) > 1
                        and _HEAD.fullmatch(back["fragments"][0][1])
                        and not same_tool(name, back["fragments"][0][1])
                    )
                    or not return_of(q, name)
                    or _RELEASE.search(value)
                    or not _feedback(ops)
                ):
                    break
                if _TAKE.search(q.split("，")[0]) and (
                    not re.match(r"(?:取出|取下|拿起|拔出|抽出)", q)
                    or not _AUTO.search(
                        "".join(
                            ledger.segments[s]["text"]
                            for s in ids[
                                order[take["segmentIds"][-1]] + 1 : order[
                                    back["segmentIds"][0]
                                ]
                            ]
                        )
                    )
                ):
                    break
                path = [take] + out[i + 1 :] + [back]
                if not all(
                    _safe_gap(a, b, ledger, order, ids) for a, b in zip(path, path[1:])
                ):
                    break
                gap = "".join(
                    ledger.segments[s]["text"]
                    for s in ids[
                        order[take["segmentIds"][-1]] + 1 : order[back["segmentIds"][0]]
                    ]
                )
                if not (
                    any(op["actionFamily"] in ("Z", "B", "VA") for op in ops)
                    or _use(q)
                    or take["method"] == "扫码"
                    or _AUTO.search(gap)
                    and (_USE_POINT.search(value) or points)
                ):
                    break
                if any(
                    x["tool"]
                    and x["tool"] != "工具"
                    and not same_tool(name, x["tool"])
                    and not same_tool(x["tool"], name)
                    for x in ops
                ):
                    break
                # An unrelated switch does not establish use of a carried tool.
                if ops and all(
                    x["actionFamily"] == "B"
                    and not re.search(
                        r"扳机|枪|电批|扫码|读码|工具|启动键|触发键|按钮", text(x)
                    )
                    for x in ops
                ):
                    break
                _complete(take, back, name, points[::-1], ops, ledger)
                closed = True
                out = [x for x in out if all(x is not point for point in points)]
                break
            if (
                typ in ("B", "Z")
                or typ == "VA"
                and re.search(
                    "读|示值|刻线|数值|刻度|数字|测量|灯|提示信号|显示结果", value
                )
            ):
                if _RELEASE.search(value):
                    break
                # Reverse walk. Every buffered position after this work
                # stroke is a move between use points and remains in output.
                ops.extend(points)
                points.clear()
                ops.append(take)
                continue
            if typ in ("P", "") and _position(value):
                # Only positioning before the first work operation is
                # part of H01. A later move is an independent use point.
                points.append(take)
                continue
            if typ == "P" and _NEW_SITE.search(value):
                ops.append(take)
                continue
            break
        if not closed:
            out.append(back)
    for action in out:
        _infer_tool(action, ledger, ids, order)
    return ordered(_paths(ordered(out, order), order), order)


_DISTANCE = re.compile(rf"({NUM}\s*(?:cm|mm|厘米|毫米))$", re.I)


def _paths(actions, order):
    # A closed cycle spans the work strokes in the output but is anchored at
    # its pickup. Resolve immediately following path notes by *source* order.
    result = []
    cycle = None
    strokes = []
    last = -1
    for a in actions:
        if a["actionFamily"] == "H":
            cycle = a
            strokes = []
            last = order[a["segmentIds"][-1]]
        elif cycle:
            start = order[a["segmentIds"][0]]
            if not _same(a, cycle) or start > last + 1:
                cycle = None
            elif start < last and a["actionFamily"] in ("B", "Z", "VA", "P"):
                strokes.append(a)
            else:
                q = text(a)
                matched = _DISTANCE.search(q)
                target = None
                if matched and len(q) < 40 and not _NEW_SITE.search(q):
                    stem = q[: matched.start()]
                    if (
                        re.fullmatch(
                            r"(?:手|手臂)?(?:去拿|去取|去够|到架|归架|送回去|挂回去|还回去|取用|送还)(?:走了?|行程|距离)?",
                            stem,
                        )
                        or note(q) == "tool"
                    ):
                        target = cycle
                    elif (
                        dest := re.fullmatch(
                            r"(?:到|至|送到|送去靠|手从起点到)(.{2,9})", stem
                        )
                    ) and dest[1] in text(cycle):
                        target = cycle
                    elif (
                        re.fullmatch(
                            r"(?:食指|手指|拇指|指尖)(?:伸|伸了|移动|走|走了|行程|移动了)",
                            stem,
                        )
                        or note(q) == "stroke"
                    ):
                        mode = "Z" if note(q) == "stroke" else "B"
                        available = [s for s in strokes if s["actionFamily"] == mode]
                        if len(available) == 1:
                            target = available[0]
                if (
                    target is not None
                    and target["parameters"].get("类型") != "固定或松开"
                ):
                    _merge(target, a, False)
                    apply_facts(target, matched[0])
                    last = order[a["segmentIds"][-1]]
                    continue
                cycle = None
        result.append(a)
    return result
