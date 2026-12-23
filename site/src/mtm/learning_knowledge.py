"""Evidence-scoped case memory and semantic knowledge admission.

The trusted input is a deterministic assessment of a frozen prediction and a
user-reviewed answer. A local model may nominate an explanation, never an
executable decision. Learning produces versioned changes, not mutations.
"""

import re
from typing import Literal
from unicodedata import normalize

from pydantic import Field

from . import lexicon
from .learning_apply import (
    GUARDS,
    LOCAL,
    applicable,
    continuity,
    cue,
    simple_verb,
    structure,
)
from .learning_index import KnowledgeIndex
from .models_base import Record
from .review import fingerprint
from .roles import CLAUSE, parse_clause, predicates
from .scope import state

__all__ = ("KnowledgeIndex", "derive", "family", "may_affect", "validate_item")
Origin = Literal["synthetic", "production"]


class Source(Record):
    batchId: str = Field(min_length=1, max_length=96)
    caseId: str = Field(min_length=1, max_length=32767)
    family: str = Field(min_length=1, max_length=96)
    scenarioGroup: str
    unitId: str = ""
    approval: str = ""
    proof: dict = Field(default_factory=dict)


class Counterexample(Source):
    sourceType: Origin
    evidence: str
    reason: str


class Knowledge(Record):
    id: str = Field(pattern=r"^K-[0-9a-f]{24}$")
    kind: Literal["case", "lexical", "role", "state", "boundary", "rule"]
    level: Literal["L1", "L2", "L3"]
    status: Literal["active", "candidate", "quarantine", "disabled"]
    ruleVersion: str
    ruleHash: str = Field(pattern=r"^[0-9a-f]{64}$")
    sourceType: Origin
    sources: list[Source] = Field(min_length=1)
    evidence: str = Field(min_length=1, max_length=320)
    scope: str
    exclude: str
    reason: str
    hint: str
    trigger: str
    concept: str
    station: str
    guard: str
    grounding: Literal["reviewed", "reference", "structural", "supported", "proposed"]
    polarity: Literal["positive", "corrected", "negative", "reference"]
    counterexamples: list[Counterexample]
    supportCount: int
    version: int = 0
    createdAt: int = 0
    updatedAt: int = 0
    impact: str = ""
    focus: str = ""
    disabledReason: str = ""


def family(question):
    """A conservative, answer- and overlay-independent split key.

    Suppress timing, punctuation, worker, part, count and station. Use ordinary
    verb roles for known clauses. For unknown clauses, retain the predicate
    stem/result form rather than the patient. Do not use the learned vocabulary:
    otherwise adding an alias could move a held-out item into the training set.
    """
    from .semantic import _META, ACTOR, HAND, _clauses

    texts = [s["text"] for s in question.get("segments", ())] or [question["sourceText"]]
    shape = []
    for raw in texts:
        text = normalize("NFKC", raw).casefold()
        for part in _clauses(text):
            if _META.match(part):
                continue
            clause = re.sub(r"\s+|\d+(?:\.\d+)?(?:cm|mm|kg|厘米|千克|毫米)?", "", part)
            if not clause:
                continue
            concepts = [cs[0] for i, j, cs in predicates(clause, [])]
            if not concepts:
                stem = re.sub(
                    rf"^(?:{ACTOR}|{HAND}|先|再|随后|然后|并|轻轻|用手|从.+?[中里内上])+",
                    "",
                    clause,
                )
                ending = re.search(r"[起出入进到开回闭下]", stem)
                concepts = ["结果" + ending[0] if ending else "未知" + stem[:2]]
            shape.extend((state(clause), k) for k in concepts)
    return "F-" + fingerprint(shape)[:24]


def _votes(sources):
    # Rewordings in one family or one scenario cannot supply two supports.
    families, groups = set(), set()
    count = 0
    for s in sources:
        f, group = s["family"], s["scenarioGroup"].strip().casefold()
        if f not in families and (not group or group not in groups):
            count += 1
        families.add(f)
        if group:
            groups.add(group)
    return count


