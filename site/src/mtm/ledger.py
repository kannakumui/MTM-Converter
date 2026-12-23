"""Source-ordered physical facts. Neither ZEN eligibility nor a candidate can change custody."""

from collections import defaultdict
from copy import deepcopy
from . import patterns as re

from .roles import events, patient, MEASURE
from .bps import COMPONENTS
from .semantic_facts import NUM, number
from .sequence import hands, refers
from .semantic import HAND, PICK, CHECK, PLACE, REPOSITION, PRESS, BODY, _NEW_GOAL
from .progress import stage

GOAL = re.compile(
    r"^(?:以便|从而|以?使(?:得)?|让|确保|保持)(?:其|它|该|此|.+?)(?:朝[向上下前后左右内外]|向[上下左右前后]|对齐|对正|齐平|对中|重合|到位|处于|位于|就位|平行|垂直|贴合|外露|保持水平)"
)
RESULT = re.compile(
    r"^(?:由此|至此|已|即|便|就|最终|这样)*(?:完成(?:了)?(?:本次|本工序|该|人工|手动|自动|设备|工件|零件|物料)*.{0,7}(?:作业|流程|操作|上料|下料|装料|装载|送料|装配)|.{1,10}(?:上料|下料|放置|装配|装载|安装)(?:完毕|完成|结束))$"
)
REST = re.compile(
    r"^(?:普通|缓慢|轻轻|自然|随后|然后|操作员|员工|操作者|将|把|再)*(?:(?:左手|右手|双手|两手)?(?:收回|撤回|移开|收起)(?:左手|右手|双手|两手|手臂|手指|手)?|(?:两手|双手|左手|右手)(?:离开|移开).*)$"
)
SURFACE = re.compile(
    r"(?:的)?(?:上端面|下端面|端面|背面|正面|反面|内部|外部|内侧|外侧|外观|开口|表面|上部|底部|顶部|侧面)(?:[、及和与].*)?$"
)
# Record a hand-only release in the object ledger even though it has no
# separate time charge. A tool, fastener or control as patient disqualifies it.
HAND_RELEASE = re.compile(
    r"(?:最后|随即|再|然后|并|随后|接着)?(?:[左右双两]?手|手指|双手手指)?(?:彻底|慢慢|轻轻|完全|同时|一起)?"
    r"(?:松手|撒手|放开|放手|松开|脱手)(?:左手|右手|双手|手指|手|两手)?(?:了|后)?"
)
RELEASE = re.compile(
    r"(?:松手|放开手|松开(?:双手|两手|手指|左手|右手)|(?:双手|两手|[左右]手)离开)"
)
SEPARATE = re.compile(r"去除|移除|剥离|剥去|扯下|拆除|撕掉|脱去")
PACKAGE = re.compile(r"包装|包材|裹膜|防护膜|保护膜|塑料袋")
FINAL = re.compile(
    r"放入|放进|放至|放到|放回|放在|放于|放置|装入|插入|套入|装到|留在|置于|塞入|搁到|嵌入|安装|插进|倒入"
)
PART = re.compile(
    r"^(?:这|该|上述|同一|一个|一件|已取下的|取下的|已拆下的|带[^的]*包装的|带包装的)+"
)
MOVE = {"move", "orient", "place", "assemble"}
SUPPORT = {"持续保持", "伴随动作", "结果状态", "目标状态", "条件动作", "未执行"}
WALK = re.compile(
    r"行走|走向|走到|走回|走动|步行|前行|后退|转身|弯腰|起身|站起|直起|下蹲|蹲下"
)


_REMAINDER = re.compile(rf"(?:剩余|还剩|余下|剩下|其余|余)({NUM}){MEASURE}")
_BATCH = re.compile(rf"(?:总共|共有|共计|一共|合计)({NUM}){MEASURE}")


