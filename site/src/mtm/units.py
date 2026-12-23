"""Determine billable boundaries from object continuity, role evidence and card exceptions."""

from collections import defaultdict
import re

from .ledger import FINAL, HAND_RELEASE, MOVE, RESULT, REST, SEPARATE, WALK, is_goal
from .semantic import (
    _REORIENT,
    _merge,
    _compatible,
    _NEW_GOAL,
    REPOSITION,
    PRESS,
    CHECK,
    BODY,
    PLACE,
    PICK,
)
from .roles import patient, GRIP
from .semantic_facts import review
from .scope import state
from .professional import evidence_text
from .sequence import hands, identity, refers

ALIGN = re.compile(REPOSITION + r"|调姿|翻转|转向|对齐|对位|对正|对准|校准|定向")
AUX = re.compile(
    r"^(?:操作员|操作者|员工|将|把|[左右双两]手|继续|保持|仍然?|始终|辅助|轻轻|自然|普通)*(?:"
    + GRIP
    + r"|持|支撑|扶持|托住|松手|松开(?:双手|左手|右手|手指)?|放开手)"
)
FRESH = re.compile(
    r"再次|另外|另取|另一|分别|独立|单独|逐个|力矩|用力|压紧|施力|按压|检查|检验|复查|拧紧|重新|移回|交接"
)
APPROACH = re.compile(r"(上方|下方|前方|正上方|外侧|旁边|附近|前|旁)$")
DIRECTION = re.compile(r"(?:向|朝|往)[上下左右内外前后](?:方|侧)?")


HELD_ONLY = re.compile(
    r"(?:[左右双]手|两手|手指)?(?:仍然?|一直|始终|全程|途中|继续)(?:接着|原样|仍旧|仍然?)?(?:拿住|握住|握着|夹住|夹着|捏住|托住|抱住|拿着)(?:不放|不动|它|其|该件)?|"
    r"(?:仍然?|一直|始终|保持|继续)?(?:拿在|握在|持在|捏在|提在|留在|夹在)(?:[左右双]?手)(?:中|里|上)(?:不放|不动|的状态)?|"
    r"(?:[左右双两]?手|手指|手掌)(?:全程|始终|并|仍然?|继续|一直)?(?:不离开?|未离开|未松开|不松开|保持接触)[\w-]{0,8}|"
    r"(?:全程|仍然?|一直|继续|始终)?(?:保持|维持)(?:手指|手掌|手|指尖|[左右双]手)(?:的)?(?:接触|接触不动|夹持|抓握|握持|控制)|"
    r"(?:[左右双两]?手)?(?:握着|握住|拿着|抓着|扶着|拿住|持着|托着)(?:已经?|事先)(?:装|夹|套|放|卡|插|扣)在[\w-]{1,9}(?:上|内|中|下|里)的[\w-]{1,10}"
)