def _safe_record(item):
    """Check untrusted data again at the boundary of the active index."""
    try:
        record = Knowledge.model_validate(item, strict=True)
    except (TypeError, ValueError):
        return False
    if record.status == "disabled" and record.supportCount == 0:
        return True
    if record.guard not in GUARDS or record.supportCount != _votes(item["sources"]):
        return False
    if record.trigger and (
        not simple_verb(record.trigger) or record.trigger not in record.evidence
    ):
        return False
    if record.concept and record.concept not in lexicon.ontology():
        return False
    if record.status != "active":
        return True
    if record.counterexamples or record.disabledReason or not record.trigger or not record.concept:
        return False
    scope, exclude = GUARDS[record.guard]
    if (
        record.hint != cue(item)
        or record.exclude != exclude
        or record.scope != ((record.station + " · " if record.station else "") + scope)
    ):
        return False
    if record.level == "L1":
        return (
            record.kind == "case"
            and record.guard in ("term", "negative")
            and record.grounding == "reviewed"
        )
    if any(s.unitId for s in record.sources) and record.supportCount < 2:
        return False
    if record.level != "L2" or record.guard in ("professional", "archive"):
        return False
    identity = record.trigger
    if record.guard in ("state", "continuity"):
        identity = continuity(record.evidence)
        if not identity or identity[0] != record.concept:
            return False
    if record.id != _key(
        record.ruleHash,
        record.sourceType,
        record.station,
        record.kind,
        record.guard,
        identity,
        record.concept,
        "",
    ):
        return False
    if record.guard in LOCAL:
        if record.kind != "lexical" or LOCAL[record.guard] != record.concept:
            return False
        proof = structure(record.evidence, record.trigger, record.guard)
        if not proof:
            return False
        if record.grounding == "structural":
            return proof[-1]
    elif record.grounding == "structural":
        return record.kind == "boundary" and record.guard == "continuity"
    elif record.kind != {
        "state": "state",
        "continuity": "boundary",
        "binding": "role",
        "tool": "role",
        "repeat": "role",
        "factors": "role",
        "negative": "state",
        "term": "lexical",
    }.get(record.guard):
        return False
    return record.grounding == "supported" and record.supportCount >= 2


def validate_item(item, rules, *, rule_hash=None):
    """Only trusted local records pass from here to the active index.

    Backup imports remain in a separate audit archive even if they validate.
    """
    return (
        isinstance(item, dict)
        and item.get("ruleVersion") == rules["版本"]
        and item.get("ruleHash") == (rule_hash or fingerprint(rules))
        and _safe_record(item)
    )


def permitted(item, source_type, stations):
    if item["station"] and stations != {item["station"]}:
        return False
    if item["sourceType"] == source_type:
        return True
    # This is a one-way transfer of a structural sense only. It is checked
    # again against the live sentence and cannot supply a historical value.
    return (
        item["sourceType"] == "synthetic"
        and source_type == "production"
        and item["level"] == "L2"
        and item["kind"] == "lexical"
        and item["grounding"] == "structural"
        and item["guard"] in LOCAL
        and not item["station"]
    )


def _stations(q):
    return {s.get("station") or q.get("station", "") for s in q.get("segments", ())} or {
        q.get("station", "")
    }


def may_affect(item, question):
    """Cheap pre-selection for targeted regressions and counterexamples."""
    if not item.get("trigger") or not permitted(item, question["sourceType"], _stations(question)):
        return False
    if item["guard"] in ("state", "continuity"):
        return any(applicable(item, s["text"]) for s in question.get("segments", ())) or applicable(
            item, question["sourceText"]
        )
    return item["trigger"] in question["sourceText"]


