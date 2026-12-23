"""Resolve the patient of a second placement under sustained physical control.

Closed transfer and retained control are separate decisions. An intervening
inspection prevents fusion, but cannot by itself prove either release or grip.
Only explicit physical evidence can reclassify a fresh-looking withdrawal.
"""

from . import patterns as re
from .professional import evidence_text as text
from .continuity import compatible
from .roles import patient
from .sequence import refers, identity
from .carry_path import same_item
from .units import distinct_sites

_GRIP = (
    r"(?:保持|维持)(?:原来?的?|原先的?|同一|同样的)?(?:抓握|握持|抓持|控制|手指接触|接触|夹持|握紧|捏紧|抓紧)|"
    r"(?:手掌|手指|手)(?:一直|始终|仍然?|依然)?(?:不离开?|未离开|保持接触|没有离开)|"
    r"(?:没(?:有)?|未|不)(?:脱手|离手|松手|放手|松开|放开|释放)|"
    r"(?:仍然?|一直|始终|继续|还在?|依旧|全程)(?:[左右双]手|用[左右双]手|用手|用同一只手|牢牢|紧紧|仍然?){0,2}(?:握|捏|抓|提|托|夹|拎|拿|持|抱|攥)(?:持|有|住|紧|牢|着|好|稳)"
)
_RETAINED = re.compile(_GRIP)
_STOP = re.compile(
    r"交给|交到|递给|换手|重新(?:抓|握|拿|取|夹|捏)|松开|释放|松手|放手|放开|脱手|不再|未能|没有握|转交|撒手|取另一|另[取拿]|另一(?!端|面|侧|处|边|孔|位|站|个坐标|个位置|个目标|个工位|个孔)|(?:再|重新)从|中途放下|回去拿|重新接|已放下"
)
_MOVE = re.compile(
    r"(?:换到|换至|改放|改送|移至|推进|滑入|滑到|移回|放回|插回|送回|取回到|移到|平移到|安放在|放置在|送往|推到|移往|推进|退至|摆回|递回|放在|放到|放入|移入|送到|挪到|置于|挪至|摆到|插(?:到|入|进|至|上)|送入|装入|套入|贴到|挂回)"
)
_WITHDRAW = re.compile(r"(?:取出|抽出|抽回|取回|拔出|抽离|退出|拉出|取下)")
_HOLD_NAME = re.compile(
    r"^(?:手握|手里|手持|手上|手中|掌中|捏着|拿着|握着|在[左右双]?手[中里上]|把|将|仍然?|紧紧|的|夹着|夹持|握住|抓牢|一直|保持|全程)+"
)
_IN_PLACE = re.compile(
    r"(?:再|然后|进行|并|另行|独立|单独|重新|完成|一次|最后|精确|准确|松弛|紧密){0,4}(?:定位|摆正|就位|放稳|对位|对中|放好)(?:完成|完毕|后)?"
)
_SITE = re.compile(
    r"(?:先|再|先后|再将其|直接|随后|然后)?(?:在|于|到)([\w-]{1,12}?)(?:进行|完成|确定|准确|精确|独立|单独|一次){0,3}(?:摆好|摆正|定位|就位|放好)(?:完成后?|后)?"
)


# Position qualifiers are genuine targets when they describe the end
# of a pickup. Do not absorb a later independently indicated position.
_POSITIONED = re.compile(
    r"(?:(?:先|暂时|暂且|临时|随后|先后|先行)?(?:停在|停放在|停到|停靠在|暂放到|暂放在|暂搁在)(?P<end>[\w-]{1,16})|"
    r"(?:再|先|继续|暂时|随即)?(?:在|于)(?P<site>[\w-]{1,14}?)(?:上|处)?(?:准确|精确|独立|单独|先|进行|完成|初步){0,2}(?:定位|摆好|摆正|落稳|放稳|放好))$"
)
_RETAIN_END = re.compile(
    r"(?:后|仍然?|还|手|却|并|但|一直|仍旧|始终|全程|保持|也|尚){0,4}"
    r"(?:没|没有|不|未|未曾)(?:将其|把它|把手)?(?:松手|脱手|放手|放开手?|松开手?|撒手|释放|离手)$"
)


