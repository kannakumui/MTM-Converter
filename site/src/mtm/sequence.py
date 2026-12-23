"""Evidence-led object identity and per-hand state. Scoped to a contiguous operation group."""

from copy import deepcopy
import re


def identity(s):
    return s.get("station", ""), s.get("groupId", "") or "1"


def hands(value):
    if value in ("两手", "双手", "左右手"):
        return ["左手", "右手"]
    return [value] if value in ("左手", "右手") else ["未指明"]


GRIP = r"握持|持有|手持|握住|握着|扶握|拿着|扶住|(?<=[左右]手)持"
PRONOUN = re.compile(
    r"^(?:其|它|它们|之|该件|该物体|此物|(?:该|此|上述|前述|同一)(?:零件|工件|部件|物体|物料|件|组件))$"
)


def refers(s):
    return bool(PRONOUN.fullmatch(s or ""))


def tokens(s):
    return {s[i : i + 2] for i in range(len(s) - 1)}


def same_item(a, b):
    """Standalone use is conservative. Fuzzy names also need contextual corroboration."""
    return bool(a and b and a == b and not refers(a))


def resolve(context, name, hand, reference="", antecedent="", source="", acquire=False):
    """Use exact identity, or corroborate aliases by compatible hand, sequence and source."""
    objects = context.get("objects", {})
    if not objects or (not name and not reference):
        return None, ""
    named_hands = set(hands(hand)) - {"未指明"}
    pronoun = refers(name) or not name
    ranked = []
    for ob in objects.values():
        aliases = set(ob["names"])
        controls = set(ob["hands"])
        compatible = bool(named_hands & controls)
        mismatch = bool(named_hands and controls - {"未指明"} and not compatible)
        explicit_link = bool(antecedent and antecedent in (ob["id"], ob["lastSegment"]))
        exact = name in aliases
        claimed = reference in aliases if reference else False
        active = ob["continuous"] or ob["pending"] or bool(controls)
        recent = context["step"] - ob["seen"] <= 3
        if acquire and (ob["released"] or mismatch or not active):
            continue
        if pronoun:
            if (
                ob["released"]
                or (ob["uncertain"] and not compatible and not explicit_link)
                or not (
                    active or (recent and not ob["released"] and ob["phase"] != "不明")
                )
            ):
                continue
            if mismatch and not (explicit_link and claimed):
                continue
            # A suggested name alone must not decide between two simultaneously held parts.
            score = 5 * compatible + 2 * active + int(recent)
            if explicit_link and (compatible or source and source == ob["location"]):
                score += 2
            reason = (
                "指代与" + ("同手控制" if compatible else "唯一在操作对象") + "相符"
            )
        elif exact:
            score = 12 + 4 * compatible + 2 * active + int(recent) + int(explicit_link)
            if mismatch and not explicit_link:
                score -= 4
            reason = "原名一致" + ("，手别相符" if compatible else "")
        else:
            if not recent or mismatch or acquire or not active or ob["released"]:
                continue
            overlap = max((len(tokens(n) & tokens(name)) for n in aliases), default=0)
            # Never infer identity from a substring or an LLM link in isolation.
            head_match = any(
                len(name) >= 2 and len(n) >= 2 and name[-2:] == n[-2:] for n in aliases
            )
            compatible_name = any(
                len(tokens(name) & tokens(n)) / max(1, len(tokens(name) | tokens(n)))
                >= 0.6
                for n in aliases
            )
            if not (
                (
                    overlap
                    and (head_match or compatible_name)
                    and (compatible or claimed or source and source == ob["location"])
                )
                or (claimed and explicit_link and compatible)
            ):
                continue
            score = 3 * compatible + 2 * claimed + min(overlap, 3) + int(explicit_link)
            reason = (
                "名称变化，按近期持物、手别及"
                + ("模型指代" if claimed else "名称特征")
                + "暂时关联"
            )
        ranked.append((score, ob, reason))
    ranked.sort(key=lambda x: -x[0])
    if not ranked:
        return None, ""
    if len(ranked) > 1 and ranked[0][0] == ranked[1][0]:
        return None, "多件物体均可能匹配，请核实指代及手别"
    return ranked[0][1], ranked[0][2]


def effect_of(action):
    units = action.get("aiUnits", [])
    motion = (units[-1].get("motion") or {}) if units else {}
    return motion.get("effect", ""), motion