def _grounded(question, answer, judgement):
    """A label is useful for a semantic hypothesis only on its own aligned span."""
    aligned = {x["unitId"]: x for x in judgement.get("aligned", ())}
    raw = question["sourceText"]
    for unit in answer["expectedUnits"]:
        checks = aligned.get(unit["unitId"])
        if not checks or not checks.get("verified"):
            continue
        labels = set(checks.get("verifiedFields", ()))
        if "events" not in labels:
            continue
        for event in unit.get("events", ()):
            trigger = event.get("verb", "")
            concept = event.get("actionConcept", "")
            if not simple_verb(trigger) or concept not in lexicon.ontology():
                continue
            quote = event.get("quote") or unit.get("sourceEvidence") or checks.get("evidence", "")
            if not quote or raw.count(quote) != 1 or quote.count(trigger) != 1:
                continue
            clause = next((m[0] for m in CLAUSE.finditer(quote) if trigger in m[0]), "")
            if not clause or len(clause) > 192:
                continue
            if any(
                event.get(k) and event[k] not in clause
                for k in ("object", "hand", "origin", "target", "tool")
            ):
                continue
            completed = state(clause)
            if completed not in ("完成", "否定") or event.get("completion", completed) != completed:
                continue
            if completed == "否定" and unit.get("status") != "否定":
                continue
            if completed == "完成" and not event.get("object"):
                continue
            yield trigger, concept, clause, event, unit, labels


def _promotable(witness):
    """Require agreement of raw roles, reviewed labels and ordinary standard syntax."""
    word, concept, clause, event, unit, labels = witness
    guard = next((k for k, v in LOCAL.items() if v == concept), "")
    if (
        not guard
        or state(clause) != "完成"
        or unit.get("status") in ("待核实", "已阻断", "不独立计码", "否定", "并行")
        or not {"events", "standardDescription"} <= labels
        or not ({"actionFamily", "codes"} & labels)
        or unit.get("actionFamily")
        and unit["actionFamily"] not in lexicon.ontology()[concept]["families"]
    ):
        return None
    proof = structure(clause, word, guard)
    if not proof:
        return None
    _, _, obj, location, corroborated = proof
    field, role = (
        ("origin", "sourceLocation") if guard == "pickup" else ("target", "targetLocation")
    )
    if event.get("object") != obj or event.get(field) != location:
        return None
    standard = unit.get("standardDescription", "")
    recognized = [
        action
        for m in CLAUSE.finditer(standard)
        for action in parse_clause(m[0])
        if action["actionConcept"] == concept
        and action["object"] == obj
        and action[role] == location
        and action["originalVerb"] != word
    ]
    if len(recognized) != 1:
        return None
    if event.get("hand") and recognized[0]["hand"] and event["hand"] != recognized[0]["hand"]:
        return None
    return guard, corroborated and event.get("completion") == "完成"


def _key(*parts):
    return "K-" + fingerprint(parts)[:24]


def _path_witness(witness, raw):
    """Bind a multi-event hint to one contiguous, fully covered evidence span."""
    word, concept, _, event, unit, labels = witness
    span = unit.get("sourceEvidence") or raw
    events = unit.get("events", ())
    if (
        len(events) < 2
        or event is not events[0]
        or raw.count(span) != 1
        or not span
        or any(
            not e.get("verb")
            or span.count(e["verb"]) != 1
            or e.get("completion", "完成") != "完成"
            or e.get("relation") in ("同时", "中断", "拆分")
            for e in events
        )
    ):
        return None
    path = continuity(span)
    if not path or path != tuple(e.get("actionConcept") for e in events):
        return None
    return word, concept, span, event, unit, labels


def _proposed(proposal, witness):
    """Free text remains only in the case audit. Never accept arbitrary model prose."""
    word, concept, clause = witness[:3]
    if not isinstance(proposal, dict):
        return ""
    if (
        proposal.get("trigger") != word
        or proposal.get("concept") != concept
        or not isinstance(proposal.get("evidence"), str)
        or word not in proposal["evidence"]
        or (clause not in proposal["evidence"] and proposal["evidence"] not in clause)
        or not proposal.get("scope")
        or not proposal.get("exclude")
    ):
        return ""
    return proposal.get("kind", "")


def _issue(item, owner, question, reason):
    current = item.get("counterexamples", [])
    if any((r["batchId"], r["caseId"]) == (owner["batchId"], owner["caseId"]) for r in current):
        return item
    evidence = (
        "不同来源的已核实反例"
        if question["sourceType"] != item["sourceType"]
        else question["sourceText"][:192]
    )
    witness = dict(owner, sourceType=question["sourceType"], evidence=evidence, reason=reason)
    level = "L3" if item["level"] == "L2" else item["level"]
    return dict(
        item,
        status="quarantine",
        level=level,
        reason=reason,
        counterexamples=[*current, witness],
    )