def positioned(text, pickup):
    """Normalize only the classification view. Keep original all the way to review."""
    clean = _RETAIN_END.sub("", text)
    m = _POSITIONED.search(clean)
    if not m or re.search(
        r"观察|检查|核对|确认|目视|等待|是否|仪器|机器|自动|机床|生产线|灯|行走|身体|贴靠|停在原地|抬头|脚步|车辆|脚尖|手指|手掌|走到|操作员|工人",
        clean,
    ):
        return text
    place = m["site"] or m["end"]
    if not place or re.search(r"是否|暂不|并未|无法|没有|继续|拿起|取下|状态", place):
        return text
    prefix = clean[: m.start()]
    if (
        m["site"]
        and re.fullmatch(
            r"(?:把|将)?(?:[左右双]手|手)(?:中|里|上)?(?:已经?|仍然?|原本|一直)?(?:抓住|拿住|拿着|捏住|捏着|持有|握住|握着|托着)的?[\w-]{1,12}",
            prefix,
        )
        and not _MOVE.search(prefix)
        and re.search("独立|单独|第一|初步|先|准确|定位", m[0])
    ):
        # Keep the first target explicit; a following measurement point
        # or distinct destination must still have its own move.
        return prefix + "放到" + place
    if (
        pickup
        and pickup.end() < m.start()
        and not re.search(
            r"放入|位于|拿在|已经|握在|放到|移到|放在|的$", prefix[pickup.end() :]
        )
    ) or (
        not pickup
        and re.fullmatch(
            r"(?:先|把它|将它|把其|将其|继续|又|将该件|再|然后|随后|接着){0,2}", prefix
        )
        and (
            m["site"]
            and re.search("先|准确|重新|独立|定位", m[0])
            or clean != text
            or clean.startswith(("先", "暂", "把它", "将它", "将其", "再"))
        )
    ):
        return prefix + "放到" + place
    return text


def _name(a):
    raw = _HOLD_NAME.sub("", a["object"]).strip(" 的")
    raw = re.sub(
        r"^(?:(?:已经?|经|仍然?)?(?:夹着|拿着|握着|捏住|抓牢|握持|持有))?(?:从上一步留下|上一步已取|原先取下|从前面拿来)?的?",
        "",
        raw,
    )
    return patient(raw) if raw and not refers(raw) else ""


def grip_only(q):
    """A context bridge must consist entirely of a held-state assertion."""
    return bool(
        re.fullmatch(
            r"(?:手|左手|右手|双手|手指|手掌|仍然?|原地|始终|全程|继续|中间|保持){0,3}(?:"
            + _GRIP
            + r")(?:不放|它|其|该件|它们|原物|不动)?",
            q,
        )
    )


