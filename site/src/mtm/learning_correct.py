"""Check reviewed labels and reconstruct only grounded units through the existing UAS pipeline."""

import re
from dataclasses import dataclass

from .distribution import BULK, EACH, count_changes, material
from .engine import encode
from .fact_audit import COMPATIBLE
from .learning_align import (
    Alignment,
    literal_scopes,
    clean,
    coded,
    display_code,
    equals,
    equivalent,
    equivalent_standard,
    event_value,
    options,
    source_matches,
)
from .models import Action
from .pipeline import analyze_segments
from .policy import policy
from .review import phrase_family
from .roles import nominal_context, parse_clause
from .scope import state
from .semantic import _META, CONTROL, HAND, PRESS, _clauses, parse_local
from .semantic_facts import apply_facts


class Conflict(ValueError):
    """A contradiction. Mask only fields with independently separable evidence."""

    def __init__(self, message, fields=()):
        super().__init__(message)
        self.fields = tuple(fields)


def _say(msg):
    raise Conflict(msg)


def _roles(text):
    return [r for part in _clauses(text) for r in parse_clause(part) if r["originalVerb"]]


def _scope(link, segments):
    """Reconstruct from the question. A shortened quotation cannot remove a guard or measurement."""
    if not link["matched"] or not segments:
        return ""
    raw = "\n".join(s["text"] for s in segments.values())
    proof = clean(link["evidence"])
    if not proof or proof == clean(raw):
        return raw
    if len(segments) == 1:
        scopes = list(literal_scopes(raw))
        narrowed = [part for part in scopes if proof in clean(part)]
        if len(narrowed)==1 and len(scopes)>1:
            raw = narrowed[0]
        clauses = list(_clauses(raw))
        matches = [part for part in clauses if proof in clean(part)]
        if len(matches) == 1:
            i = clauses.index(matches[0])
            end = i + 1
            while end < len(clauses) and _META.match(clauses[end]):
                end += 1
            if all(_META.match(t) for t in clauses[:i]) and end == len(clauses):
                return raw
            return "，".join(clauses[i:end])
    # Never turn a cropped, multi-clause or edited citation into a fresh work instruction.
    if re.sub("[,。;]", "", proof) == re.sub("[,。;]", "", clean(raw)):
        return raw
    return ""


def _event_scope(claim, evidence, parts):
    quote = claim.get("quote", "")
    sid = claim.get("segmentId")
    if sid and sid not in parts:
        _say("事件引用的片段 ID 与原文证据不符")
    if quote and (
        clean(quote) not in clean(evidence) or (sid and clean(quote) not in clean(parts[sid]))
    ):
        _say("事件引文无法在原文中定位")
    text = evidence
    if sid and clean(parts[sid]) in clean(evidence):
        text = parts[sid]
    verb = claim.get("verb")
    if quote or verb:
        matching = [p for p in _clauses(text) if clean(quote or verb) in clean(p)]
        if len(matching) == 1:
            text = matching[0]
    return text