def supporting(q, hits):
    if re.fullmatch(
        r"(?:[左右]手)?(?:手指|拇指|食指|指尖|脚掌|脚尖)(?:原先|原本|一直|始终|全程|仍然?)"
        r"(?:轻轻)?(?:贴着|贴在|停在|留在|保持接触|搭在)[\w-]{0,8}(?:按键|键|开关|按钮|踏板|旋钮|手柄)(?:表面|上|上面)?",
        q,
    ) and not re.search("用力|并|继续按|同时|按下|踩下|另|触发|抬起|扳动|转到|按动", q):
        return "持续保持"
    if state(q) != "完成":
        return ""
    from .strokes import support, independent

    if HAND_RELEASE.fullmatch(q):
        return "伴随动作"
    from .actuation import _CONTACT

    if (
        HELD_ONLY.fullmatch(q)
        and not _CONTACT.fullmatch(q)
        and not re.search(
            r"取出|推|移到|移至|拧|转动|按下|松开后|拔|放到|用力|使劲|压下|拿起|然后|再|检查|敲|送到|放下|提起|并将|核对|移动",
            q,
        )
    ):
        return "伴随动作"
    # A compound tool noun can itself contain a verb (e.g. 抛光).
    # Suppress only a complete grip + tool span, never a work predicate.
    if held := re.fullmatch(
        r"(?:用|以)?(?:[左右]手|手里|手中|手上|手)(?:已经?|早已|事先|原本|原先|一直|全程|仍然?|保持){0,3}"
        r"(?:紧紧|稳稳)?(?:握着|握紧|握|紧握|抓稳|捏着)(?:一[个块张支件把条片只套根颗枚本])?([\w-]{1,12})",
        q,
    ):
        from .instruments import _HEAD

        if _HEAD.fullmatch(held[1]):
            return "持续保持"
    if support(q):
        return "伴随动作"
    if independent(q):
        return ""
    # "Grip the load, lift it" contains a fresh physical acquisition even
    # when the first verb alone describes custody.
    if any(
        e["actionConcept"] == "acquire"
        and e["executionStatus"] == "完成"
        and re.fullmatch(
            r"(?:抬|拎|捧|拿|抱|提|抓|夹|托|举|搬)(?:起|起来|离开|起了)", e["quote"]
        )
        for e in hits
    ):
        return ""
    if is_goal(q):
        return "目标状态"
    if RESULT.fullmatch(q) and not re.search(CHECK + "|" + PICK + "|" + PRESS, q):
        return "结果状态"
    if REST.fullmatch(q) and not re.search(
        CHECK + "|" + PICK + "|" + PRESS + "|" + BODY + "|" + PLACE, q
    ):
        return "伴随动作"
    if (m := AUX.match(q)) and not re.search(
        PICK
        + "|"
        + CHECK
        + "|"
        + PRESS
        + "|"
        + PLACE
        + "|"
        + BODY
        + "|"
        + ALIGN.pattern
        + "|(?:向|往)[上下前后左右](?:移|挪|送)|摇|并|随后|再|操作|施力|固定|紧固|旋转|关闭|夹紧|螺|锁|卡扣",
        q[m.end() :],
    ):
        if "松" in m[0] or "放开" in m[0]:
            # A fastener being loosened is not the release of a held part.
            if q[m.end() :] and not any(
                e["actionConcept"] == "release" and e["objectId"] for e in hits
            ):
                return ""
            return "伴随动作"
        return "持续保持"
    return ""


# Compare only selectors present in both destinations. An unspecified
# color or side is not proof of either identity or a goal change.
_SELECTORS = (
    re.compile(r"[红黄蓝绿黑白橙灰紫]"),
    re.compile(r"[内外](?=侧|面|圈|壁|孔|沿|环|腔|缘)"),
    re.compile(r"[左右](?=侧|边|面|孔|槽|端|框|箱|盘|台|支架|工装|工位|定位)"),
    re.compile(r"(?:第([零一二三四五六七八九十\d]+)|([零一二三四五六七八九十\d]+)号)"),
    re.compile(
        r"(?<![A-Za-z0-9])(?:[A-Z]\d*|[甲乙丙丁])(?=[台架柜箱槽框孔盘位区线]|工位|端|号|点|侧|$)"
    ),
)


def distinct_sites(x, y):
    if not x or not y:
        return False
    for selector in _SELECTORS:
        if (a := selector.search(x)) and (b := selector.search(y)):
            if a.lastindex:
                from .semantic_facts import number

                if number(a[a.lastindex]) != number(b[b.lastindex]):
                    return True
            elif a[0] != b[0]:
                return True
    return False