def continued_route(prev, a, ledger, obj, source):
    """A named support can be the intermediate site of the same grip.

    Require the same patient, matching support and explicit uninterrupted
    control across the boundary. A pronoun alone is not evidence of grip.
    """
    if (
        prev is None
        or prev["actionFamily"] not in ("A", "P")
        or not prev["object"]
        or not prev["target"]
        or not compatible(prev, a)
        or (a.get("actor") and prev.get("actor") and a["actor"] != prev["actor"])
        or not (refers(obj) or same_item(prev["object"], obj))
        or _STOP.search(text(prev))
        or _WITHDRAW.search(text(a))
    ):
        return False

    def site(s):
        return re.sub(r"(?:上面|里面|顶端|边上|之中|上|中|处|里|内)$", "", s)

    if not site(source) or site(prev["target"]) != site(source):
        return False
    ids = list(ledger.segments)
    lo, hi = ids.index(prev["segmentIds"][-1]), ids.index(a["segmentIds"][0])
    if not 0 <= hi - lo <= 2:
        return False

    def same_step(key):
        seg = ledger.segments[key]
        root = ledger.segments[ids[hi]]
        return (
            key.split("~")[0] == ids[hi].split("~")[0]
            and all(root.get(k) == seg.get(k) for k in ("station", "groupId"))
            and not seg.get("boundary")
            and not seg.get("parallelGroup")
            and not (seg.get("hand") and a.get("hand") and seg["hand"] != a["hand"])
        )

    def retained(key):
        return same_step(key) and re.fullmatch(
            r"(?:全程|整个|期间|整个过程|中间|过程|这期间|移动中|一直|仍然?|都|也|始终|手|手指|左手|右手|双手){0,5}"
            r"(?:没(?:有)?|未(?:曾)?|不)(?:松手|松开手?|放开手?|脱手|放手|离手|释放)(?:过)?",
            ledger.segments[key]["text"],
        )

    if lo + 2 == hi:
        return bool(retained(ids[lo + 1]))
    if hi + 1 >= len(ids) or not retained(ids[hi + 1]):
        return False
    return not re.search("交给|换手|重新|再拿|再取|放开|松开|抓取", text(a))


def _frame(a, seg):
    """Recover the actual held noun before a positioning complement."""
    if a["actionFamily"] != "P":
        return
    q = text(a)
    if a["object"].startswith(("手持", "手握", "手里", "手中")):
        n = _name(a)
        if n and n in q and not re.search("手持式|手持机|手持端", q):
            a["object"] = n
    if a["target"] or not q.startswith(("对准", "对正", "对齐", "对到")):
        return
    lead, sep, _ = seg["text"].partition(q)
    m = re.fullmatch(
        r"(?:[左右双]?手|操作者)?(?:一直|始终|已经?|仍然?|全程)?(?:握|拿|抓|持|捏|捧|提|攥)(?:住|着|稳|紧|牢|好)?([\w-]{1,12})，(?:然后|再|先)?",
        lead,
    )
    if sep and m and a["object"] and not _STOP.search(lead):
        a.update(
            object=patient(m[1]),
            target=a["object"].removesuffix("定位"),
            heldConfirmed=True,
        )
        a["linkBasis"] = "保持动作说明被操作物，对准词后是目标位置"
        a["assumptions"].append("按原文持物对象与定位目标分别识别，请核实")


def _interim(actions, index, a):
    """Find a local physical anchor without crossing another physical task."""
    held = None
    for p in reversed(actions[max(0, index - 4) : index]):
        if not compatible(p, a) or (
            p.get("actor") and a.get("actor") and a["actor"] != p["actor"]
        ):
            return
        if p["actionFamily"] == "VA":
            continue
        if p["actionFamily"] == "" and p.get("heldConfirmed"):
            held = p
            continue
        if p["actionFamily"] in ("A", "P"):
            return p, held
        break
    if held:
        return held, held


def _clean_patient(phrase):
    phrase = _RETAINED.sub("", phrase)
    phrase = _WITHDRAW.sub("", phrase)
    return re.sub(
        r"^(?:再|又|接着|然后|最后|之后|后|继续|依然|直接|仍然?|用|同一只手|[左右双]?手|并|全程|将|把|其|它|保持|着|仍|从中|，)+",
        "",
        phrase,
    ).strip("， ")