def control_event(u):
    motion = u.get("motion") or {}
    return bool(
        motion.get("effect") in ("保持控制", "释放", "交接")
        and (
            u["relation"] == "附带"
            or not u["family"]
            or u["verb"]
            in ("持", "握住", "持有", "手持", "握着", "扶住", "扶握", "松手", "松开手")
        )
    )


def observed(u, seg):
    """Construct a state-only observation. This never licenses a code."""
    q = u["quote"]
    raw = seg["text"]
    if q not in raw or not q.strip() or u["completion"] != "完成":
        return None
    from .scope import state

    if state(q) != "完成" or not u["verb"] or u["verb"] not in q:
        return None
    fields = {
        k: u[k] if u[k] and u[k] in q else ""
        for k in ("object", "target", "origin", "tool", "hand")
    }
    fields["hand"] = fields["hand"] or seg.get("hand", "")
    return {
        **seg,
        **fields,
        "aiUnits": [u],
        "fragments": [(seg["id"], q)],
        "segmentIds": [seg["id"]],
        "verb": u["verb"],
        "actionFamily": u["family"],
        "evidence": "explicit",
        "stateOnly": control_event(u),
    }


class Sequence:
    def __init__(self):
        self.key = None
        self.state = {}
        self._physical = None
        self._last_observed = {}

    def audit_copy(self):
        """A review can simulate changes without copying or modifying physical history."""
        preview = Sequence()
        preview.key = self.key
        preview.state = deepcopy(self.state)
        return preview

    def retain_physical(self, batch, units):
        """Commit grounded observations independently of any coding proposal.

        Use the same incremental custody ledger as the coding pipeline. Neither an
        invented completion, a family mismatch nor a failed model window controls
        the life of an object. Fill only absent roles from a unique local span.
        """
        from .ledger import Ledger
        from .roles import events
        from .semantic import HAND

        if not batch:
            return self
        if any(identity(s) != identity(batch[0]) for s in batch):
            for seg in batch:
                self.retain_physical([seg], units)
            return self
        self.enter(batch[0])
        if self._physical is None:
            self._physical = Ledger([])
        ledger = self._physical
        extracted = events(batch)
        for e in extracted:
            if e["executionStatus"] != "完成" or not e["originalVerb"]:
                continue
            q = e["quote"]
            valid = [
                u
                for u in units
                if u.get("segmentId") == e["sourceSegmentId"]
                and u.get("verb") == e["originalVerb"]
                and u.get("completion") == "完成"
                and u.get("quote")
                and u["quote"] in e["sourceText"]
                and u["verb"] in u["quote"]
                and (u["quote"] in q or q in u["quote"])
            ]
            if len(valid) != 1 or e["sourceText"].count(q) != 1:
                continue
            u = valid[0]
            # Do not convert a proposed location, body movement or release into
            # a new held part. A model role must also occupy the correct slot.
            obj = u.get("object", "")
            if (
                e["actionConcept"] in ("hold", "acquire", "orient", "move", "place")
                and not e["object"]
                and len(obj) >= 2
                and not re.fullmatch(HAND, obj)
                and obj not in (u.get("target"), u.get("origin"), e["targetLocation"])
                and (e["originalVerb"] + obj in q or "将" + obj in q or "把" + obj in q)
            ):
                e.update(
                    object=obj, linkBasis="模型补充对象，已核对原文角色，身份待核实"
                )
                e["provenance"]["object"] = "模型与原文"
            dest = u.get("target", "")
            if (
                not e["targetLocation"]
                and e["actionConcept"] in ("move", "place")
                and dest
                and dest != e["object"]
                and dest != e["sourceLocation"]
                and re.search(r"(?:至|到|入|进|于|在|回)" + re.escape(dest), q)
                and dest in q.partition(e["originalVerb"])[2]
            ):
                e["targetLocation"] = dest
                e["provenance"]["targetLocation"] = "模型与原文"
        prior = len(ledger.events)
        ledger.feed(batch, extracted)
        s = self.state
        s["step"] = len(ledger.events)
        active = [
            e for e in ledger.events[prior:] if e["executionStatus"] in ("完成", "伴随")
        ]
        observed = [e for e in active if e.get("objectId")]
        if observed:
            s["object"] = observed[-1]["objectName"]
            s["lastChange"] = observed[-1]["eventId"]
        for e in active:
            if e["objectId"]:
                self._last_observed[e["objectId"]] = e
            if e["objectId"] and e["actionConcept"] in (
                "hold",
                "acquire",
                "transfer",
                "release",
            ):
                ledger.objects[e["objectId"]]["controlEvidence"] = e["sourceEvidence"]
            s["recent"].append(
                dict(
                    ids=[e["sourceSegmentId"]],
                    verb=e["originalVerb"],
                    object=e["objectName"],
                    target=e["targetLocation"],
                    hand=e["hand"],
                    concept=e["actionConcept"],
                )
            )
            if e["tool"] and e["tool"] in e["quote"]:
                s["tool"] = (
                    e["tool"] if e["actionConcept"] not in ("release", "place") else ""
                )
        s["recent"] = s["recent"][-4:]
        s.update(objects={}, held={}, pending={}, locations={}, uncertainty=[])
        objects = sorted(ledger.pool, key=lambda x: -x["seen"])
        for ob in objects:
            if len(s["objects"]) >= 12 and not (ob["hands"] or ob["pending"]):
                continue
            keys = (
                "id",
                "names",
                "hands",
                "holder",
                "location",
                "lastConfirmedLocation",
                "released",
                "installed",
                "continuous",
                "pending",
                "interrupted",
                "phase",
                "basis",
                "uncertain",
                "seen",
                "lastSegment",
                "packaged",
                "intendedState",
                "placed",
            )
            record = {k: deepcopy(ob[k]) for k in keys if k in ob}
            name = min(record["names"], key=len)
            last = self._last_observed.get(ob["id"], ledger.events[ob["seen"] - 1])
            record["seen"] = last["order"] + 1
            record["evidence"] = last["sourceEvidence"]
            record["uncertain"] |= "待核实" in last["linkBasis"]
            if ob["placed"] and ob["hands"]:
                record["uncertain"] = True
                s["uncertainty"].append(name + "已放置，未见明确释放，持有待核实")
            record["controlEvidence"] = ob.get("controlEvidence")
            s["objects"][ob["id"]] = record
            if ob["location"]:
                s["locations"][name] = ob["location"]
            for h in ob["hands"]:
                # Uncertainty over packaging attribution does not revoke an explicit
                # grip. A possible release after placement remains unresolved.
                if not record["uncertain"] or (
                    ob.get("gripped") is True
                    and record["controlEvidence"]
                    and not ob["placed"]
                    and h in record["controlEvidence"]["quote"]
                    and "待核实" not in last["linkBasis"]
                ):
                    s["held"].setdefault(h, name)
            if ob["pending"] and not s["pending"]:
                s["pending"] = dict(
                    object=name,
                    hand=ob["hands"][0] if ob["hands"] else "",
                    ids=[ob["lastSegment"]],
                )
            s["uncertainty"].extend(ob["uncertainty"])
        s["interrupted"] = bool(ledger.prior and ledger.prior["interrupted"])
        return self

    def enter(self, s):
        key = identity(s)
        if self.key != key:
            self.key = key
            self._physical = None
            self._last_observed = {}
            self.state = dict(
                object="",
                held={},
                locations={},
                tool="",
                pending={},
                recent=[],
                interrupted=False,
                objects={},
                step=0,
                lastChange="",
                uncertainty=[],
            )
        return deepcopy(self.state)

    def interrupt(self, why):
        self.state.update(pending={}, interrupted=True, uncertainty=[why])
        for ob in self.state.get("objects", {}).values():
            ob.update(interrupted=True, continuous=False, pending=False, uncertain=True)

    def lead(self, a, by_id):
        self.enter(a)
        for u in a.get("contextUnits", []):
            seg = by_id.get(u["segmentId"])
            if not seg or identity(seg) != identity(a) or not control_event(u):
                raise ValueError("控制状态来自其他工序或缺少原文依据")
            pre = observed(u, seg)
            if not pre:
                raise ValueError("无法核对持物或释放证据")
            self.advance(pre)

    def advance(self, a):
        before = self.enter(a)
        s = self.state
        f = a["actionFamily"]
        effect, motion = effect_of(a)
        name = a["object"] or a["tool"]
        # Recover the original alias when assembly has already selected the canonical name.
        if a.get("observations"):
            seen_name = a["observations"][-1]["object"]
            if (
                seen_name
                and not refers(seen_name)
                and a.get("linkBasis", "").startswith("名称变化")
            ):
                name = seen_name
        verb = a["verb"]
        hand = a["hand"]
        sid = a["segmentIds"][-1] if a["segmentIds"] else "manual"
        q = "，".join(x[1] for x in a.get("fragments", [])) or a.get("sourceText", "")
        holder = a.get("stateOnly", False)
        s["step"] += 1
        s["lastChange"] = ""
        s["uncertainty"] = []
        # Proposals without aligned support never advance the state machine.
        if (
            any(u.get("reviewFlags") for u in a.get("aiUnits", []))
            or refers(name)
            and a.get("linkBasis")
            or a.get("evidence") not in ("explicit", "inferred")
            or (not f and not holder)
            or a.get("issue")
            or (
                a.get("aiUnits")
                and any(u["completion"] != "完成" for u in a["aiUnits"])
            )
        ):
            self.interrupt("证据或动作状态未核实，不更新对象")
            return dict(before=before, after=deepcopy(s))
        release = bool(
            re.search("松手|放开手|释放|松开(?:左手|右手|双手|手指)|离开已放", q)
        )
        grip = bool(re.search(GRIP, q)) or (holder and verb == "持" and verb in q)
        if holder and effect == "保持控制" and not grip:
            s["uncertainty"].append("持有建议缺少原文控制依据")
            return dict(before=before, after=deepcopy(s))
        if holder and effect == "释放" and not release:
            s["uncertainty"].append("模型建议释放，原文尚未证实")
            return dict(before=before, after=deepcopy(s))
        target = a["target"]
        if (
            target
            and re.search(r"(?:从|由)" + re.escape(target), q)
            and not re.search(r"(?:至|到|入|于|向|往|进)" + re.escape(target), q)
        ):
            a = {**a, "origin": target}
            target = ""
        if (
            not a.get("aiUnits")
            and "递给" in a.get("method", "")
            and re.search("递给|交给|传给|转交|交到|换到", q)
        ):
            effect = "交接"
        if effect == "交接":
            recipient = re.search(r"(?:递给|交给|传给|换到|交到|转交给)(左手|右手)", q)
            if recipient:
                hand = recipient[1]
            elif not re.search("接过|接手", q):
                s["uncertainty"].append("交接后控制手不明，保留原状态")
                return dict(before=before, after=deepcopy(s))
        if release and not name:
            held = {s["held"].get(h) for h in hands(hand)} - {None}
            if len(held) == 1:
                name = next(iter(held))
        ob, why = resolve(
            s,
            name,
            hand,
            motion.get("reference", ""),
            motion.get("antecedentId", ""),
            a["origin"],
            f == "A",
        )
        if ob is None and refers(name) and not why:
            why = "指代未解析，不转移控制权"
        if ob is None and why:
            s["uncertainty"].append(why)
        if (
            ob is None
            and name
            and not refers(name)
            and not why
            and f not in ("PROC", "K")
        ):
            oid = f"{sid}:{s['step']}"
            ob = dict(
                id=oid,
                names=[name],
                holder="",
                hands=[],
                location="",
                lastConfirmedLocation="",
                released=False,
                installed=False,
                continuous=False,
                pending=False,
                interrupted=False,
                phase="不明",
                basis="",
                uncertain=False,
                seen=s["step"],
                lastSegment=sid,
            )
            s["objects"][oid] = ob
            why = "本组首次识别该对象"
        if (not holder and f in ("VA", "PROC", "B", "Z", "H")) or motion.get(
            "interrupted"
        ):
            for prev in s["objects"].values():
                prev.update(interrupted=True, continuous=False, pending=False)
            s["pending"] = {}
            s["interrupted"] = True
        if ob:
            if name and not refers(name) and name not in ob["names"] and name in q:
                ob["names"] = (ob["names"] + [name])[-5:]
            name = ob["names"][0]
            if f not in ("B", "VA", "PROC"):
                s["object"] = name
            if a["origin"] and a["origin"] in q:
                ob["lastConfirmedLocation"] = a["origin"]
                ob["location"] = a["origin"]
            # A target can be a temporary stop. Only a positive release clears the grip.
            placed = bool(
                target and re.search("放置|放入|放到|放在|放至|放回|装入|装到|插入", q)
            )
            transfer = bool(
                effect == "交接" and re.search("递给|交给|传给|接过|换手|交接", q)
            )
            if target and target in q and f in ("A", "P"):
                ob["location"] = target
                if placed:
                    ob["lastConfirmedLocation"] = target
                s["locations"][name] = target
            if f in ("Z", "H", "VA", "B") and not holder:
                ob.update(phase="执行")
                if f == "VA" and ob["hands"]:
                    s["object"] = name
            if holder or f in ("A", "P") or release or transfer or grip and f == "Z":
                assumed = not (
                    f == "A" or grip or ob["hands"] or a.get("heldConfirmed")
                )
                if assumed:
                    s["uncertainty"].append("此前控制权待核实")
                if transfer:
                    ob["hands"] = []
                if release:
                    keep = (
                        []
                        if not hand
                        else [h for h in ob["hands"] if h not in hands(hand)]
                    )
                    ob["hands"] = keep
                elif (not assumed or holder) and (hand or not ob["hands"]):
                    for h in hands(hand):
                        for other in s["objects"].values():
                            if other is not ob and h in other["hands"]:
                                other["hands"].remove(h)
                                other.update(
                                    continuous=False,
                                    interrupted=True,
                                    pending=False,
                                    uncertain=True,
                                )
                                if not other["hands"]:
                                    other["holder"] = ""
                                s["uncertainty"].append(
                                    "同手切换对象，先前释放状态未知"
                                )
                        if h not in ob["hands"]:
                            ob["hands"].append(h)
                if "未指明" in ob["hands"] and len(ob["hands"]) > 1:
                    ob["hands"].remove("未指明")
                installation = placed and bool(re.search("工装|夹具|治具", target))
                phase = (
                    "释放"
                    if release
                    else "交接"
                    if transfer
                    else "装入工装"
                    if installation
                    else "最终放置"
                    if placed
                    else "持有"
                    if holder
                    else "临时定位"
                    if effect == "改变姿态"
                    else "移动"
                    if target or f == "P"
                    else "取得"
                )
                continuing = not (release or placed)
                pending = continuing and (f == "A" or ob["pending"])
                ob.update(
                    holder=(a.get("actor") or "操作者") if ob["hands"] else "",
                    phase=phase,
                    continuous=continuing,
                    interrupted=False,
                    released=release and not ob["hands"],
                    pending=pending,
                    installed=installation
                    or (ob["installed"] and not target and f != "A"),
                )
                if pending:
                    s["pending"] = dict(object=name, hand=hand, ids=a["segmentIds"])
                elif s["pending"].get("object") == name:
                    s["pending"] = {}
                s["interrupted"] = not continuing
            ob.update(
                seen=s["step"],
                lastSegment=sid,
                basis=why + " · " + q[:100],
                uncertain=bool(
                    s["uncertainty"] or "暂时" in why or a.get("evidence") == "inferred"
                ),
            )
            s["lastChange"] = ob["id"] + " " + why + " · " + ob["phase"]
        if f == "H" and re.search("放回|归位|归还|放还", q):
            s["tool"] = ""
        elif a["tool"] and a["tool"] in q:
            s["tool"] = a["tool"]
        s["held"] = {
            h: x["names"][0] for x in s["objects"].values() for h in x["hands"]
        }
        s["recent"] = (
            s["recent"]
            + [
                dict(
                    ids=a["segmentIds"],
                    family=f,
                    verb=verb,
                    object=name,
                    target=target,
                    hand=hand,
                )
            ]
        )[-4:]
        s["locations"] = dict(list(s["locations"].items())[-8:])
        # Bound snapshots even on long stations. Retain actively held objects.
        for key in sorted(s["objects"], key=lambda k: s["objects"][k]["seen"]):
            if len(s["objects"]) <= 12:
                break
            if not s["objects"][key]["hands"]:
                del s["objects"][key]
        return dict(before=before, after=deepcopy(s))


def complexity(s):
    t = s["text"].strip("。！？")
    links = len(
        re.findall(r"[，,；;。！？]|随后|然后|同时|再将|并将|接着|(?<!^)[左右]手", t)
    )
    return 1 + min(3, links) + len(t) // 80


def windows(segments, small=False):
    start = 0
    while start < len(segments):
        end = start + 1
        size = len(segments[start]["text"])
        cost = complexity(segments[start])
        while (
            end < len(segments)
            and identity(segments[end]) == identity(segments[start])
            and end - start < (32 if small else 48)
        ):
            next_cost = complexity(segments[end])
            size += len(segments[end]["text"])
            if cost + next_cost > (66 if small else 92) or size > (
                1500 if small else 3200
            ):
                break
            cost += next_cost
            end += 1
        future = (
            segments[end]["text"][:180]
            if end < len(segments)
            and identity(segments[end]) == identity(segments[start])
            else ""
        )
        yield segments[start:end], future
        start = end