def _admit(item, prior, owner, strong):
    """Idempotent evidence accumulation, including the inactive-state latch."""
    if prior and prior.get("disabledReason") != "来源已撤回":
        if prior["status"] in ("disabled", "quarantine"):
            return prior
        if owner in prior["sources"]:
            return prior
        if prior["level"] == "L1" and prior["status"] == "active" and item["status"] != "active":
            return prior
        sources = [*prior["sources"], owner]
        item["createdAt"] = prior.get("createdAt", prior.get("updatedAt", 0))
        item = dict(item, sources=sources, supportCount=_votes(sources))
        # Admission must not depend on the order of witnesses. Recheck a
        # prior strong clause rather than trusting a persisted Boolean alone.
        earlier = next(
            (
                s["proof"]["lexicalEvidence"]
                for s in prior["sources"]
                if s.get("proof", {}).get("strong")
                and s["proof"].get("lexicalEvidence")
                and item["guard"] in LOCAL
                and (
                    structure(s["proof"]["lexicalEvidence"], item["trigger"], item["guard"])
                    or [False]
                )[-1]
            ),
            None,
        )
        if earlier and not strong:
            strong = True
            item.update(evidence=earlier)
        if prior["grounding"] == "structural":
            item.update(
                grounding="structural",
                evidence=prior["evidence"],
                trigger=prior["trigger"],
            )
            strong = True
    if item["level"] == "L2":
        if strong and item["supportCount"] >= 2:
            item.update(
                status="active",
                grounding="structural",
                reason="原句、已审语义、规范语句和原词库角色一致",
            )
        elif item["supportCount"] >= 2:
            item.update(
                status="active",
                grounding="supported",
                reason="多个独立场景提供了相同的语义证据",
            )
        else:
            item.update(status="candidate", reason="仅有一个场景支持，暂不推广")
    return item