def _check_events(unit, evidence, parts, history):
    """Distinguish an unsupported claim from one contradicted by the quoted input."""
    claims = unit.get("events", [])
    grounded = bool(claims)
    seen = set()
    for e in claims:
        q = _event_scope(e, evidence, parts)
        v = e.get("verb", "")
        event = (e.get("segmentId"), q, v, e.get("object"), e.get("hand"))
        if event in seen and v and q.count(v) == 1 and evidence.count(q) == 1:
            _say("同一次原文操作被重复标为多个审核事件")
        seen.add(event)
        if unit["codes"] and state(q) in ("否定", "计划", "进行中", "条件") and len(claims) == 1:
            _say("审核事件未证实实际完成，不能独立计码")
        if v and v not in q:
            if not any(equivalent(v, r["originalVerb"]) for r in _roles(q)):
                _say("审核动词与原文证据不符")
            grounded = False
        elif v:
            pos = q.index(v)
            if q.count(v) != 1 or nominal_context(q, pos, pos + len(v)):
                grounded = False
        else:
            grounded = False
        hands = {x.replace("两手", "双手") for x in re.findall(HAND, q)}
        if hand := e.get("hand"):
            if hands and hand.replace("两手", "双手") not in hands:
                _say("审核手别与动作所在分句冲突")
            if not hands:
                grounded = False
        if e.get("completion") and state(q) != e["completion"]:
            if state(q) != "不确定":
                _say("审核完成状态与原文否定、计划或条件范围冲突")
            grounded = False
        for field, title in (
            ("object", "对象"),
            ("origin", "来源"),
            ("target", "目标"),
            ("tool", "工具"),
        ):
            value = e.get(field)
            if not value or clean(value) in clean(q):
                continue
            if field == "object" and any(clean(value) in clean(t) for t in (*history, evidence)):
                # A previous mention can support a reference, but only an independent
                # replay with an actual context edge can verify the patient below.
                continue
            slot = {
                "object": "object",
                "origin": "sourceLocation",
                "target": "targetLocation",
                "tool": "tool",
            }[field]
            if any(equivalent(value, role.get(slot)) for role in _roles(q)):
                continue
            if clean(value) not in clean(evidence) and not any(
                clean(value) in clean(t) for t in parts.values()
            ):
                _say("原文没有审核事件所称的" + title)
            # A possible cross-clause reference needs independent support before promotion.
            grounded = False
        obj = e.get("object", "")
        if e.get("quantity") is not None:
            n = material(q, obj)[0]
            if n is not None and n != e["quantity"]:
                _say("审核事件数量与原文物料数量冲突")
            if n is None:
                grounded = False
        if not (obj or e.get("tool") or e.get("actionConcept") == "body"):
            grounded = False
    return grounded


def _labels(unit):
    return {k: v for k, v in unit.get("parameters", {}).items() if v is not None}