# A receipt can describe the far side of an explicitly stated handoff.
# It must not become a second pickup from a fictitious material source.
_TO_HAND = re.compile(
    r"(?:交给|交到|递给|递到|传给|送到|传到|移交给)(?P<receiver>[左右]手|另一只?手)(?:手[中里上]|[中里上])?$"
)
_RECEIVED = re.compile(
    r"(?:再由|由|随后|接着|随后由|再)?(?P<receiver>[左右]手|另一只?手|第二只手)(?:立即|随即|马上|顺势)?(?:接住|接过|接下|接到)"
    r"(?P<item>[\w-]{0,15}?)(?:(?:并|后|随即|接着|然后|再|立即|顺势|，|直接){0,3}"
    r"(?P<move>插入|插到|插进|套到|套在|套上|放入|放到|摆到|放在|移至|搁在|贴到|装入|装到|放上|放进|挂在|摆放到|移到)(?P<site>[\w-]{1,18}))?"
)
_IN_HAND = re.compile(
    r"(?:在|本次|操作前|操作开始前|开始时|起始时|此时|原来|原本|先前|作业前|当时){0,2}(?:工人|工作人员|装配工|操作者|操作员|作业员|搬运员|检验员)?(?:的)?"
    r"(?:[左右双两]手|手|[左右]?掌)(?:中|里|上)?(?:本来|一直|已经|原先|原来|早已|始终|仍然|事先|正|尚|还|已|原){0,3}"
    r"(?:握着|握有|(?<=已)握住|(?<=已经)握住|拿着|端着|夹着|捏着|持有|抱着|托着|有)(?P<item>[\w-]{1,14})"
)
_INTERACTION = re.compile(
    r"拿起|松开|转交|放下|另外|另一个|同事|对方|交接员|操作[工员者]|下一步|别人|伙伴|换手|重新|更换|未|没有|再次|同时|另一人|他人|检验|按下|检查|独立"
)
_HELD_ORIENT = re.compile(
    r"(?:[左右双]手)?(?:把|将)?(?:原先|已经?|原来|一直|始终|本来)?"
    r"(?:拿在|握在|抓在|捏在|提在|夹在|托在|端在)(?:[左右双]手|手)(?:中|里|上)的"
    r"(?P<item>[\w-]{1,14}?)(?P<mode>转动|旋转|翻转|转|调整|翻)(?:为|到|成|至)"
    r"(?P<direction>竖直|垂直|斜向|水平|横向|纵向|竖向|横放|竖放|直立|朝上|朝下)(?:位置|方向|状态|姿态)?"
)
_HELD_CARRY = re.compile(
    r"(?:把|将)?(?:[左右双]手)?(?:原来|原先|本来|已经?|一直|仍然?)?(?:手持|手握|拿着|持有|握着|托着|端着|抱着)的?"
    r"(?P<item>[\w-]{1,14}?)(?P<move>带到|拿到|移送到|端到|拎到|送至|送到|递到|搬到)(?P<site>[\w-]{1,15}(?:身边|跟前|面前|旁边))"
)