def _quantity_state(obj, event):
    """Store observed counts; never infer an inventory from a frequency."""
    quote = event["quote"]
    if count := re.match(NUM, str(event.get("quantity") or "")):
        obj["quantity"] = event["quantity"]
        if event["actionConcept"] == "acquire":
            obj["remainingQuantity"] = None
    if batch := _BATCH.search(quote):
        obj["batchQuantity"] = batch[1]
    if remainder := _REMAINDER.search(quote):
        obj["remainingQuantity"] = remainder[1]
    elif count and event["actionConcept"] in ("place", "assemble"):
        base = obj.get("remainingQuantity") or obj.get("batchQuantity")
        if base and len(base) < 12 and len(count[0]) < 12:
            remaining = number(base) - number(count[0])
            if remaining >= 0:
                obj["remainingQuantity"] = str(remaining)
                event["provenance"]["remainingQuantity"] = "按同一批已放置量推算，待核对"


def head(name):
    value = PART.sub("", patient(name))
    if len(value) > 4:
        value = re.sub(r"(?:工件|零件|部件)$", "", value)
    return value


def alias(a, b):
    """A shared component head needs a unique temporal or manual anchor too."""
    a, b = head(a), head(b)
    if not a or not b or min(len(a), len(b)) < 2:
        return False
    if a == b:
        return True
    if any(x in ("工件", "零件", "部件", "组件", "物料") for x in (a, b)):
        return False
    if a.endswith(b) or b.endswith(a):
        return True
    # Two descriptive modifiers may differ, but explicit variants and colors do not.
    return a[-2:] == b[-2:] and not any(
        re.search(r"[A-Za-z\d]|红|黄|蓝|黑|白|绿|左右|小号|大号", x[:-2])
        for x in (a, b)
    )


def is_goal(q):
    return bool(
        GOAL.search(q)
        and not re.search(
            PICK
            + "|"
            + PRESS
            + "|"
            + CHECK
            + "|"
            + PLACE
            + "|"
            + BODY
            + "|"
            + REPOSITION,
            q,
        )
    )


def relation(e):
    q, k = e["quote"], e["actionConcept"]
    if e["executionStatus"] == "条件":
        return "条件动作"
    if e["executionStatus"] in ("否定", "计划", "进行中", "已观察"):
        return "未执行"
    if is_goal(q):
        return "目标状态"
    if RESULT.fullmatch(q) and not re.search(CHECK + "|" + PICK + "|" + PRESS, q):
        return "结果状态"
    if (
        e["executionStatus"] == "伴随"
        or REST.fullmatch(q)
        or k in ("transfer", "release")
    ):
        return "伴随动作"
    if k == "hold":
        return "持续保持"
    if e["parallelGroup"]:
        return "并行执行"
    if _NEW_GOAL.search(q) or k in ("inspect", "force", "control", "tool", "process"):
        return "独立动作"
    return "顺序执行"


def primary_name(e):
    q, k = e["quote"], e["actionConcept"]
    obj = patient(e["object"])
    if k in ("body", "process") or RESULT.fullmatch(q) or REST.fullmatch(q):
        return ""
    if k == "release" and re.search("松开(?:手指|双手|左手|右手)", q):
        return ""
    if k in ("inspect", "force"):
        obj = SURFACE.sub("", obj)
    if k == "orient" and re.match("^(?:方向|位置|姿态|角度)(?:并|且|$)", obj):
        return ""
    if is_goal(q):
        return ""
    if obj and obj not in q and not e.get("linkBasis"):
        return ""
    return obj


def can_continue(previous, event):
    """The literal ledger, not a provisional name in the model's reply,
    must support a single uninterrupted transfer. Billing is checked later."""
    if (not previous or not event.get("objectId")
            or previous.get("objectId") != event["objectId"]
            or previous["actionConcept"] not in {"acquire","move","orient","hold"}
            or event["actionConcept"] not in MOVE
            or previous["order"]+1!=event["order"]
            or {previous["hand"],event["hand"]}=={"左手","右手"}):
        return False
    if previous["target"] and event["target"] and previous["target"]!=event["target"]:
        return False
    return all(
        item["executionStatus"]=="完成" and not item["parallelGroup"]
        and not item["force"] and item["relation"] in ("顺序执行","持续保持")
        for item in (previous,event)
    )


