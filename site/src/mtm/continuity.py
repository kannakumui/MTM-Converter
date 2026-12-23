"""Resolve supporting phrases and shared destinations before UAS card matching."""

from . import patterns as re

from .ledger import alias
from .professional import evidence_text as quote
from .semantic import _NEW_GOAL, PICK, _compatible, _merge, _set
from .semantic_facts import NUM, apply_facts, number, put, review
from .sequence import identity
from .units import combine, distinct_sites

# An arm path is distinct from walking, a part dimension and a tolerance.
_LENGTH = rf"{NUM}\s*(?:厘米|毫米|cm|mm)"
_MASS = rf"(?:总|单件|物料)?(?:重[量为]?|净重)\s*约?{NUM}\s*(?:公斤|千克|克|kg|g)"
_TRAVEL = re.compile(
    r"(?:(?:手[部臂指腕]?|伸手|指尖|[食拇]指|指头)?(?:取时|放时|每转)?"
    r"(?:手[部臂]?)?(?:实际)?(?:伸|伸出|伸过去|走|走过|够过去|够取|移动|移送|搬过来|送过去|前伸|回移|挪|移|送|经过)?"
    r"|(?:每[趟次圈遍]|单程|去程|回程|往程|返程|单向|每个?字符)(?:手部|手指|只)?(?:按下去|按下|拉|推|移|走)?"
    r"|(?:取|拿|放|送|还|移|回|归|挂|瞄|、){2,10}(?:各|均|分别|三段|两段)?(?:走|最长|最远|行程)?"
    r"|(?:取|送|回|还|放)(?:物|件|工具|料)?(?:行程|距离|时伸手)"
    r"|(?:每次|两次|各次|每个?字符)?(?:操作|执行|工作|手部|运动|移送|手臂)?(?:行程|路程|距离|路径))"
    rf"(?:为|了|均为|约|共|约为)?\s*{_LENGTH}",
    re.IGNORECASE,
)
_EXPLANATION = re.compile(
    r"(?:每(?:个)?(?:往返|循环|趟|遍|次)(?:为|算|指)?一(?:去一回|趟|遍|次|个循环)|"
    r"(?:全程|中间|过程)(?:都)?(?:不|没有|没)(?:停|停顿|中断)|"
    r"(?:位置|落点|摆放位置)(?:不限|随意|任意|无要求)|允许有?松动|落在(?:哪儿|哪里)都(?:行|可以))"
)
_HELD = re.compile(
    r"(?:(?:手[里中上]|已(?:经)?|仍然?|原先|一直)(?:正|已)?"
    r"(?:拿[着住]|握[住着有]|捏[着住]|抓[着住]|夹[住着]|持有|持着|托着|在手[中里上])|手[中里上](?:的|那|这))"
)
_MOTION = re.compile(
    r"(?:向|往|朝)[前后上下左右](?:侧|方)?(?:移|送|推|挪)|"
    r"(?:移|送|挪|搬|放|靠|套|装|塞|推|搁|贴|插)(?:动|到|至|进|入|在|上)|对[准齐正]"
)
_PICKUP = re.compile(rf"{PICK}|[捻抠拎抽拔掏夹捞]出|[端捧抬拎托]起")
_FINISH = re.compile(
    r"(?:对齐|对正|对准|就位|瞄准?|定位|[套塞插装贴靠](?:入|在|进|到|上|紧|好))"
)
_DROP = re.compile(
    r"(?:移|挪|搬|放|送|搁|贴|丢|撒|扔|投|置|倒|套|塞|插|装|靠)(?:至|入|在|进|到|上|下|于|好)"
)
_BREAK = re.compile(
    r"松手|放开手|中断|放下|搁下|停住|转交|交给|脱手|另一个|另外|重新|(?<!单)独立"
)
_RETURN = re.compile(r"(?:放|挂|插|摆|收|移|送)回|归还|归位|归架")
_CYCLE = re.compile(r"往复|来回|往返|一去一回|双向|逐字")
_WORK = re.compile(
    r"刷(?!子|头)|擦|刮(?!板|刀)|磨(?!具)|扳动|扭动|拧|摇动?|写[上下入]?|推|拉"
)