def _adjacent_control(actions, ledger, order):
    from .handling import _assign, _ACTIVE, _LIFT, _acquire
    from .scope import state
    from .semantic import _merge
    from .sequence import identity

    result = []
    for a in actions:
        q = text(a)
        if (
            a["actionFamily"] not in ("", "A", "P", "Z")
            or a.get("manualFields")
            or a.get("parallelGroup")
            or a.get("boundary")
            or a.get("evidence") == "negated"
            or not q
            or len(q) > 66
        ):
            result.append(a)
            continue
        motion = _HELD_CARRY.fullmatch(q)
        orient = _HELD_ORIENT.fullmatch(q)
        if (motion or orient) and not _INTERACTION.search(q) and state(q) == "完成":
            m = motion or orient
            a.update(
                object=patient(m["item"]),
                target=motion["site"] if motion else "",
                heldConfirmed=True,
            )
            _assign(
                a,
                "P",
                motion["move"] if motion else "调整方向",
                "操作前已持有，按移送或调姿处理，核实是否有独立加工",
            )
            if orient:
                a.update(method=orient["direction"], tool="")
            if a["issue"] in (
                "请确认动作类别与独立操作目的",
                "未能核实独立操作目的，请对照片段",
            ):
                a["issue"] = ""
        p = result[-1] if result else None
        if (
            not p
            or identity(p) != identity(a)
            or p.get("manualFields")
            or p.get("parallelGroup")
            or p.get("boundary")
            or (p.get("actor") and a.get("actor") and p["actor"] != a["actor"])
            or not 0 <= order[a["segmentIds"][0]] - order[p["segmentIds"][-1]] <= 1
            or p.get("evidence") == "negated"
        ):
            result.append(a)
            continue
        x = text(p)
        if (
            p["actionFamily"] in ("A", "P")
            and p["object"]
            and (dest := _TO_HAND.search(x))
            and (arrival := _RECEIVED.fullmatch(q))
            and not _INTERACTION.search(q)
            and (
                dest["receiver"] == arrival["receiver"]
                or "另一" in (dest["receiver"] + arrival["receiver"])
            )
            and not (
                p.get("hand")
                and p["hand"] == arrival["receiver"]
                and p["hand"] in ("左手", "右手")
            )
            and state(q) == "完成"
        ):
            if not same_item(p["object"], arrival["item"]):
                # A fresh counted noun is positive evidence for a different
                # patient. Do not carry a previous recipient into this move.
                if re.fullmatch(
                    r"(?:一|两|另一个|另外一)[颗枚片块支根条只张个件瓶套包盒]?[\w-]{1,10}",
                    arrival["item"],
                ) and not re.search(
                    "移|放|拿|送|交|带到|从|调整|另拿|将|把|回|松|接着|抓|取|插入|然后|并|之前",
                    arrival["item"],
                ):
                    a.update(
                        object=patient(arrival["item"]), target=arrival["site"] or ""
                    )
                    _acquire(
                        a, ledger, "交接后接取的物件名称不同，按新对象处理，核实来源"
                    )
                    a["verb"] = arrival["move"] or "接住"
                    if a["issue"] == "请确认动作类别与独立操作目的":
                        a["issue"] = ""
                result.append(a)
                continue
            if not arrival["site"]:
                _merge(p, a, False)
                p["linkBasis"] = "前一移送已指明接物手，接住是该交接的结果"
                continue
            a.update(
                object=p["object"],
                target=arrival["site"],
                heldConfirmed=True,
                origin="",
            )
            a["assumptions"] = [
                v for v in a["assumptions"] if not v.startswith("从他人处接收")
            ]
            _assign(
                a,
                "P",
                arrival["move"],
                "同一物件交接给指定手后另有目标，复核能否合为一次连续取放",
            )
            if a["issue"] == "请确认动作类别与独立操作目的":
                a["issue"] = ""
        elif (
            p["actionFamily"] == "A"
            and p["verb"] == "接住"
            and p["object"]
            and not p["target"]
            and a["actionFamily"] == "P"
            and a["target"]
            and compatible(p, a)
            and state(q) == "完成"
            and _RECEIVED.fullmatch(x)
            and re.fullmatch(
                r"(?:再|随即|直接)?(?:插入|套在|放入|放在|放到|移到|放进|搁在|挂到|摆在|放上)[\w-]{1,16}",
                q,
            )
            and not _INTERACTION.search(q)
        ):
            from .units import combine

            combine(p, a)
            continue
        elif (
            not p["actionFamily"]
            and (grip := _IN_HAND.fullmatch(x))
            and not _INTERACTION.search(x)
            and not _MOVE.search(x)
            and not _LIFT.search(x)
            and not _ACTIVE.search(grip["item"])
            and compatible(p, a)
            and state(x) == "完成"
        ):
            item = patient(grip["item"])
            if (
                item
                and a["target"]
                and a["actionFamily"] in ("A", "P")
                and not _LIFT.search(q)
                and not _INTERACTION.search(q)
                and (
                    not a["object"]
                    or refers(a["object"])
                    or same_item(item, a["object"])
                    or re.match("调整|摆正|转正", q)
                    and re.search("把它|将其|将它", q)
                )
            ):
                a.update(object=item, heldConfirmed=True)
                _assign(
                    a, "P", a["verb"] or "移放", "前句已有明确持物状态，按同物移放处理"
                )
                _merge(a, p, False)
                result.pop()
            elif item and a["actionFamily"] == "Z" and not _LIFT.search(q):
                from .instruments import _HEAD, same_tool

                if (tool := _HEAD.search(item)) and (
                    not a["tool"] or same_tool(a["tool"], tool[0])
                ):
                    a["tool"] = tool[0]
                    _merge(a, p, False)
                    result.pop()
        result.append(a)
    actions[:] = result