def same_goal(a, b):
    x, y = a["target"], b["target"]
    if distinct_sites(x, y):
        return False
    left = evidence_text(a)
    right = evidence_text(b)
    if not (x or y):
        return bool(
            ALIGN.search(left)
            and ALIGN.search(right)
            and not re.search("打开|关闭|翻开|掀开", left + right)
        )
    if not x:
        return a["actionFamily"] == "A" or (
            ALIGN.search(left) and not re.search("打开|关闭|翻开|掀开", left)
        )
    if not y:
        return bool(ALIGN.search(right) and not re.search("另|再次|重新", right))
    if not APPROACH.search(x) and FINAL.search(a["verb"]):
        return False
    src = APPROACH.sub("", x).rstrip("上下内中")
    dst = y.rstrip("上下内中")
    return len(dst) >= 2 and len(src) >= 2 and (src.endswith(dst) or dst.endswith(src))


def can_continue(a, b, ledger):
    if (
        not a
        or a["actionFamily"] not in ("A", "P")
        or b["actionFamily"] not in ("A", "P")
    ):
        return False
    if identity(a) != identity(b):
        return False
    cooperative = False
    if not _compatible(a, b):
        # The second hand may orient an item held by the first. Require
        # corroboration from a subsequent two-hand movement of that very item.
        prev, cur = ledger.linked(a), ledger.linked(b)
        if (
            not prev
            or not cur
            or a["actionFamily"] != "A"
            or a["target"]
            or b["target"]
        ):
            return False
        event = cur[0]
        nxt = ledger.events[event["order"] + 1 : event["order"] + 2]
        cooperative = bool(
            {a["hand"], b["hand"]} == {"左手", "右手"}
            and "机器人" not in (a["actor"], b["actor"])
            and event["actionConcept"] == "orient"
            and nxt
            and nxt[0]["hand"] == "双手"
            and nxt[0]["objectId"] == event["objectId"]
            and nxt[0]["actionConcept"] in ("move", "place", "assemble")
            and nxt[0]["targetLocation"]
            and not FRESH.search(nxt[0]["quote"])
            and nxt[0]["executionStatus"] == "完成"
            and not nxt[0]["parallelGroup"]
            and prev[-1]["actionConcept"] == "acquire"
            and event["order"] == prev[-1]["order"] + 1
        )
        if not cooperative:
            return False
    if any(
        x["parallelGroup"]
        or x["issue"]
        or x["suggestions"]
        or x["evidence"] != "explicit"
        or x.get("boundary")
        or x["tool"]
        or x["quantity"] is not None
        or x["frequency"] is not None
        for x in (a, b)
    ):
        return False
    aid = ledger.refs(a)[0]
    bid = ledger.refs(b)[0]
    if not aid or aid != bid:
        return False
    src = evidence_text(b)
    if (
        FRESH.search(src)
        or _NEW_GOAL.search(src)
        or _REORIENT.search(src)
        or _REORIENT.search(evidence_text(a))
    ):
        return False
    aa = ledger.linked(a)
    bb = ledger.linked(b)
    if not aa or not bb:
        return False
    if any(e["actionConcept"] == "release" for e in aa):
        return False
    if any(
        e["actionConcept"] not in ("body", "hold", "goal", "result")
        or e["actionConcept"] == "body"
        and not WALK.search(e["quote"])
        for e in ledger.events[aa[-1]["order"] + 1 : bb[0]["order"]]
    ):
        return False
    if b["actionFamily"] == "A":
        return (
            a["actionFamily"] == "A"
            and not a["target"]
            and bool(re.search("取下|取出|提起|拿下", src))
            and not re.search("取下|取出|提起|拿下", evidence_text(a))
        )
    # Bringing a load close to the body to carry it is a transit phase,
    # provided the same held object then reaches a final destination. A walk
    # stays separately billable. Never bypass an inspection or a release.
    if (
        a["actionFamily"] == "A"
        and re.fullmatch(r"(?:端|提|托|捧|举|移|搬)[到至]", a["verb"])
        and re.fullmatch(r"(?:胸|身|腹)前", a["target"])
        and b["target"]
        and FINAL.search(b["verb"])
        and aa[-1]["order"] < bb[0]["order"]
    ):
        custody = ledger.states.get(bb[0]["stateBefore"], {})
        if (
            custody.get("gripped")
            and not custody.get("interrupted")
            and not custody.get("released")
            and not custody.get("placed")
        ):
            a["assumptions"].append("贴身移送暂按搬运过渡位置，核实中途有无独立目标")
            return True
    if cooperative or same_goal(a, b):
        if cooperative:
            a["hand"] = "双手"
            a["assumptions"].append(
                "结合后续双手移放暂按同件协作，核实中间是否交接或独立调姿"
            )
        return True
    # A model can resolve continuity between move/orient phases when
    # conventional destination cues are absent and custody is evidenced.
    proof = bb[0].get("proposedContinuation")
    if not proof or proof != aa[-1]["eventId"] or a["target"]:
        return False
    prior = ledger.states.get(bb[0]["stateBefore"], {})
    if not prior.get("gripped") or prior.get("interrupted") or prior.get("released"):
        return False
    if (
        aa[-1]["actionConcept"] not in {"orient", "move", "acquire"}
        or bb[0]["actionConcept"] not in {"place", "move", "orient"}
        or not (b["target"] or bb[0]["direction"])
    ):
        return False
    bb[0]["continuationUsed"] = True
    return True