def compatible(a, b):
    return (
        identity(a) == identity(b)
        and _compatible(a, b)
        and not a.get("manualFields")
        and not b.get("manualFields")
        and not (
            a["parallelGroup"]
            or b["parallelGroup"]
            or a.get("boundary")
            or b.get("boundary")
        )
    )


def bind(a, b, reason):
    # Copy the evidence, never an accidental quantity from the lexical parse
    # (e.g. metres inferred for a fingertip path).
    _merge(a, b, False)
    a["linkBasis"] = reason
    a["ruleHints"].append("N02")


def classify(a):
    t = quote(a)
    family = a["actionFamily"]
    if (
        family in ("H", "B", "VA", "PROC")
        or a["parallelGroup"]
        or a.get("manualFields")
        or a.get("actor") == "机器人"
    ):
        return
    from .handling import receipt

    if (
        _HELD.search(t)
        and _MOTION.search(t)
        and family in ("A", "P", "")
        and not receipt(t)
    ):
        a.update(heldConfirmed=True)
        if grabbed := _HELD.search(t):
            obj = re.split(_MOTION, t[grabbed.end() :], 1)[0].strip("的， ")
            if obj and len(obj) <= 20:
                a["object"] = obj
        if family != "P":
            a["parameters"] = {}
            _set(a, "P", "移放", "P01")
            apply_facts(a, t)
            a["linkBasis"] = "原文已持有，按后续移动或定位判定"
    elif (
        family in ("", "P")
        and _PICKUP.search(t)
        and not _HELD.search(t)
        and not re.search("取样|提取|选取|领取|读取|手中|手里|握着|已持|握住", t)
        and (
            not family
            or re.search(r"从|[抬端拎捧]起.*(?:克|公斤|kg)", t, re.IGNORECASE)
        )
    ):
        _set(a, "A", "拿取", "A01")
        apply_facts(a, t)
    elif family in ("", "P") and _DROP.search(t) and not _RETURN.search(t):
        if not family:
            _set(a, "P", "移放", "P01")
            apply_facts(a, t)
    elif family in ("", "K", "Z") and (match := _WORK.search(t)):
        cycle = _CYCLE.search(t)
        if not cycle and not (
            re.search(r"单向|单转|单次", t) and re.search("手|行程", t)
        ):
            return
        if family == "Z" and a["parameters"].get("类型") in (
            "固定或松开",
            "移回和一个动作",
        ):
            return
        if family == "K" and re.search("行走|步行|走向|走到|走了", t):
            return
        if family == "K":
            a["parameters"], a["quantity"] = {}, None
        _set(a, "Z", match[0], "Z01", "动作次序" if cycle else "一个动作")
        apply_facts(a, t)
        if n := re.search(rf"({NUM})(?:个?循环|趟|整圈)", t):
            put(a, "quantity", number(n[1]))
        if (
            not a["object"]
            and (obj := re.split(r"单向|往复|行程|走完", t[match.end() :], 1)[0])
            and len(obj) <= 12
            and not re.search(NUM, obj)
        ):
            a["object"] = obj
        if written := re.search(r"逐字写[上下入]?([a-zA-Z0-9]+)$", t):
            put(a, "quantity", len(written[1]))
            a["object"] = written[1]


def path_note(a, t):
    if re.fullmatch(_MASS, t, re.IGNORECASE):
        return a["actionFamily"] == "A"
    if _EXPLANATION.fullmatch(t):
        return True
    if a["actionFamily"] == "Z" and re.fullmatch(
        rf"单向(?:拉|推|移)了?{_LENGTH}", t, re.IGNORECASE
    ):
        return True
    if re.fullmatch(_LENGTH, t, re.IGNORECASE):
        return False
    if a["actionFamily"] in ("B", "Z") and re.match("取|送|还|放|够取", t):
        return False
    if re.match(r"^每[趟圈遍次]|^单程|^每个?字符", t) and a["actionFamily"] != "Z":
        return False
    return bool(
        _TRAVEL.fullmatch(t) or all(_TRAVEL.fullmatch(p) for p in t.split("、"))
    )