def resolve(actions, ledger):
    from .handling import _assign, _ACTIVE

    ids = list(ledger.segments)
    order = {v: i for i, v in enumerate(ids)}
    _adjacent_control(actions, ledger, order)
    for idx, a in enumerate(actions):
        if (
            a["actionFamily"] not in ("", "A", "P")
            or a.get("manualFields")
            or a.get("parallelGroup")
        ):
            continue
        q = text(a)
        if not q or len(q) > 75:
            continue
        _frame(a, ledger.segments[a["segmentIds"][0]])
        if (
            (pre := _IN_HAND.fullmatch(q))
            and not a["actionFamily"]
            and not _ACTIVE.search(pre["item"])
            and not _MOVE.search(pre["item"])
            and not re.search(
                "再|随后|然后|先|并|拿|取|放|按|拧|抬|捏起|检查|查看|另|拔|拉|举|擦|转|握紧",
                pre["item"],
            )
        ):
            for e in ledger.linked(a):
                if e["actionConcept"] == "unknown" and e["executionStatus"] == "完成":
                    e.update(
                        standalone=False, relation="持续保持", actionConcept="hold"
                    )
            a["object"] = a["object"] or pre["item"]
            a["linkBasis"] = "现有持物状态，未见独立拿取"
        # A bare site or a placement result is not an independent lift.
        site = _SITE.fullmatch(q)
        movement = _MOVE.search(q)
        # The held state may already have been marked ancillary in the
        # ledger. Only use the immediately preceding explicit hand and noun.
        if site and not a["actionFamily"] and (pos := order[a["segmentIds"][0]]) > 0:
            prev, current = ledger.segments[ids[pos - 1]], ledger.segments[ids[pos]]
            if (
                not current.get("boundary")
                and not prev.get("boundary")
                and (prev.get("groupId"), prev.get("station"))
                == (current.get("groupId"), current.get("station"))
                and (
                    grip := re.fullmatch(
                        r"(?P<hand>[左右双]手)?(?:一直|仍然?|已经?|始终)?(?:手持|手握|持有|握着|拿着|捏着|夹着)([\w-]{1,12})",
                        prev["text"],
                    )
                )
                and not _STOP.search(prev["text"])
                and not _ACTIVE.search(prev["text"])
                and not _MOVE.search(prev["text"])
                and not (grip[1] and a["hand"] and grip[1] != a["hand"])
            ):
                a.update(object=patient(grip[2]), target=site[1], heldConfirmed=True)
                _assign(a, "P", "定位", "前句已手持，继续定位至原文明确位置")
                continue
        # A withdrawal without a named new object can precede its new
        # placement in a second fragment of the same source segment.
        if (
            not movement
            and a["actionFamily"] == "A"
            and _WITHDRAW.search(q)
            and _RETAINED.search(q)
            and idx + 1 < len(actions)
        ):
            follow = actions[idx + 1]
            if (
                follow["actionFamily"] == "P"
                and follow["segmentIds"][0] == a["segmentIds"][-1]
                and compatible(a, follow)
            ):
                q = q + "，" + text(follow)
                movement = _MOVE.search(q)
        if not (site or movement):
            continue
        context = _interim(actions, idx, a)
        if not context:
            continue
        p, h = context
        start, end = order[p["segmentIds"][-1]], order[a["segmentIds"][0]]
        if not 0 <= end - start <= 5:
            continue
        between = [ledger.segments[v] for v in ids[start + 1 : end]]
        if any(t.get("boundary") for t in between):
            continue
        raw = "，".join(t["text"] for t in between)
        if _STOP.search(_RETAINED.sub("", text(p) + "，" + raw + "，" + q)):
            continue
        if site and h and not _ACTIVE.search(q) and _name(h):
            a.update(object=_name(h), target=site[1], heldConfirmed=True)
            _assign(a, "P", "定位", "前序已持物，目标位置与独立定位明确")
            continue
        if (
            not movement
            or a["actionFamily"] == "P"
            or not (
                p["target"]
                or p.get("heldConfirmed")
                or h
                or re.search("定位|对准|对齐", text(p))
            )
        ):
            continue
        before = q[: movement.start()]
        after = q[movement.end() :]
        if (
            not after
            or _ACTIVE.search(q)
            or re.search(
                r"换手|工序|另取|取下后放下|交接|拿起|取走|从.{1,7}取出|之后取", before
            )
        ):
            continue
        tail = ledger.segments[ids[end + 1]] if end + 1 < len(ids) else None
        persists = (
            tail
            and not tail.get("boundary")
            and tail.get("groupId") == ledger.segments[ids[end]].get("groupId")
            and re.fullmatch(
                r"(?:中途|期间|从头到尾|全程|一直|始终)(?:" + _GRIP + r")", tail["text"]
            )
        )
        withdrawn = _WITHDRAW.search(q)
        retain = _RETAINED.search(raw + "，" + before)
        if not (
            retain
            or persists
            or (
                withdrawn
                and re.search(r"(?:仍|继续)用同一只手", before)
                and p.get("heldConfirmed")
                and p["target"]
            )
        ):
            continue
        if not withdrawn and not _RETAINED.search(before):
            continue
        name = _name(h or p)
        if not name and persists:
            for prior in reversed(actions[max(0, idx - 4) : idx]):
                if not compatible(prior, a) or prior["actionFamily"] not in (
                    "P",
                    "VA",
                    "",
                ):
                    break
                if (
                    prior["actionFamily"] == "P"
                    and _name(prior)
                    and not prior.get("heldConfirmed")
                ):
                    break
                if prior.get("heldConfirmed") and _name(prior):
                    name = _name(prior)
                    break
        other = _clean_patient(before)
        if other and not refers(other) and (not name or not same_item(name, other)):
            continue
        if not name and not p.get("heldConfirmed") and not _RETAINED.search(before):
            continue
        if h and h is not p and _name(p) and name and not same_item(_name(p), name):
            continue
        if q != text(a):
            from .units import combine

            combine(a, follow)
            del actions[idx + 1]
        a.update(
            object=name or a["object"],
            target=a["target"] or after.removesuffix("定位") or after,
            heldConfirmed=True,
        )
        _assign(
            a, "P", "移放", "前一目标已结束，仍控制同一物件，按新落点移放，核实有无松手"
        )
        a["issue"] = "；".join(
            t
            for t in a["issue"].split("；")
            if t not in ("取物对象不明确", "请确认动作类别与独立操作目的") or not name
        )