def combine(a, b):
    method = [a["method"]]
    if b["target"]:
        if a["target"] and APPROACH.search(a["target"]):
            method.append("经" + a["target"])
        if (
            not a["target"]
            and a["actionFamily"] == "P"
            and ALIGN.search(a["verb"])
            and not a["method"]
        ):
            method.append(a["verb"])
        a.update(verb=b["verb"], target=b["target"])
    elif ALIGN.search(b["verb"]):
        method.append(b["verb"] + ("" if b["method"] in b["verb"] else b["method"]))
    if b["method"] and not any(b["method"] in m for m in method):
        method.append(b["method"])
    a["method"] = "、".join(dict.fromkeys(filter(None, method)))
    _merge(a, b)
    a["ruleHints"] = list(dict.fromkeys(a["ruleHints"] + ["N02"]))
    a["assumptions"] = [
        n for n in a["assumptions"] if not n.startswith(("P01 假设", "未说明目标位置"))
    ]
    a["assumptions"].append(
        "同件连续控制，过渡、调姿与最终目标合并，核实有无独立目的或松手"
    )
    a["linkBasis"] = "原文连续取送或同一定位目标，未见独立中断"


def supplemental(a, hits):
    """Resolve argument scope without silently repairing an explicit contradiction."""
    q = evidence_text(a)
    if state(q) != "完成" or not hits:
        return
    k = a["actionFamily"]
    active = [e for e in hits if e["standalone"]]
    if not active:
        return
    patient_event = next(
        (
            e
            for e in active
            if e["objectName"]
            and e["actionConcept"] in MOVE | {"acquire", "force", "deform"}
        ),
        None,
    )
    # A location or part name may contain a verb. A noun-internal match
    # cannot overrule the predicate outside it. Require a full source,
    # actual acquisition and patient, with no independently priced detail.
    if (
        len(active) == 1
        and k == "P"
        and not a["issue"]
        and not a["parameters"]
        and not a["tool"]
        and not a["parallelGroup"]
    ):
        ev = active[0]
        src, obj, v = ev["sourceLocation"], ev["object"], ev["originalVerb"]
        if (
            ev["actionConcept"] == "acquire"
            and src
            and obj
            and v
            and a["verb"]
            and a["verb"] in src
            and a["verb"] not in q.partition(src)[2]
            and src in q
            and v in q.partition(src)[2]
            and obj in q.partition(src)[2]
            and not ev["targetLocation"]
            and ev["objectId"]
        ):
            a.update(
                actionFamily="A",
                verb=v,
                object=obj,
                origin=src,
                target="",
                ruleHints=["A01"],
                linkBasis="谓词位于来源名称之外，按来源、取得和受作用对象重新定位",
            )
            a["assumptions"] = [
                x for x in a["assumptions"] if not x.startswith("P01 假设")
            ]
            a["assumptions"].append("来源名称含动作词，请核实控制权及连续目标")
            k = "A"
    if k in ("A", "P"):
        old = a["object"]
        clean = patient(old)
        if re.search(r"各(?:净)?重|且(?:抓取|夹取|拿取|取出)", q):
            clean = re.sub(r"^(?:各[、且的]*|且)(?=.)", "", clean)
        if clean and clean != old and clean in q:
            a["object"] = clean
        if (
            k == "P"
            and re.match(r"^(?:调整|微调|对准|对位|向[上下左右])", old)
            and patient_event
        ):
            a["object"] = patient_event["objectName"]
            if adjustment := re.search(r"(?:调整|微调|改变)(?:方向|姿态|角度)", q):
                a["method"] = adjustment[0]
        if (
            a["target"]
            and (m := DIRECTION.search(q))
            and m[0] not in a["method"]
            and m[0] not in a["target"]
        ):
            a["method"] = "、".join(filter(None, (a["method"], m[0])))
        if (
            k == "A"
            and not a["object"]
            and patient_event
            and patient_event["objectName"] in q
        ):
            a["object"] = patient_event["objectName"]
            if adjustment := re.search(r"(?:调整|微调|改变)(?:方向|姿态|角度)", q):
                a["method"] = adjustment[0]
            a["issue"] = "；".join(
                t for t in a["issue"].split("；") if t != "取物对象不明确"
            )
    if (
        k in ("A", "P", "")
        and len(active) == 1
        and active[0]["actionConcept"] == "place"
        and active[0]["originalVerb"] == "留在"
    ):
        ev = active[0]
        if ev["object"] and ev["target"] and ev["object"] in q:
            a.update(
                actionFamily="P",
                target=ev["target"],
                object=ev["object"],
                verb="留在",
                ruleHints=["P01"],
                issue="",
                evidence="explicit",
            )
            a["assumptions"].append("留置可能只描述既有位置，须确认有独立移放")
    if (
        k in ("", "Z")
        and not a["tool"]
        and not a["parameters"]
        and not re.search("矛盾|冲突|无效", a["issue"])
    ):
        separation = next(
            (
                e
                for e in active
                if SEPARATE.fullmatch(e["originalVerb"])
                and e["object"]
                and e["object"] in q
            ),
            None,
        )
        force = next(
            (
                e
                for e in active
                if e["actionConcept"] == "force" and e["object"] and e["object"] in q
            ),
            None,
        )
        if separation and force and separation["object"] == force["object"]:
            a.update(
                actionFamily="Z",
                verb=force["originalVerb"] + "并" + separation["originalVerb"],
                object=separation["object"],
                ruleHints=["Z01", "L02", "N02"],
                issue="",
                evidence="explicit",
            )
            a["assumptions"].append(
                "同一对象的受力与脱离视作一个操作目的，核实单向执行或往复及次数"
            )
        elif (
            force
            and force["originalVerb"] in ("轻压", "施压")
            and not a["actionFamily"]
        ):
            a.update(
                actionFamily="Z",
                verb=force["originalVerb"],
                object=force["object"],
                ruleHints=["Z01"],
                issue="",
                evidence="explicit",
            )
            a["assumptions"].append(
                "请核实为独立施力还是定位末段，独立时需确认执行方式"
            )