def _check_card(unit, raw, rules, defaults):
    """Validate supplied facts *against* approved conditions. Never back-fill a missing role.

    This gate can reject a code even if it was the only annotation provided. The family
    of that code does not become a fact or an input to any correction.
    """
    sequences = options(unit)
    if not unit["codes"] and unit.get("acceptableAlternatives"):
        _say("等价方案缺少主参考序列")
    if any(code not in rules["编码"]["允许清单"] for seq in sequences for code in seq):
        _say("参考代码不在当前允许清单")
    status = unit.get("status")
    if sequences and status in ("已阻断", "否定", "不独立计码", "待核实", "默认候选", "条件候选"):
        _say("不可计码的单元包含参考代码")
    if any(unit.get(f) is not None and unit[f] < 0 for f in ("quantity", "frequency")):
        _say("参考数量或频率不得为负数")
    family = unit.get("actionFamily")
    params = _labels(unit)
    if family and family not in rules["句型"]:
        _say("参考类别不在正式工序卡内")
    if family and set(params) - set(policy(rules)["参数字段"].get(family, [])):
        raise Conflict("审核参数不适用于该动作类别", ("parameters", "parameterSources"))
    if raw and status == "否定" and state(raw) != "否定":
        _say("参考标为否定但未找到对应原文依据")
    if (
        sequences
        and state(raw) in ("计划", "否定", "条件", "进行中")
        and all(state(q) != "完成" for q in _clauses(raw))
    ):
        _say("原文并未证实执行，不能给出独立计码答案")

    table = {c["基础码"]: c for c in rules["编码"]["条件表"]}
    card = table[unit["codes"][0][:2]] if len(unit["codes"]) == 1 else None
    if card and family and family != card["类别"]:
        _say("参考类别与完整代码不一致")
    f = family or (card["类别"] if card else "")
    explicit = Action(actionFamily=f).facts()
    apply_facts(explicit, raw)
    # Counted pieces and operation cycles are independent. Only a uniquely
    # bound, explicitly individual act can turn pieces into a source count.
    if (explicit["quantity"] is None and unit.get("quantity") is not None
            and EACH.search(raw) and not BULK.search(raw) and not any(count_changes(raw))
            and state(raw) == "完成"):
        roles = _roles(raw)
        if (len(roles) == 1 and roles[0]["object"]
                and roles[0]["actionConcept"] in ("acquire", "place", "move")):
            count, _ = material(raw, roles[0]["object"])
            if count and count > 0 and count.is_integer():
                explicit["quantity"] = count
    for key in ("quantity", "frequency"):
        if unit.get(key) is not None and explicit[key] is not None and explicit[key] != unit[key]:
            raise Conflict("参考次数或频率与原文冲突", (key,))
    if not f:
        return
    if f == "PROC" and card:
        _say("设备过程不能作为独立基本工序")
    if (family or card) and raw and len(list(_clauses(raw))) == 1:
        roles = _roles(raw)
        if len(roles) == 1:
            concept = roles[0]["actionConcept"]
            allowed = COMPATIBLE.get(concept)
            # Require affirmative source evidence, never a prediction or its omissions.
            if (
                allowed
                and phrase_family(raw) & allowed
                and f not in allowed
                and (
                    family
                    or concept in ("body", "inspect", "process", "control")
                    or f in ("VA", "K")
                )
            ):
                _say("参考类别与原文明示的物理操作不相符")
    if set(params) - set(policy(rules)["参数字段"].get(f, [])):
        raise Conflict("审核参数不适用于该工序卡", ("parameters", "parameterSources"))
    if f == "B" and unit.get("quantity") not in (1, None):
        _say("B01 首次与后续执行须分开审核")
    observed = explicit["parameters"]
    explicit_fields = set(observed)
    if "距离cm" in observed:
        explicit_fields.add("距离档")
    if "重量kg" in observed:
        explicit_fields.add("重量档")
    explicit_fields.update(
        label
        for key, label in (("quantity", "数量"), ("frequency", "频率"))
        if explicit[key] is not None
    )
    if any(
        k in explicit_fields and v.startswith("默认")
        for k, v in unit.get("parameterSources", {}).items()
    ):
        raise Conflict("原文明确给出了影响因素，不能将其标为默认值", ("parameterSources",))
    if any(observed[k] != params[k] for k in params.keys() & observed.keys()):
        raise Conflict("审核影响因素与原文已给出的参数冲突", ("parameters", "parameterSources"))
    given = {**observed, **params}
    if given.get("类型") == "固定或松开" and ({"距离档", "距离cm"} & given.keys()):
        _say("固定或松开不采用距离分档")
    for value, band, group in (("距离cm", "距离档", "距离厘米"), ("重量kg", "重量档", "重量公斤")):
        if value in given:
            level = next(
                (b for _, high, b in rules["参数"][group] if 0 <= given[value] <= high), None
            )
            if level is None or given.get(band, level) != level:
                _say(f"{value}超出工序卡范围或与{band}冲突")
            given[band] = level
    if card:
        if (
            card["需距离后缀"]
            and "距离档" in given
            and str(given["距离档"]) != unit["codes"][0][2:]
        ):
            _say("参考代码的距离档与已给影响因素冲突")
        if any(
            given[k] != v
            for k, v in card["条件"].items()
            if k in given and not (k == "重量档" and given.get("难搬"))
        ):
            _say("参考代码与已给编码条件冲突")
    # A recorded zero is comparable, never a request for the engine's
    # implicit one. Do not create a formal operation from such a label.
    if unit.get("quantity") == 0 or unit.get("frequency") == 0:
        return
    if not params or f in ("PROC", "K", "Z", "VA") and not given.get("类型"):
        return
    # An explicit parameter set is checked with the real ZEN table. This is
    # validation only, not evidence for inserting these parameters into raw text.
    trial = encode(
        {
            "actionFamily": f,
            "parameters": given,
            "quantity": unit.get("quantity"),
            "frequency": unit.get("frequency"),
        },
        defaults,
        rules,
    )
    if not trial["code"] and not (f == "K" and unit.get("quantity") is None):
        reason = trial.get("reviewReason", "")
        if re.search("缺少|待核实|不足|尚未|未提供|不明确", reason):
            return
        _say(reason or "审核参数未通过工序卡校验")
    if card and not trial["assumptions"] and trial["code"] and [trial["code"]] not in sequences:
        _say("完整审核条件经 ZEN 推导的代码与答案不符")