def adjacent_reference(ledger, event, reference):
    """Find a literal antecedent of a dropped patient. Never decide by recency alone."""
    from .sequence import identity

    if (event.get("objectId") or event["actionConcept"] not in MOVE
            or (event["object"] and not refers(event["object"]))
            or not reference or refers(reference)):
        return None
    order = event["order"]
    candidates = [
        x for x in ledger.events[max(0,order-2):order]
        if identity(ledger.segments[x["sourceSegmentId"]]) ==
           identity(ledger.segments[event["sourceSegmentId"]])
        and x["objectId"] and reference in x["quote"]
        and reference in ledger.catalog[x["objectId"]]["names"]
        and x["actionConcept"] in MOVE | {"hold","acquire"}
        and x["executionStatus"]=="完成" and not x["parallelGroup"]
        and (not x["hand"] or not event["hand"] or x["hand"]==event["hand"])
    ]
    if len({x["objectId"] for x in candidates})==1 and candidates[-1]["order"]==order-1:
        return candidates[-1]
    return None


class Ledger:
    def __init__(self, segments, extracted=None):
        self.events = []
        self.by_id = defaultdict(list)
        self.segments = {}
        self.order = {}
        self.objects = {}
        self.states = {}
        self.parallel = defaultdict(list)
        self.prior = None
        self.pool = []
        self.scope = None
        self.feed(segments, extracted)

    def feed(self, segments, extracted=None):
        for s in segments:
            self.order.setdefault(s["id"], len(self.order))
            self.segments[s["id"]] = s
        if extracted is None:
            with stage("events"):
                extracted = events(segments)
        with stage("objects"):
            for i, e in enumerate(extracted):
                # Some industrial compound nouns absorb a following destination verb.
                # Recover a second role only from an actual directional complement.
                tail = extracted[i + 1] if i + 1 < len(extracted) else None
                m = (
                    re.search(
                        r"(?:并|且|再)(?:向[上下左右])?(" + PLACE + r")(.+)$",
                        e["quote"],
                    )
                    if e["actionConcept"] == "orient"
                    else None
                )
                if m and not (
                    tail
                    and tail["quote"] == e["quote"]
                    and tail["originalVerb"] == m[1]
                ):
                    e["object"] = patient(e["object"].partition("并")[0])
                    if e["object"] in ("方向", "方位", "位置"):
                        e["object"] = ""
                    self.observe(e)
                    extra = dict(
                        e,
                        actionId=e["actionId"] + ":end",
                        actionConcept="place",
                        originalVerb=m[1],
                        object="",
                        targetLocation=m[2],
                        purpose="移放到目标",
                        precedingActionIds=[e["actionId"]],
                    )
                    self.observe(extra)
                else:
                    self.observe(e)
        from .fact_audit import anchor_events

        anchor_events(self.events)
        previous = {}
        for event in self.events:
            oid = event["objectId"]
            if oid and event.get("actionEvidence"):
                if oid in previous and (
                    event["linkBasis"] or not event["object"] or refers(event["object"])
                ):
                    event["contextEvidence"].append(
                        dict(previous[oid], source="上下文")
                    )
                if (
                    event["object"]
                    and not refers(event["object"])
                    and event["object"] in event["quote"]
                ):
                    previous[oid] = event["actionEvidence"]
        # Record a possible assembly link without transferring ownership, names
        # or measured factors. Require an uninterrupted grip, orientation and
        # mating sequence on the other hand. A mere adjacent noun is insufficient.
        for a, h, d, p in zip(
            self.events, self.events[1:], self.events[2:], self.events[3:]
        ):
            parent, part = a["objectId"], h["objectId"]
            if (
                not parent
                or not part
                or parent == part
                or {a["hand"], h["hand"]} != {"左手", "右手"}
                or [a["actionConcept"], h["actionConcept"], d["actionConcept"]]
                != ["acquire", "hold", "orient"]
                or not (part == d["objectId"] == p["objectId"])
                or self.objects[parent]["station"] != self.objects[part]["station"]
                or any(e["executionStatus"] != "完成" for e in (a, h, d, p))
                or not p["target"]
                or not re.search("装入|套入|插入|接入|连接|插接", p["originalVerb"])
            ):
                continue
            link = dict(
                parentId=parent,
                partId=part,
                confirmed=False,
                basis="另一手持续控制局部并调姿接合，可能属于同一组件，需核实",
                evidence=[x["eventId"] for x in (a, h, d, p)],
            )
            self.objects[part]["componentLink"] = link
            for event in (h, d, p):
                event["componentLink"] = link
        for current, following in zip(self.events, self.events[1:]):
            if current["actionId"] in following.get("precedingActionIds", ()):
                current["followingActionIds"] = [following["actionId"]]
        self.catalog = {
            o["id"]: {
                "names": o["names"],
                "station": o["station"],
                "lastState": o["state"],
                "componentLink": o.get("componentLink"),
                "evidence": list(dict.fromkeys(o["history"])),
            }
            for o in self.objects.values()
        }

    def save(self, o, e, why):
        new = o["id"] + "." + str(len(o["history"]) + 1)
        o.update(
            state=new,
            seen=len(self.events),
            basis=why,
            uncertain=bool(o["uncertainty"]),
        )
        o["history"].append(e["eventId"])
        self.states[new] = deepcopy(
            {
                k: v
                for k, v in o.items()
                if k not in ("history", "seen", "station", "state")
            }
        )
        return new

    def locate(self, name, hand, e):
        k = e["actionConcept"]
        query = set(hands(hand)) - {"未指明"}
        if (not name and k in ("place","move") and e["target"] and not e["origin"]
                and not e["tool"] and self.prior and self.prior["pending"]
                and not self.prior["interrupted"] and not self.prior["released"]
                and e["order"]):
            last=self.events[e["order"]-1]
            if (last["sourceSegmentId"]==e["sourceSegmentId"]
                    and last["actionConcept"]=="acquire" and not last["target"]
                    and last["objectId"]==self.prior["id"]
                    and can_continue(last,dict(e,objectId=last["objectId"]))):
                return self.prior,"同句取物紧接唯一去向，保持对前项的控制"
        candidates = []
        for o in self.pool:
            dist = len(self.events) - o["seen"]
            controlled = bool(set(o["hands"]) & query)
            other = bool(query and set(o["hands"]) - {"未指明"} and not controlled)
            exact = name in o["names"]
            explicit_same = bool(
                re.search(r"(?:同一|该|上述|原来那|原来的|这[一个件只块])", e["quote"])
                and any(alias(n, name) for n in o["names"])
            )
            if (
                k == "acquire"
                and not explicit_same
                and (
                    o["released"]
                    or other
                    or not o["pending"]
                    or _NEW_GOAL.search(e["quote"])
                    or not re.search("取下|拿下|取出|提起|移出", e["originalVerb"])
                )
            ):
                continue
            if dist > 8 and not o["hands"] and not explicit_same and not o["pending"]:
                continue
            if (
                k == "acquire"
                and not explicit_same
                and o["packaged"] is False
                and "带" in name
                and PACKAGE.search(name)
            ):
                continue
            if not name or refers(name):
                if o["released"] or other or (not o["hands"] and dist > 2):
                    continue
                if not name and not (o["hands"] or o is self.prior and dist <= 2):
                    continue
                if o["interrupted"] and not o["hands"]:
                    continue
                score = (
                    10 * controlled
                    + 3 * bool(o["hands"])
                    + int(o is self.prior and dist <= 2 and not o["hands"])
                )
            elif exact or explicit_same:
                score = 40 + 8 * controlled + int(dist < 4) - 4 * other
            elif (
                not other
                and any(alias(name, n) for n in o["names"])
                and (controlled or dist <= 4 and (o["hands"] or o is self.prior))
                and not o["released"]
            ):
                score = 20 + 5 * controlled + int(o is self.prior)
            else:
                continue
            if k == "hold" and other and not exact:
                continue
            candidates.append((score, o, exact))
        candidates.sort(key=lambda item: -item[0])
        if len(candidates) > 1 and candidates[0][0] == candidates[1][0]:
            return None, "多个对象均符合，需确认指代"
        if candidates:
            _, o, exact = candidates[0]
            return (
                o,
                "原名及工序一致"
                if exact
                else "按同手控制、物料名称与相邻证据关联"
                if name and not refers(name)
                else "按唯一受控对象或连续目标关联",
            )
        return None, ""

    def component(self, ob, event, name):
        # Keep separate identities. No quantity, custody or location inheritance.
        if ob.get("componentLink"):
            event["componentLink"] = ob["componentLink"]
            return
        candidates = next((owners for part, owners in COMPONENTS.items()
                           if name.endswith(part)), ())
        if not candidates:
            return
        possible = [
            target for target in self.pool
            if target is not ob and not target["released"]
            and (target["hands"] or len(self.events) - target["seen"] <= 3)
            and any(n.endswith(tuple(candidates)) for n in target["names"])
        ]
        if len(possible) == 1:
            parent = possible[0]
            event["componentLink"] = ob["componentLink"] = dict(
                parentId=parent["id"], partId=ob["id"], confirmed=False,
                basis="同一工序内存在唯一匹配的整体，部件归属待核实",
                evidence=[parent["history"][-1], event["eventId"]],
            )
        elif len(possible) > 1:
            event["unknownFields"].append("多个整体可能包含此部件，归属待核实")

    def observe(self, e):
        sid = e["sourceSegmentId"]
        s = self.segments[sid]
        if (s.get("station", ""), s.get("groupId", "")) != getattr(
            self, "_identity", None
        ):
            self._identity = (s.get("station", ""), s.get("groupId", ""))
            self.pool = []
            self.prior = None
            self.scope = s.get("station", "")
        q = e["quote"]
        k = e["actionConcept"]
        if (RELEASE.search(q) and k == "unknown") or HAND_RELEASE.fullmatch(q):
            k = e["actionConcept"] = "release"
        if m := re.search(HAND, q):
            if k != "transfer":
                e["hand"] = m[0]
                e["provenance"]["hand"] = "原文明确描述"
        if k == "unknown" and REST.fullmatch(q) and re.search(r"收回|撤回|移开", q):
            # Withdrawing a specific hand is evidence of lost control only after placement.
            controlled = [
                o
                for o in self.pool
                if o["hands"]
                and o["placed"]
                and set(hands(e["hand"])) & set(o["hands"])
            ]
            if len(controlled) == 1:
                k = e["actionConcept"] = "release"
                e.update(
                    originalVerb=q,
                    object=controlled[0]["names"][-1],
                    linkBasis="放置后撤手，释放时点待核实",
                )
        if k == "unknown" and (
            m := re.search(r"(?:将|把)(.+?)(" + PLACE + r")(.+)", q)
        ):
            k = e["actionConcept"] = "place"
            e.update(object=patient(m[1]), originalVerb=m[2], targetLocation=m[3])
        if k == "unknown" and (m := re.search(r"(?:将|把)?(.+?)留在(.+)", q)):
            k = e["actionConcept"] = "place"
            e.update(object=patient(m[1]), originalVerb="留在", targetLocation=m[2])
        hand = e["hand"]
        name = (
            e["object"]
            if k == "release" and REST.fullmatch(q) and e["linkBasis"]
            else primary_name(e)
        )
        rel = relation(e)
        if rel in ("目标状态", "结果状态"):
            e["purpose"] = q
            e["actionConcept"] = k = "goal" if rel == "目标状态" else "result"
        if k == "body":
            e["hand"] = ""
        if not e["actor"] and k != "process" and e["executionStatus"] == "完成":
            e.update(actor="操作者")
            e["provenance"]["actor"] = "工序语境推断"
        e.update(
            eventId=e["actionId"],
            sourceSegmentIds=[sid],
            sourceEvidence=dict(
                segmentId=sid,
                start=e["evidenceSpan"][0],
                end=e["evidenceSpan"][1],
                quote=q,
            ),
            objectId="",
            objectName=name,
            origin=e["sourceLocation"],
            target=e["targetLocation"],
            relation=rel,
            stateBefore="",
            stateAfter="",
            unknownFields=list(e["unresolvedFields"]),
            evidenceStatus=e["executionStatus"],
            standalone=rel not in SUPPORT,
            controlBasis="",
            order=len(self.events),
        )
        if e["parallelGroup"]:
            self.parallel[e["parallelGroup"]].append(e)
        self.events.append(e)
        self.by_id[sid].append(e)
        if e["executionStatus"] not in ("完成", "伴随") or rel in (
            "未执行",
            "条件动作",
            "结果状态",
        ):
            return
        if k in ("process", "inspect", "force", "tool", "control", "deform"):
            for x in self.pool:
                if x["continuous"] or x["pending"]:
                    x.update(interrupted=True, continuous=False, pending=False)
                    self.save(x, e, "独立操作中断连续取放，未据此推断松手")
        if k in ("force", "assemble", "deform", "tool"):
            # Only the currently held tool may participate in this operation.
            # A contextual association stays separate from observed object facts.
            operating_hands = set(hands(e.get("hand")))
            named_tool = e.get("tool", "")
            tools = [
                x
                for x in self.pool
                if x["hands"]
                and not x["released"]
                and not x["placed"]
                and (
                    operating_hands & set(x["hands"])
                    or "未指明" in operating_hands
                    or "未指明" in x["hands"]
                )
                and any(
                    alias(named_tool, n)
                    if named_tool
                    else re.search(r"(?:枪|扳手|刀|钻|钳|布|刷|工具)$", n)
                    for n in x["names"]
                )
            ]
            if len(tools) == 1:
                tool = tools[0]
                e["toolObjectId"] = tool["id"]
                certain = bool(named_tool and named_tool in q)
                why_tool = (
                    "原文指定持有工具"
                    if certain
                    else "按唯一在手工具关联，实际使用待核实"
                )
                e["provenance"]["toolObjectId"] = why_tool
                if certain:
                    tool.update(phase="使用中", lastSegment=sid)
                else:
                    tool.update(phase="可能使用中", lastSegment=sid)
                self.save(tool, e, why_tool)
        if k == "body" and e.get("carriedObject") and e["target"] and e["target"] in q:
            # A companion displacement is a location hypothesis only. Never
            # infer acquisition, installation, release, or a second billable unit.
            carried = e["carriedObject"]
            held = [
                o
                for o in self.pool
                if o["hands"]
                and o["gripped"] is True
                and not o["released"]
                and any(alias(carried, n) for n in o["names"])
            ]
            if (
                len(held) == 1
                and carried in q
                and re.search(
                    r"(?:携|带|持|提|搬|抱|托|捧|运|抬|拿).{0,4}" + re.escape(carried),
                    q,
                )
            ):
                ob = held[0]
                why = "AI 关联携带物与目的地，前序有唯一持物证据，随行位置待确认"
                e.update(
                    objectId=ob["id"],
                    objectName=carried,
                    stateBefore=ob["state"],
                    controlBasis=why,
                    linkBasis=why,
                )
                ob.update(
                    location=e["target"],
                    phase="随行",
                    uncertainty=[why],
                    lastSegment=sid,
                )
                e["stateAfter"] = self.save(ob, e, why)
            else:
                e.pop("carriedObject", None)
        if k in ("body", "process") or (k == "unknown" and not name):
            return
        ob = None
        why = ""
        if k == "goal":
            ob = self.prior
            why = "承接上一操作的目标，未证明已实现"
            if ob and not (
                re.search(r"^(?:使(?:得)?|让|确保|保持)(?:其|它)", q)
                or any(
                    alias(
                        n, re.split(r"与|和|朝|向|处于|对齐", q.lstrip("使让确保"))[0]
                    )
                    for n in ob["names"]
                )
            ):
                ob = None
        else:
            ob, why = self.locate(name, hand, e)
        if not ob and name and not refers(name) and not why and k != "release":
            oid = f"obj-{len(self.objects) + 1:03d}"
            src = e["sourceLocation"]
            ob = dict(
                id=oid,
                names=[name],
                station=self.scope,
                holder="",
                hands=[],
                operator=e["actor"] or "操作者",
                location=src,
                lastConfirmedLocation=src,
                origin=src, target="", direction="", quantity="", remainingQuantity=None,
                packaged=True if PACKAGE.search(name) and "带" in name else None,
                extracted=False,
                gripped=None,
                placed=False,
                installed=False,
                released=False,
                interrupted=False,
                continuous=False,
                pending=False,
                phase="初始",
                uncertainty=[],
                seen=len(self.events),
                history=[],
                lastSegment=sid,
            )
            self.objects[oid] = ob
            self.pool.append(ob)
            self.save(ob, e, "原文首次出现")
            why = "原文首次出现"
        if not ob:
            if why or refers(name):
                e["unknownFields"].append(why or "指代未解析")
                e["evidenceStatus"] = "指代待核实"
            return
        e.update(objectId=ob["id"], stateBefore=ob["state"], controlBasis=why)
        if name and name not in ob["names"] and not refers(name) and name in q:
            ob["names"].append(name)
        e["objectName"] = min(ob["names"], key=len)
        if k != "goal":
            self.component(ob, e, e["objectName"])
            _quantity_state(ob, e)
            if e["origin"]:
                ob["origin"] = e["origin"]
            if e["target"]:
                ob["target"] = e["target"]
            if e.get("direction") and e["direction"] not in ("方向", "朝向"):
                ob["direction"] = e["direction"]
        if k == "goal":
            ob["intendedState"] = q
            e["stateAfter"] = self.save(ob, e, why)
            return
        if not name or refers(name):
            e["linkBasis"] = why
        keys = hands(hand)
        if k == "transfer" and e["target"] in ("左手", "右手"):
            keys = hands(e["target"])
        if k == "hold" and not re.search(r"握|拿着|手持|[左右]手持|持有", q):
            e["stateAfter"] = ob["state"]
            return
        if k in ("acquire", "hold", "transfer") or (k in MOVE and ob["hands"] and hand):
            if keys != ["未指明"] or not ob["hands"]:
                for other in self.pool:
                    if ob is other or keys == ["未指明"]:
                        continue
                    if set(other["hands"]) & set(keys):
                        other["hands"] = [h for h in other["hands"] if h not in keys]
                        if not other["hands"]:
                            other.update(
                                holder="", gripped=None, continuous=False, pending=False
                            )
                        other["uncertainty"] = ["同手接触新对象，先前释放状态待核对"]
                        self.save(other, e, "控制手变化")
                ob["hands"] = keys
            ob.update(
                holder=ob["operator"], gripped=True, released=False, uncertainty=[]
            )
            if k == "acquire":
                ob.update(
                    extracted=True,
                    pending=True,
                    interrupted=False,
                    installed=False,
                    placed=False,
                    continuous=True,
                )
                ob.update(location="")
        if k == "release":
            if (
                hand in ("左手", "右手")
                and ob["hands"]
                and not set(keys).intersection(ob["hands"])
            ):
                ob["uncertainty"] = ["释放手与前序持有手不一致，核实交接"]
            ob["hands"] = [
                h for h in ob["hands"] if hand and h not in keys and h != "未指明"
            ]
            if not ob["hands"]:
                ob.update(
                    holder="",
                    released=True,
                    gripped=False,
                    continuous=False,
                    pending=False,
                )
                if REST.fullmatch(q):
                    ob["uncertainty"] = ["放置后撤手，推断已解除控制，核实释放时点"]
                    why = ob["uncertainty"][0]
        if k in MOVE:
            if ob["gripped"] is not True:
                ob["uncertainty"] = ["缺少取得控制或持物证据"]
            if e["target"] and e["target"] in q:
                ob.update(location=e["target"])
                if FINAL.search(e["originalVerb"]):
                    ob.update(
                        placed=True,
                        pending=False,
                        lastConfirmedLocation=e["target"],
                        installed=bool(re.search("工装|治具|夹具", e["target"])),
                    )
            ob.update(continuous=not ob["released"], interrupted=False)
            if k == "assemble" and re.search("安装|装入|嵌入", e["originalVerb"]):
                ob["installed"] = True
        if SEPARATE.search(e["originalVerb"]) and PACKAGE.search(name):
            packed = [
                x
                for x in self.pool
                if x is not ob and x["hands"] and x["packaged"] is True
            ]
            if len(packed) == 1:
                packed[0].update(
                    packaged=False, uncertainty=["包装归属由同时持物和去除动作推断"]
                )
                self.save(packed[0], e, "唯一持有的带包装物料，另一手去除包装")
        phase = {
            "acquire": "取得",
            "hold": "持有",
            "transfer": "交接",
            "release": "部分松手" if ob["hands"] else "释放",
            "move": "移动",
            "orient": "调姿",
            "place": "放置",
            "inspect": "观察",
        }.get(k, "执行")
        if (
            k == "place"
            and re.search("放回|归还|归位", e["originalVerb"])
            and e["target"]
        ):
            phase = "已归位"
            ob["pending"] = False
        if (
            k in ("force", "assemble")
            and e["executionStatus"] == "完成"
            and re.search("拧紧|锁紧|固定|紧固", e["originalVerb"])
        ):
            ob["fixed"] = True
            phase = "已固定"
        if (
            k in ("place", "assemble")
            and e["executionStatus"] == "完成"
            and re.search("插入|接入|连接|插接", e["originalVerb"])
            and e["target"]
        ):
            phase = "已连接"
        ob.update(phase=phase, lastSegment=sid)
        e["stateAfter"] = self.save(ob, e, why + " · " + q[:72])
        if k not in ("inspect", "control", "force", "release"):
            self.prior = ob

    def linked(self, a):
        hits = []
        for sid, q in a["fragments"]:
            group = self.by_id.get(sid, ())
            raw = self.segments[sid]["text"]
            start = raw.find(q) if q and raw.count(q) == 1 else -1
            for e in group:
                phrase = e["quote"]
                if start >= 0:
                    x, y = e["evidenceSpan"]
                    if start >= y or start + len(q) <= x:
                        continue
                elif not (
                    phrase in q
                    or q in phrase
                    or (
                        e["originalVerb"]
                        and e["originalVerb"] in q
                        and e["originalVerb"] in phrase
                    )
                ):
                    continue
                if (
                    e["hand"] in ("左手", "右手")
                    and a["hand"] in ("左手", "右手")
                    and e["hand"] != a["hand"]
                    and e["actionConcept"] != "transfer"
                    and not re.search("递给|移交|交给|传给", q)
                ):
                    continue
                if (
                    e["originalVerb"]
                    and e["originalVerb"] not in q
                    and phrase not in q
                    and e["originalVerb"] not in a["verb"]
                ):
                    continue
                if e not in hits:
                    hits.append(e)
        return hits

    def snapshot(self, a):
        oid, before, after = self.refs(a)

        def part(ref):
            if not ref:
                return dict(objects={}, held={}, uncertainty=[], object="")
            o = self.states[ref]
            return dict(
                ref=ref,
                object=o["names"][0],
                held={h: o["names"][0] for h in o["hands"]},
                objects={oid: o},
                uncertainty=o["uncertainty"],
            )

        return oid, dict(before=part(before), after=part(after))

    def refs(self, a):
        hits = self.linked(a)
        family = a["actionFamily"]
        wanted = {
            "A": {"acquire"},
            "P": MOVE,
            "VA": {"inspect"},
            "Z": {"force", "deform", "tool"},
            "K": {"body"},
            "B": {"control"},
            "H": {"tool", "acquire"},
        }.get(family, set())
        main = [e for e in hits if e["objectId"] and e["actionConcept"] in wanted]
        if not main:
            main = [e for e in hits if e["objectId"] and e["standalone"]]
        if not main or family in ("K", "PROC"):
            return "", "", ""
        e = main[0]
        oid = e["objectId"]
        last = next((x for x in reversed(hits) if x["objectId"] == oid), e)
        return oid, e["stateBefore"], last["stateAfter"]