def completed_site(a, b, x, y):
    """A restatement of present positioning needs a preceding named goal."""
    if (
        a["actionFamily"] not in ("P", "A")
        or b["actionFamily"] not in ("P", "", "A")
        or _STOP.search(_RETAINED.sub("", x))
    ):
        return False
    if (
        _IN_PLACE.fullmatch(y)
        and a["target"]
        and not re.search("已经定位|定位完成|摆正|到位|对好|已对准", x)
    ):
        return True
    s = _SITE.fullmatch(y)
    return bool(
        s
        and a["target"]
        and not distinct_sites(s[1], a["target"])
        and (
            s[1] in ("这里", "原处", "原位", "此处", "该处")
            or s[1] == a["target"].rstrip("上内处")
        )
    )


# An adverb, a pronoun or a sustained grip is not a new material name.
# Resolve after deciding motion boundaries, without transferring dimensions,
# quantities, conclusions or time from the previous row.
_CONNECTIVE = re.compile(
    r"(?:又|再|继续|随后|接着|然后|仍然?|直接|接下来|一直|依然|随即|就|顺势|同时|后|最后|来)"
)
_CHANGE = re.compile(
    r"另|不同|更换|换[手成]|另外|其他|交接|同事|同时|并行|再换|交给|别人|对方|他人|接手"
)
_REGRASP = re.compile(r"(?:重新|再次|再|又)(?:抓|拿|捏|取|握|拾)")
_ELLIPSIS = re.compile(
    r"(?:将[其它]|把[它其]|(?:把|将)(?:该|上述|这个|同一)(?:件|工件|零件)|^(?:再|又|仍|继续|随即))"
)