def _canonical_input(unit, raw, grounded):
    """Replace only a reviewed, uniquely grounded predicate. Never substitute the answer text."""
    std = unit.get("standardDescription", "")
    if not std:
        return raw
    if state(std) != state(raw) and state(raw) != "不确定":
        _say("标准语句改变了原文动作的完成状态")
    raw_hands, given = set(re.findall(HAND, raw)), set(re.findall(HAND, std))
    if (
        raw_hands
        and given
        and not {s.replace("两手", "双手") for s in given}
        <= {s.replace("两手", "双手") for s in raw_hands}
    ):
        _say("标准语句的操作手与原文冲突")
    normalized = _roles(std)
    claims = unit.get("events", [])
    if len(claims) != 1 or len(normalized) != 1 or not grounded:
        return raw
    ev, role = claims[0], normalized[0]
    token, concept = ev["verb"], ev.get("actionConcept", "")
    if not concept or concept != role["actionConcept"] or raw.count(token) != 1:
        return raw
    family = unit.get("actionFamily")
    if family and concept in COMPATIBLE and family not in COMPATIBLE[concept]:
        _say("审核类别与明确物理行为不兼容")
    for key, name in (
        ("object", "object"),
        ("origin", "sourceLocation"),
        ("target", "targetLocation"),
        ("tool", "tool"),
    ):
        if role[name] and not equivalent(role[name], ev.get(key)) and role[name] not in raw:
            _say("标准语句增加了原文没有的对象或位置")
        if ev.get(key) and role[name] and not equivalent(ev[key], role[name]):
            _say("审核事件与标准语句的对象或位置不一致")
    if (
        not ev.get("object")
        or ev["object"] not in raw
        or not equivalent(role["object"], ev["object"])
    ):
        return raw
    if token in ev["object"] or ev["object"] in token:
        return raw
    actual = _roles(raw)
    if actual or (family and phrase_family(raw) and family not in phrase_family(raw)):
        return raw
    # Review provides an explicit physical concept and a standard predicate,
    # both bound to the same observed patient. All original parameters survive.
    return raw.replace(token, role["originalVerb"], 1)


def compact(row, source):
    keys = (
        "stepId",
        "standardDescription",
        "actionFamily",
        "code",
        "candidates",
        "quantity",
        "frequency",
        "outputState",
        "parameterSources",
        "ruleIds",
        "reviewReason",
        "parameters",
        "candidateCode",
        "finalCode",
        "eligible",
        "reviewLevel",
        "semanticActionIds",
        "parallelGroup",
    )
    return {**{k: row.get(k) for k in keys}, "source": source}


def _replayed_events(claims, actions, substituted):
    """A verified event must replay every supplied fact once, in source order."""
    remaining = [event for event in actions if event.get("originalVerb")]
    previous = -1
    for claim in claims:
        skip = {"verb", "quote"} if substituted else set()
        matches = [
            e
            for e in remaining
            if all(
                equals(k, event_value(e, k), v)
                for k, v in claim.items()
                if k not in skip and v not in ("", None)
            )
        ]
        if len(matches) != 1:
            return False
        event = matches[0]
        remaining.remove(event)
        if event["order"] < previous and claim.get("relation") != "同时":
            return False
        previous = event["order"]
    return True