def _supervised(
    question, first, answer, judgement, rules, owner, old, related, rule_hash, proposal
):
    """Admit evidence at unit granularity. Cases are never executable instructions."""
    origin = question["sourceType"]
    changes = {}
    links = {l["unitId"]: l for l in judgement["aligned"]}
    units = {u["unitId"]: u for u in answer["expectedUnits"]}
    segments = {s["id"]: s for s in question["segments"]}
    for state_row in judgement["units"]:
        if not state_row["eligible"] or state_row["validity"] == "conflict":
            continue
        uid = state_row["unitId"]
        unit, link = units[uid], links[uid]
        raw = link.get("raw", link["evidence"])
        labels = set(link["verifiedFields"])
        verified = link["verified"]
        contexts = {
            segments[k].get("station") or question.get("station", "") for k in link["segmentIds"]
        }
        station = next(iter(contexts)) if len(contexts) == 1 else ""
        event = link.get("witness") or next(iter(unit.get("events", [])), {})
        word, concept = event.get("verb", ""), event.get("actionConcept", "")
        grounded = (
            len(contexts) == 1
            and "events" in labels
            and simple_verb(word)
            and concept in lexicon.ontology()
            and raw.count(word) == 1
            and len(raw) <= 320
        )
        if not grounded:
            word = concept = ""
        proof = dict(
            evidence=raw,
            originalError=state_row["error"] or "首次匹配",
            correctedInterpretation=link.get("revision", raw) if verified else raw,
            segmentIds=link["segmentIds"],
            fields={k: unit[k] for k in labels if k in unit},
            context=state_row["dependsOn"],
            event=event if grounded else {},
            replay=state_row["replay"],
        )
        ref = dict(owner, unitId=uid, approval=fingerprint(unit), proof=proof)
        polarity = "corrected" if state_row["firstCorrect"] is False else "positive"

        def issue(kind, guard, focus, *, strong=False, impact=""):
            level = "L1" if kind == "case" else "L3" if kind == "rule" else "L2"
            phrase = (event.get("quote") or raw)[:320] if guard in LOCAL else raw[:320]
            scope, exclude = GUARDS[guard]
            token, meaning = (word, concept) if guard != "archive" or grounded else ("", "")
            identity = continuity(phrase) if guard in ("state", "continuity") else token
            detail = re.sub(r"[\s，。；,.;]", "", normalize("NFKC", raw)) if level == "L1" else ""
            if level == "L1":
                detail += fingerprint([unit.get("status"), proof["fields"], focus])
            if level == "L3":
                detail = focus
            key = _key(rule_hash, origin, station, kind, guard, identity, meaning, detail)
            row = dict(
                id=key,
                kind=kind,
                guard=guard,
                level=level,
                sourceType=origin,
                sources=[ref],
                status="active" if level == "L1" and token and verified else "candidate",
                ruleVersion=rules["版本"],
                ruleHash=rule_hash,
                evidence=phrase,
                scope=(station + " · " if station else "") + scope,
                exclude=exclude,
                station=station,
                trigger=token,
                concept=meaning,
                reason=focus,
                focus=focus,
                impact=impact,
                grounding=("reviewed" if verified else "reference")
                if level == "L1"
                else "proposed",
                polarity="negative"
                if guard == "negative"
                else polarity
                if verified
                else "reference",
                supportCount=1,
                counterexamples=[],
            )
            row["hint"] = cue(row) or focus
            prior = changes.get(key) or old.get(key)
            if level == "L3" and not prior:
                previous = [
                    s
                    for k in related
                    if k["level"] == "L1"
                    and k["status"] in ("candidate", "active")
                    and k["station"] == station
                    and k["sourceType"] == origin
                    and k["ruleHash"] == rule_hash
                    for s in k["sources"]
                    if s.get("proof", {}).get("gap") == [token, meaning]
                    and s["proof"].get("replay") == "部分通过"
                ]
                if previous:
                    prior = dict(row, sources=previous, supportCount=_votes(previous))
            nxt = _admit(row, prior, ref, strong)
            if level == "L3" and nxt["status"] == "candidate":
                if nxt["supportCount"] < 2:
                    # Keep a single gap on its L1 record. No formal suggestion yet.
                    return
                nxt.update(reason="多场景存在相同复算缺口，请核对适用前提与排除条件")
            if nxt != prior and _safe_record(nxt):
                changes[key] = nxt

        proof["lexicalEvidence"] = event.get("quote") or raw
        denied = state(raw) == "否定"
        issue(
            "case",
            ("negative" if denied else "term") if grounded and verified else "archive",
            "审核案例 · " + ("核对相同语境" if grounded and verified else "仅存已核实字段"),
        )
        if not grounded or state_row["validity"] != "accepted" or state_row.get("maskedFields"):
            continue
        w = (
            word,
            concept,
            event.get("quote") or raw,
            event,
            dict(unit, standardDescription=link["predicateStandard"])
            if link.get("predicateStandard")
            else unit,
            labels,
        )
        nominated = _proposed(proposal, w)
        if verified and not denied and (mapping := _promotable(w)):
            guard, strong = mapping
            ref["proof"]["strong"] = strong
            issue("lexical", guard, "审核动词与动作概念", strong=strong)
        elif (
            verified and not denied and (state_row["stage"] == "语义提取" or nominated == "lexical")
        ):
            issue("lexical", "term", "核对词义、动作发生及错误阻断")
        if (
            verified
            and not denied
            and (
                state_row["stage"] in ("实体绑定", "参数")
                or nominated == "role"
                or event.get("tool")
                or unit.get("quantity", 1) > 1
            )
        ):
            issue("role", "binding", "核对受事、工具、重复次数及参数来源")
        if verified and denied:
            issue("state", "negative", "核对否定作用的范围和执行对象")
        if verified and not denied and event.get("tool"):
            issue("role", "tool", "工具作用与独立操作边界")
        if (
            verified
            and not denied
            and (unit.get("quantity", 1) > 1 or unit.get("frequency", 1) != 1)
        ):
            issue("role", "repeat", "区分操作次数、物料数与频率")
        if (
            verified
            and not denied
            and (
                state_row["stage"] == "参数"
                or any(str(x).startswith("默认") for x in unit.get("parameterSources", {}).values())
            )
        ):
            issue("role", "factors", "按原文区分明示与缺省影响因素")
        path = continuity(raw)
        if verified and path and path[0] == concept:
            if unit.get("status") == "合并" and "status" in labels:
                issue(
                    "boundary",
                    "continuity",
                    "同物控制与拆合边界",
                    strong=continuity(unit.get("standardDescription", "")) == path,
                )
            if (
                state_row["stage"] == "上下文"
                or re.search("其|它|该[件物]|上述", raw)
                or nominated == "state"
            ):
                issue("state", "state", "核对指代、顺序与连续持物")
        if (
            not verified
            and "standardDescription" in labels
            and unit["codes"]
            and "codes" not in labels
        ) or nominated == "rule":
            proof["gap"] = [word, concept]
            # Pool supporting cases without ever supplying a rule or a missing factor.
            issue(
                "rule",
                "professional",
                "复核同类物理行为的编码进入条件",
                impact="可能影响同类动作的编码覆盖，排除缺测及状态不明",
            )
        for item in tuple(related) + tuple(changes.values()):
            if item["status"] not in ("active", "candidate") or item["ruleHash"] != rule_hash:
                continue
            if item["sourceType"] != origin or item["station"] != station or item["level"] != "L2":
                continue
            other = (
                item["trigger"] == word
                and not denied
                and item["concept"] != concept
                and (item["guard"] not in LOCAL or applicable(item, raw))
            )
            split = (
                item["guard"] in ("state", "continuity")
                and unit.get("status") in ("独立", "并行")
                and applicable(item, raw)
            )
            if other or split:
                target = changes.get(item["id"], item)
                changes[item["id"]] = _issue(
                    target, ref, dict(question, sourceText=raw), "相同范围有不同审核结论，暂停应用"
                )
                for k, fresh in list(changes.items()):
                    if (
                        other
                        and fresh["level"] == "L2"
                        and fresh["trigger"] == word
                        and fresh["concept"] == concept
                    ):
                        changes[k] = dict(fresh, status="quarantine", reason="新旧词义相互冲突")
    return [k for k in changes.values() if _safe_record(k)]