def _prior_control(action, events, ledger):
    """Let the observed hand resolve an elided patient after interleaved work."""
    family = action["actionFamily"]
    if family not in ("P", "Z"):
        return
    concepts = MOVE if family == "P" else {"force", "deform", "tool"}
    positions = [
        e
        for e in events
        if e["actionConcept"] in concepts
        and e["standalone"]
        and e["executionStatus"] == "完成"
        and e["objectId"]
    ]
    if len(positions) != 1:
        return
    event = positions[0]
    previous = ledger.states.get(event["stateBefore"], {})
    if not previous.get("gripped") or previous.get("released"):
        return
    held = set(previous.get("hands", ())) - {"未指明"}
    now = set(hands(action["hand"])) - {"未指明"}
    if now and held and not now.intersection(held):
        review(action, "前后控制手不同，缺少交接或重新取得的证据")
        return
    if (
        not now
        or not held
        or not event["objectName"]
        or (action["object"] and not refers(action["object"]))
        or (event["object"] and not refers(event["object"]))
        or not event["linkBasis"]
    ):
        return
    action["object"] = event["objectName"]
    action["linkBasis"] = "根据实际持有手和前序取物关联"
    action["issue"] = "；".join(
        note for note in action["issue"].split("；") if note != "请确认所放置的对象"
    )
    action["assumptions"].append("根据同手持续控制补全操作对象，请核对中途是否曾松手")