@dataclass
class Revision:
    segment: dict
    raw: str
    revised: str
    grounded: bool
    expected: set


def prepare(unit, link, first, scoped, raw):
    """Reject conflicts before processing any corrections. A code cannot authorize an edit."""
    if link["conflict"]:
        _say(link["conflict"])
    if not raw or link["problem"]:
        return None
    claims = unit.get("events", [])
    status = unit.get("status")
    std = unit.get("standardDescription", "")
    family = unit.get("actionFamily")
    history = []
    for seg in first["segments"]:
        if seg["id"] in scoped:
            break
        history.append(seg["text"])
    grounded = _check_events(unit, raw, {k: x["text"] for k, x in scoped.items()}, history)
    fields = link["verifiedFields"]
    expected = {
        k
        for k in (
            "codes",
            "status",
            "events",
            "standardDescription",
            "actionFamily",
            "parameters",
            "parameterSources",
            "quantity",
            "frequency",
        )
        if unit.get(k) or (k in ("quantity", "frequency") and unit.get(k) == 0)
    }
    if (
        status in ("否定", "不独立计码")
        and state(raw) == "否定"
        and all(state(p) != "完成" for p in _clauses(raw))
    ):
        if grounded:
            return Revision(next(iter(scoped.values())), raw, raw, True, expected)
        fields.append("status")
        link["verified"] = expected.issubset(fields)
        return None
    if not (claims or std or family or status or unit.get("parameters")):
        # A code or citation alone cannot identify a semantic operation.
        return None
    if state(raw) != "完成" or link["method"] in ("唯一代码", "唯一代码序列"):
        return None
    if family == "B" and not re.search(CONTROL + "|控制件|调节件|操纵装置", raw):
        if re.search(PRESS, raw):
            _say("B01 没有操纵设备控制件的证据")
        return None
    if family == "H" and not re.search("放回|归位|归还|放还", raw):
        return None
    if (
        family == "Z"
        and re.search(CONTROL, raw)
        and re.search(PRESS, raw)
        and not re.search("后续|再次", raw)
    ):
        _say("B01 首次控制件操作不能直接判为执行周期")
    revised = _canonical_input(unit, raw, grounded)
    first_seg = next(iter(scoped.values()), None)
    if (
        first_seg is None
        or revised != raw
        and (len(scoped) != 1 or first_seg["text"].count(raw) != 1)
    ):
        return None
    return Revision(first_seg, raw, revised, grounded, expected)


def replay(first, plans, rules, defaults, profiles):
    """Preserve original control, ordering and simultaneity across all reviewed units.

    Only disjoint, grounded predicate edits are allowed. No model, session hints,
    reference codes, supplied quantities or answer parameters enter this pass.
    """
    if not any(plans.values()):
        return None
    patches = {}
    for plan in plans.values():
        if plan and plan.raw != plan.revised:
            start = plan.segment["text"].index(plan.raw)
            patches.setdefault(plan.segment["id"], []).append(
                (start, start + len(plan.raw), plan.revised)
            )
    parts = []
    for seg in first["segments"]:
        text, limit = seg["text"], len(seg["text"])
        for start, end, value in sorted(set(patches.get(seg["id"], [])), reverse=True):
            if end > limit:
                _say("多个审核改写覆盖同一原文范围，无法独立复算")
            text, limit = text[:start] + value + text[end:], start
        parts.append({**seg, "text": text})
    from . import document
    prepared = document.prepare(parts)
    result = analyze_segments(prepared.segments, rules, defaults, profiles=profiles)
    document.Projection(prepared).attach(result)
    result = document.external_result(result,parts)
    return Alignment(result, []), result["excluded"]