def joinable(a, b):
    """Join a dependent goal only when a take/move is still open."""
    x, y = quote(a), quote(b)
    if distinct_sites(a["target"], b["target"]):
        return False
    if _BREAK.search(x) or _NEW_GOAL.search(y) or _RETURN.search(y):
        return False
    if b["actionFamily"] not in ("P", "") or not (_DROP.search(y) or _FINISH.search(y)):
        return False
    if re.search(r"^(?:再|又|另|接着|随后)?(?:将|把)", y):
        if not a["object"] or not b["object"]:
            return False
        name = re.sub(
            r"(?:大致|大约|随意|轻轻|小心|准确|精确|直接|随手)$", "", b["object"]
        )
        if alias(a["object"], name):
            name = a["object"]
        if (
            not re.fullmatch(
                r"(?:它|该件|其|该零件|这个|此件|上述零件)(?:向[左右上下前后])?", name
            )
            and name != a["object"]
        ):
            return False
    if not re.search(
        r"(?:放|移|贴|送|搬|靠|搁|套|塞|装|插|对|瞄|向|挪|使|让|用|随|就|精|大|仔|紧|松|准|丢|投|倒|撒|扔|自由|推|将|把|往|再|然后|接着|随后|平放|轻|慢|并)",
        y[:3],
    ):
        return False
    if re.search("取出|拿起|拿取|抓取|提起|拿出|分开|单独|分别|逐个|另外|重新", y):
        return False
    if a["actionFamily"] == "A" and not a["target"] and not _DROP.search(x):
        return bool(_PICKUP.search(x))
    if a["actionFamily"] == "P" and not a["target"] and _HELD.search(x):
        return True
    return bool(
        _FINISH.search(y)
        and (
            re.search(
                r"(?:对[准齐正]|定位|[到至向].{0,20}(?:旁|前|外|附近|上方|表面)|[到至]$)",
                x,
            )
            or (a["actionFamily"] == "H" and a["segmentIds"][0] == b["segmentIds"][0])
        )
    )