def derive(
    question,
    first,
    answer,
    judgement,
    rules,
    *,
    batch_id,
    proposal=None,
    existing=(),
    related=None,
    rule_hash=None,
):
    """Return changed items for one atomic commit. Independent evaluations never teach."""
    cid = question.get("caseId")
    rule_hash = rule_hash or fingerprint(rules)
    if (
        not cid
        or not batch_id
        or not answer
        or answer.get("reviewedByUser") is not True
        or judgement.get("validation") not in ("verified", "reference")
        or any(part.get("caseId") != cid for part in (answer, first, judgement))
        or first.get("sourceText") != question.get("sourceText")
        or first.get("sourceType") != question.get("sourceType")
        or any(part.get("ruleVersion") != rules["版本"] for part in (answer, first))
        or first.get("ruleHash") != rule_hash
        or ((first.get("error") or first.get("fallback")) and not judgement.get("units"))
        or any(
            part.get("purpose") == "eval" or part.get("evaluation") is True
            for part in (question, first, judgement)
        )
    ):
        return []
    origin = question["sourceType"]
    stations = _stations(question)
    station = next(iter(stations)) if len(stations) == 1 else ""
    owner = {
        "batchId": batch_id,
        "caseId": cid,
        "family": family(question),
        "scenarioGroup": question.get("scenarioGroup", ""),
    }
    old = (
        existing
        if isinstance(existing, dict)
        else {item["id"]: item for item in existing if item["ruleHash"] == rule_hash}
    )
    if "units" in judgement:
        return _supervised(
            question,
            first,
            answer,
            judgement,
            rules,
            owner,
            old,
            list(related if related is not None else old.values()),
            rule_hash,
            proposal,
        )
    changes = {}
    verified = judgement["validation"] == "verified"
    witnesses = list(_grounded(question, answer, judgement)) if verified else []
    polarity = "corrected" if judgement.get("verdict") != "正确" else "positive"
    raw = question["sourceText"]

    def add(kind, guard, witness=None, *, strong=False, why="仅保存审核范围，不补推其他事实"):
        level = "L1" if kind == "case" else "L3" if kind == "rule" else "L2"
        word, concept, quote = witness[:3] if witness else ("", "", raw[:192])
        identity = continuity(quote) if guard in ("state", "continuity") else word
        key = _key(
            rule_hash,
            origin,
            station,
            kind,
            guard,
            identity,
            concept,
            re.sub(r"[\s，。；,.;]", "", normalize("NFKC", raw)) if level == "L1" else "",
        )
        scope, exclude = GUARDS[guard]
        row = {
            "id": key,
            "kind": kind,
            "guard": guard,
            "level": level,
            "sourceType": origin,
            "sources": [owner],
            "status": "active" if level == "L1" and witness else "candidate",
            "ruleVersion": rules["版本"],
            "ruleHash": rule_hash,
            "evidence": quote,
            "scope": (station + " · " if station else "") + scope,
            "exclude": exclude,
            "station": station,
            "trigger": word,
            "concept": concept,
            "reason": why,
            "grounding": ("reviewed" if verified else "reference") if level == "L1" else "proposed",
            "polarity": "negative"
            if guard == "negative"
            else polarity
            if verified
            else "reference",
            "supportCount": 1,
            "counterexamples": [],
        }
        row["hint"] = cue(row) or ("仅作专业复核记录" if level == "L3" else "保留审核依据")
        prior = changes.get(key) or old.get(key)
        next_row = _admit(row, prior, owner, strong)
        if next_row != prior:
            changes[key] = next_row

    observed = witnesses[0] if witnesses and len(stations) == 1 else None
    if observed:
        denied = state(observed[2]) == "否定"
        add(
            "case",
            "negative" if denied else "term",
            observed,
            why="已审核的错误对照，只用于核实相同语境"
            if polarity == "corrected"
            else "已审核的原文语义，仅作参考",
        )
    else:
        add("case", "archive")

    if len(stations) == 1:
        for w in witnesses:
            word, concept, clause, event, unit, labels = w
            if state(clause) != "完成":
                continue
            nominated = _proposed(proposal, w)
            if mapping := _promotable(w):
                guard, strong = mapping
                add("lexical", guard, w, strong=strong)
            elif nominated == "lexical":
                add("lexical", "term", w)
            if nominated == "rule":
                add("rule", "professional", w, why="涉及专业判定条件，需审核")
            elif nominated == "role" and event.get("object"):
                add("role", "binding", w)
            if evidence := _path_witness(w, raw):
                if nominated == "state" and any(e.get("relation") for e in unit["events"]):
                    add("state", "state", evidence)
                if "status" in labels and unit.get("status") == "合并":
                    standard = unit.get("standardDescription", "")
                    confirmed = "standardDescription" in labels and continuity(
                        standard
                    ) == continuity(evidence[2])
                    add("boundary", "continuity", evidence, strong=confirmed)

    # Do not learn a competing meaning over a valid, overlapping prior. An
    # unrelated code/parameter error must not erase a correct lexical sense.
    nearby = related if related is not None else old.values()
    for item in (*nearby, *tuple(changes.values())) if witnesses else ():
        if item["ruleHash"] != rule_hash:
            continue
        if item["status"] not in ("active", "candidate") or not may_affect(item, question):
            continue
        key = item["id"]
        current = changes.get(key, item)
        if item["guard"] in ("state", "continuity"):
            if any(
                "status" in labels and unit.get("status") in ("独立", "并行")
                for _, _, _, _, unit, labels in witnesses
            ):
                changes[key] = _issue(
                    current, owner, question, "已审拆合结论不同，暂停连续控制提示"
                )
            continue
        for word, concept, clause, event, unit, labels in witnesses:
            if word != item["trigger"] or state(clause) != "完成":
                continue
            if item["guard"] in LOCAL and not applicable(item, clause):
                continue
            contrary = item["concept"] != concept
            if contrary and item["guard"] not in ("negative", "professional"):
                changes[key] = _issue(
                    current, owner, question, "同一适用范围出现相反的审核证据，已隔离"
                )
                for k, candidate in list(changes.items()):
                    if (
                        candidate["trigger"] == word
                        and candidate["guard"] == item["guard"]
                        and candidate["concept"] != item["concept"]
                    ):
                        changes[k] = dict(
                            candidate,
                            status="quarantine",
                            reason="新旧词义在相同语境中冲突",
                        )
                break
    return [row for row in changes.values() if _safe_record(row)]