def verify(unit, link, plan, reconstructed, rules, total):
    """Bind the reviewed evidence to independently recomputed operations."""
    if not plan:
        return [] if link["verified"] else None
    replayed, excluded = reconstructed
    raw, revised, first_seg = plan.raw, plan.revised, plan.segment
    grounded, expected, fields = plan.grounded, plan.expected, link["verifiedFields"]
    claims, status = unit.get("events", []), unit.get("status")
    family, std = unit.get("actionFamily"), unit.get("standardDescription", "")
    probe = {**unit, "segmentIds": link["segmentIds"], "sourceEvidence": revised}
    if revised != raw:
        probe["events"] = []
    anchored = replayed.locate(probe, 0, total)
    if not anchored["matched"]:
        return None
    rows = [replayed.rows[i] for i in anchored["indices"]]
    events = replayed.related_events(anchored)
    found = [r for r in rows if coded(r)]
    omitted = any(
        x["segmentId"] in link["segmentIds"]
        and clean(x["quote"]) in clean(raw)
        and (status != "否定" or x.get("negated"))
        for x in excluded
    )
    if (
        status in ("否定", "不独立计码")
        and not found
        and (omitted or status == "不独立计码" and rows)
    ):
        fields.append("status")
        if grounded and _replayed_events(claims, events, False):
            fields.append("events")
        if family and rows and all(r["actionFamily"] == family for r in rows):
            fields.append("actionFamily")
        link["verified"] = expected.issubset(fields)
        return []
    if len(found) != 1:
        return None
    r = found[0]
    code = display_code(r)
    if not code or r.get("outputState") == "已阻断":
        return None
    if family and family != r["actionFamily"]:
        if phrase_family(raw) and family not in phrase_family(raw):
            _say("参考工序类别与原文明确的实际动作不相符")
        return None
    if family:
        fields.append("actionFamily")
    if std:
        if equivalent_standard(std, r["standardDescription"]):
            fields.append("standardDescription")
        else:
            # A different grammatical variant may be valid, but it cannot
            # certify an unobserved object or contradictory measurement.
            parsed = parse_local([{**first_seg, "text": std}], rules)
            if len(parsed) == 1 and parsed[0]["actionFamily"]:
                for k in ("object", "tool", "origin", "target"):
                    value = parsed[0][k]
                    if value and value not in raw and not equivalent(value, r["input"].get(k)):
                        _say("标准语句的对象、来源或目标无法由原文支持")
                if parsed[0]["actionFamily"] != r["actionFamily"] and not claims:
                    _say("标准语句与原文动作类别冲突")
            return None
    if grounded and _replayed_events(claims, events, revised != raw):
        fields.append("events")
    if status and (
        status == r["outputState"]
        or (
            status == "合并"
            and r["codingUnit"]["decision"] == "合并"
            or status == "独立"
            and r["codingUnit"]["decision"] != "合并"
            or status == "并行"
            and r["parallelGroup"]
            or status == "待核实"
            and not r.get("eligible")
            and r["outputState"] != "已确定"
        )
    ):
        fields.append("status")
    for key in ("quantity", "frequency"):
        if key in unit and r[key] == unit[key]:
            fields.append(key)
    if unit.get("parameters") and all(
        r["parameters"].get(k) == v for k, v in _labels(unit).items()
    ):
        fields.append("parameters")
    if unit.get("parameterSources") and all(
        source_matches(r["parameterSources"].get(k), v) for k, v in unit["parameterSources"].items()
    ):
        fields.append("parameterSources")
    if unit["codes"] and [code] in options(unit):
        fields.append("codes")
    elif len(unit["codes"]) == 1 and not any(
        str(v).startswith(("默认", "语义假设"))
        for k, v in r["parameterSources"].items()
        if k not in ("数量", "频率")
    ):
        link["replayReason"] = "本次语义复算未能推出参考代码"
    link["verified"] = bool(expected) and expected.issubset(fields)
    link["substitution"] = revised != raw
    link["replayedStep"] = r["stepId"]
    return [compact(r, "原文与审核语义 · ZEN")]