def consolidate(facts, ledger, rules):
    planned = []
    order = {sid: i for i, sid in enumerate(ledger.segments)}
    for a in facts:
        t = quote(a)
        # An enumerated tool-handling path can be stated after the working
        # stroke. Assign it only to that cycle, not to the intervening stroke.
        if (
            planned
            and re.match(r"(?:取|拿).{1,9}(?:还|回)", t)
            and _TRAVEL.fullmatch(t)
            and not a["parallelGroup"]
        ):
            start = len(planned) - 1
            while (
                start >= 0
                and planned[start]["actionFamily"] in ("B", "Z")
                and identity(planned[start]) == identity(a)
            ):
                start -= 1
            if (
                start >= 0
                and planned[start]["actionFamily"] in ("H", "P")
                and compatible(planned[start], a)
            ):
                dest = planned[start]
                if dest["actionFamily"] == "H" or _RETURN.search(quote(dest)):
                    bind(dest, a, "分段标注的工具取送还行程")
                    apply_facts(dest, t)
                    continue
        # An intervening inspection, different hand, operation or workgroup
        # closes the previous action. K can coexist with a continuous A.
        prev = planned[-1] if planned else None
        boundary = prev["segmentIds"][-1] if prev else None
        if (
            prev
            and prev["actionFamily"] == "K"
            and len(planned) > 1
            and compatible(prev, a)
            and planned[-2]["actionFamily"] == "A"
            and order[prev["segmentIds"][0]] <= order[planned[-2]["segmentIds"][-1]] + 1
        ):
            prev = planned[-2]
        if prev and (
            not compatible(prev, a)
            or prev["actionFamily"] not in ("A", "P", "H", "Z", "B")
        ):
            prev = None
        if prev and order[a["segmentIds"][0]] > order[boundary] + 1:
            # Do not bridge gaps left by a suppressed or interrupted activity.
            prev = None
        from .qualifiers import classify as note

        if (
            prev
            and not note(prev)
            and path_note(prev, t)
            and not (
                re.match("手指|指尖|食指|拇指", t)
                and (_RETURN.search(quote(prev)) or prev["actionFamily"] == "H")
            )
        ):
            bind(prev, a, "补充参数描述，沿用同一动作")
            if not _EXPLANATION.fullmatch(t):
                if re.search("单程|每趟", t) and _CYCLE.search(quote(prev)):
                    review(prev, "单程长度已知，请核对完整往返的执行距离")
                if prev["parameters"].get("类型") != "固定或松开":
                    # Strip count qualifiers (per stroke) before reading path.
                    for m in re.finditer(_LENGTH, t, re.IGNORECASE):
                        apply_facts(prev, m[0])
                    if re.fullmatch(_MASS, t, re.IGNORECASE):
                        apply_facts(prev, t)
            continue
        classify(a)
        if (
            a["actionFamily"] == "P" and a.get("heldConfirmed") and _MOTION.search(t)
        ) or (
            a["actionFamily"] == "Z"
            and re.search("握住|按住|抓住", t)
            and _WORK.search(t)
        ):
            # A continuing grip can have a distinct movement or work stroke.
            for event in ledger.linked(a):
                if (
                    event["actionConcept"] == "hold"
                    and event["executionStatus"] == "完成"
                    and (_MOTION.search(event["quote"]) or _WORK.search(event["quote"]))
                ):
                    event.update(
                        standalone=True,
                        relation="独立动作",
                        actionConcept="move" if a["actionFamily"] == "P" else "control",
                    )
        if (
            prev
            and a["actionFamily"] == "Z"
            and prev["actionFamily"] == "P"
            and re.fullmatch(
                r"(?:单向|用力|向内)?(?:合拢|闭合|压合).{0,6}(?:柄|刃|口)", quote(prev)
            )
            and re.match(r"剪|切|压|夹|铆|冲", t)
        ):
            # The tool closure and its immediate workpiece result are one stroke.
            bind(prev, a, "工具闭合与直接加工结果为一次执行")
            a["segmentIds"], a["fragments"] = prev["segmentIds"], prev["fragments"]
            a["linkBasis"] = prev["linkBasis"]
            planned[-1] = a
            continue
        if (
            prev
            and prev["actionFamily"] in ("A", "P", "H")
            and not note(prev)
            and not note(a)
            and not (
                (a.get("heldConfirmed") or prev.get("heldConfirmed"))
                and prev["actionFamily"] == "A"
                and all(not e["standalone"] for e in ledger.linked(prev))
            )
            and joinable(prev, a)
        ):
            combine(prev, a)
            if not prev["object"] and not re.fullmatch(
                "随手|随意|直接|移|送|轻轻", a["object"]
            ):
                prev["object"] = a["object"]
            if prev["target"] in ("外", "处", "附近") and _FINISH.search(t):
                prev["target"] = ""
                prev["evidence"] = "uncertain"
                review(prev, "请确认同一定位目标及配合条件")
            if (
                prev["actionFamily"] in ("A", "P")
                and not prev["target"]
                and _DROP.search(t)
            ):
                # A newly merged destination may not have a parsed object slot.
                # Render the literal evidence instead of erasing the destination.
                prev["evidence"] = "uncertain"
            apply_facts(prev, t)
            if (
                prev["actionFamily"] == "A"
                and "难搬" not in prev["parameters"]
                and "自由搬" in t
            ):
                apply_facts(prev, quote(prev))
            continue
        planned.append(a)

    from .instruments import link

    return link(planned, ledger, rules, order)


def ordered(out, order):
    for a in out:
        a["ruleHints"] = list(dict.fromkeys(a["ruleHints"]))
        a["segmentIds"].sort(key=order.get)
        a["fragments"].sort(key=lambda pair: order[pair[0]])
    return out