def _empty_label(name):
    return not name or refers(name) or _CONNECTIVE.fullmatch(name) or grip_only(name)


def _ground(actions, i, ledger, first, prior):
    if first <= 0:
        return
    a = actions[i]
    here = ledger.events[first]
    p = ledger.events[first - 1]
    if p["parallelGroup"] or p["executionStatus"] not in ("完成", "伴随"):
        return
    segment = ledger.segments[p["sourceSegmentId"]]
    if identity(segment) != identity(a) or (
        a["stepId"] and segment.get("stepId") != a["stepId"]
    ):
        return
    if a["hand"] and p["hand"] and a["hand"] != p["hand"]:
        return
    q = p["quote"]
    if a["actionFamily"] == "P" and (m := _IN_HAND.fullmatch(q)):
        item = patient(m["item"])
        if (
            not _empty_label(item)
            and not _CHANGE.search(item)
            and not _MOVE.search(item)
        ):
            return item, q
    if i == 0:
        return
    prev = actions[i - 1]
    name = prev["object"]
    if (
        prev["actionFamily"] not in ("A", "P")
        or prev.get("noCount")
        or _empty_label(name)
        or _CHANGE.search(here["quote"])
        or not compatible(prev, a)
        or prev["stepId"] != a["stepId"]
    ):
        return
    supporting = ledger.linked(prev)
    if not supporting:
        return
    end = max(e["order"] for e in supporting)
    if not 1 <= first - end <= 3:
        return
    gap = ledger.events[end + 1 : first]
    reacquire = a["actionFamily"] == "A" and _REGRASP.search(here["quote"])
    if a["actionFamily"] == "A" and not reacquire:
        return
    if any(
        not grip_only(e["quote"])
        and not (reacquire and e["actionConcept"] == "release")
        for e in gap
    ):
        return
    if not reacquire and any(e["actionConcept"] == "release" for e in supporting):
        return
    proof = next(
        (
            e["quote"]
            for e in supporting
            if name in e["quote"] and e["executionStatus"] == "完成"
        ),
        "",
    )
    if not proof and prior and i - 1 in prior and re.search(_GRIP, here["quote"]):
        proof = prior[i - 1]
    if proof and not _CHANGE.search(proof):
        return name, proof


def bind_references(actions, ledger):
    prior = {}
    for i, a in enumerate(actions):
        if (
            a["actionFamily"] not in ("A", "P")
            or a.get("manualFields")
            or a["parallelGroup"]
            or a.get("noCount")
            or not _empty_label(a["object"])
        ):
            continue
        events = ledger.linked(a)
        if not events or any(
            e["executionStatus"] != "完成" or e["parallelGroup"] for e in events
        ):
            continue
        first = min(e["order"] for e in events)
        q = ledger.events[first]["quote"]
        if not a["object"] and not _ELLIPSIS.search(q):
            continue
        if origin := _ground(actions, i, ledger, first, prior):
            name, basis = origin
            if i - 1 not in prior:
                prior[i] = basis
            a["object"] = name
            a["assumptions"].append(f"依据「{basis}」推定同一物件为{name}，请核实指代")