def organize(raw, ledger, excluded):
    """Use roles to connect facts. Preserve every non-billable observation in the event ledger."""
    out = []
    hand_groups = defaultdict(list)
    for a in raw:
        a.setdefault("linkBasis", "")
        hits = ledger.linked(a)
        q = evidence_text(a)
        rel = supporting(q, hits)
        if rel and out and out[-1]["actionFamily"] == "B":
            from .actuation import _FOLLOW

            if _FOLLOW.fullmatch(q) and state(q) == "完成":
                rel = ""
        if (
            rel == "持续保持"
            and a.get("target")
            and (
                re.search(PLACE, q)
                or a["actionFamily"] == "P"
                and re.search("定位|摆正|摆好|就位|放稳|停在", q)
            )
        ):
            rel = ""
        if rel == "持续保持" and any(
            e["standalone"]
            and e["actionConcept"] in MOVE | {"force", "inspect", "control", "deform"}
            for e in hits
        ):
            rel = ""
        if rel:
            for e in hits:
                if e["originalVerb"] in q or not e["originalVerb"]:
                    e.update(relation=rel, standalone=False)
            if (
                rel == "目标状态"
                and out
                and out[-1]["actionFamily"] in ("A", "P")
                and identity(a) == identity(out[-1])
            ):
                lead = out[-1]
                code_id = ledger.refs(lead)[0]
                if code_id and any(e["objectId"] == code_id for e in hits):
                    _merge(lead, a, False)
                    lead["method"] = "、".join(filter(None, [lead["method"], q]))
                    lead["ruleHints"].append("N02")
                    continue
            for sid, quote in a["fragments"]:
                begin = ledger.segments[sid]["text"].find(quote)
                if begin >= 0:
                    excluded.append(
                        dict(
                            segmentId=sid,
                            start=begin,
                            end=begin + len(quote),
                            quote=quote,
                            completion="伴随",
                            reason=rel + "，保留证据，不独立计时",
                            stateOnly=True,
                            negated=False,
                            ruleIds=["N02"],
                            eligible=False,
                        )
                    )
            continue
        if (
            rel == ""
            and any(x["relation"] == "持续保持" for x in hits)
            and not any(x["standalone"] for x in hits)
        ):
            if re.fullmatch(r"(?:[左右双]手)?(?:继续)?握持", q):
                continue
        if any(e.get("modelEvidence") for e in hits):
            from .field_fusion import enrich_action

            enrich_action(a, hits)
        _prior_control(a, hits, ledger)
        supplemental(a, hits)
        # Shared-patient predicates can straddle the lexical parser's boundary.
        if (
            out
            and hits
            and out[-1]["segmentIds"] == a["segmentIds"]
            and a["actionFamily"] == "P"
            and not out[-1]["actionFamily"]
            and not a["issue"]
        ):
            prev = out[-1]
            older = ledger.linked(prev)
            if (
                len(older) == len(hits) == 1
                and older[0]["quote"] == hits[0]["quote"]
                and older[0]["actionConcept"] == hits[0]["actionConcept"] == "orient"
                and older[0]["objectId"]
                and older[0]["objectId"] == hits[0]["objectId"]
                and _compatible(prev, a)
                and not FRESH.search(q)
            ):
                out.pop()
                a["fragments"] = prev["fragments"] + a["fragments"]
                combo = older[0]["originalVerb"] + "并" + a["verb"]
                a.update(verb=combo, method=combo)
                a["ruleHints"].append("N02")
        if a["parallelGroup"] and not any(
            e["parallelGroup"] and e["standalone"] and e["hand"] != a["hand"]
            for h in hits
            for e in ledger.parallel[h["parallelGroup"]]
        ):
            if any(h["parallelGroup"] for h in hits) and any(
                not e["standalone"]
                for h in hits
                for e in ledger.parallel[h["parallelGroup"]]
            ):
                a["parallelGroup"] = ""
                a["issue"] = "；".join(
                    n
                    for n in a["issue"].split("；")
                    if not n.startswith(("双手同时处理", "核实并行关系"))
                )
                a["ruleHints"] = [v for v in a["ruleHints"] if v != "A03"]
        for e in hits:
            if (
                e["parallelGroup"]
                and e["standalone"]
                and a not in hand_groups[e["parallelGroup"]]
            ):
                hand_groups[e["parallelGroup"]].append(a)
        out.append(a)
    for key, group in hand_groups.items():
        if {"左手", "右手"} <= {a["hand"] for a in group}:
            for a in group:
                a["parallelGroup"] = "并行-" + key
                if (
                    a["actionFamily"] in ("A", "P")
                    and "A03" not in a["ruleHints"]
                    and len({x["object"] for x in group if x["object"]}) > 1
                ):
                    a["ruleHints"].append("A03")
                a["assumptions"].append("核实双手控制条件后再计时，不按先后相加")
    planned = []
    for a in out:
        last = next((b for b in reversed(planned) if b["actionFamily"] != "K"), None)
        if last and can_continue(last, a, ledger):
            # If the second fragment inherits a patient through an earlier
            # misread role, keep the verified patient of the acquisition.
            combine(last, a)
            for e in ledger.linked(a):
                if e["standalone"]:
                    e["relation"] = "连续复合动作"
        else:
            planned.append(a)
    from .distribution import apply_distribution, limit_executions

    for a in planned:
        apply_distribution(a)
        a["assumptions"] = list(dict.fromkeys(a["assumptions"]))
        if any(e.get("componentLink") for e in ledger.linked(a)):
            a["assumptions"].append(
                "另一手可能控制同一组件的局部，请确认部件从属和独立定位目的"
            )
        if a["actionFamily"] == "Z" and re.search("直至|直到", evidence_text(a)):
            a["assumptions"].append(
                "达到终态不另计动作，仅在本次施力独立时单列，否则并入定位"
            )
        if (
            a["actionFamily"] == "P"
            and a["target"]
            and re.search("工装|夹具|对齐|精调|微调", evidence_text(a))
            and not a["parameters"].get("放置")
        ):
            a["assumptions"].append(
                "仅凭工装和对位不能确定放置精度，请核实配合间隙及减速要求"
            )
        if a["actionFamily"] == "VA" and re.search("及|、|和|与", a["object"]):
            a["assumptions"].append(
                "请按 V01 核实视线移动及独立判断次数，不能直接按部位数计时"
            )
        if (
            a["actionFamily"] == "P"
            and a["object"]
            and re.search("及|、|和|与", a["object"])
        ):
            a["assumptions"].append("多个受作用部件，核实是否共同定位或有各自操作目的")
    limit_executions(planned, ledger, excluded)
    return planned
