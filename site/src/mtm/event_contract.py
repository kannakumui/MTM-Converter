"""A segment key binds each proposal to its own source. Full and compact share Unit."""

import re
from pydantic import ValidationError, Field
from .models import Unit
from .models_base import Record, Completion, Relation, Family
from .motion import Effect, Brief, LABEL, Control
from .scope import state
from .roles import CLAUSE, nominal_context


class Event(Record):
    动作: str
    对象: str
    去向: str
    变化: Effect
    关系: Relation
    补充: str


class EmbeddedEvent(Record):
    动作: str
    对象: str
    变化: Effect
    关系: Relation
    数量: str = Field(default="", max_length=10)
    前项: str = ""
    目的: str = Field(default="", max_length=10)
    手: str = ""
    来源: str = ""
    去向: str = ""
    工具: str = ""
    核实: str = Field(default="", max_length=10)
    状态: Completion | None = None


class Detailed(Record):
    证据: str
    动作: str
    主体: str
    手: str
    对象: str
    工具: str
    来源: str
    去向: str
    变化: Effect
    状态: Completion
    控制前: Control
    控制后: Control
    指代: str
    前项: str
    次数: str
    方向: str
    目的: str
    关系: Relation
    工序: Family
    备选: Family
    核实: str


def schema(segments, small, tuples=False, *, embedded=False):
    item = (
        EmbeddedEvent if embedded else Event if small else Detailed
    ).model_json_schema()
    if embedded:
        # Omission delegates scope to the evidence. If present, require an enum.
        item["properties"]["状态"] = Detailed.model_json_schema()["properties"]["状态"]
    if small and tuples and not embedded:
        item = dict(
            type="array",
            prefixItems=list(item["properties"].values()),
            minItems=len(item["properties"]),
            maxItems=len(item["properties"]),
        )

    def obj(props):
        return dict(
            type="object",
            properties=props,
            required=list(props),
            additionalProperties=False,
        )

    slots = {
        f"s{i}": dict(type="array", items={"$ref": "#/$defs/event"})
        for i in range(1, len(segments) + 1)
    }
    return {**obj({"actions": obj(slots)}), "$defs": {"event": item}}


EXTRA = {
    "手",
    "工具",
    "主体",
    "来源",
    "指代",
    "前项",
    "状态",
    "次数",
    "方向",
    "目的",
    "核实",
}


def anchor_embedded(rec, q, notes, sid, slot=None):
    """Reconcile grammatical labels with spans, without inventing an action."""
    from .roles import predicates
    from .lexicon import match

    v, obj, goal = (rec[k].strip() for k in ("动作", "对象", "目的"))
    original = ""
    if rec["变化"] == "使用工具" and not (
        (slot and slot.get("_tool") and slot.get("_anchor",{}).get("动作")==v
         and (not rec["工具"] or rec["工具"]==slot["_tool"]))
        or (rec["工具"] and rec["工具"] in q)
        or any(h["primary"] and h["slot"] == "TOOL" for h in match(q))
    ):
        # The suggestion remains in original. Unsupported use is not a fact.
        rec["变化"] = "不明"
        notes.append(sid + " 工具使用缺少本句依据，未将其作为物理事实")
    if v in ("将", "把", "使", "使得", "令", "让"):
        if not (obj and len(goal) >= 2 and q.count(v + obj + goal) == 1):
            raise ValueError("语法标记不能单独证明出现动作")
        # A literal complement must immediately follow this very patient.
        # Use an independently identified head, otherwise preserve the full
        # span as an uncertain predicate, without guessing a word boundary.
        head = next(predicates(goal, match(goal)), None)
        original, v = v, goal[: head[1]] if head and head[0] == 0 else goal
        if q.count(v) != 1 or v in obj:
            raise ValueError("受事后谓语不能唯一对齐")
        notes.append(sid + " 模型只提取语法标记，按原文受事后的连续短语对齐")
    return v, original


def transition_verb(rec, raw, verb):
    """A model may gloss the effect. Recover a literal head only on unique evidence."""
    from .roles import parse_clause
    from .fact_audit import EFFECTS

    obj = rec["对象"].strip()
    if (
        not obj
        or raw.count(obj) != 1
        or not rec["变化"].startswith(verb)
        or len(verb) < 2
        or state(raw) != "完成"
        or rec.get("状态") not in (None, "完成")
        or len(list(CLAUSE.finditer(raw))) != 1
    ):
        return ""
    events = list(parse_clause(raw))
    if len(events) != 1:
        return ""
    e = events[0]
    head = e["originalVerb"]
    if (
        head.startswith(verb[0])
        and e["object"] == obj
        and rec["变化"] in EFFECTS.get(e["actionConcept"], ())
        and raw.count(head) == 1
    ):
        return head
    return ""


def decode(items, segments, small, *, embedded=False):
    record = EmbeddedEvent if embedded else Event if small else Detailed
    by_slot = {f"s{i}": s for i, s in enumerate(segments, 1)}
    rows, notes = [], []
    for slot in items.keys() - by_slot.keys():
        notes.append(f"忽略范围外片段 {slot[:24]}")
    for slot, seg in by_slot.items():
        sid, raw = seg["id"], seg["text"]
        group = items.get(slot)
        if not isinstance(group, list) or not group:
            notes.append(f"{sid} 没有模型事件")
            continue
        for idx, data in enumerate(group):
            try:
                if small and not embedded and isinstance(data, list):
                    data = dict(zip(record.model_fields, data, strict=True))
                if not small and isinstance(data, dict):
                    for k in ("工序", "备选"):
                        if k in data and str(data[k]) not in LABEL:
                            notes.append(f"{sid} 隔离无效类别建议")
                            data = {**data, k: ""}
                rec = record.model_validate(data, strict=True).model_dump()
                if embedded:
                    # Preserve the untouched event in the in-session proposal view.
                    # Placeholder strings are not facts, roles or tool references.
                    for field in ("对象", "手", "来源", "去向", "工具", "目的", "核实"):
                        value = rec[field].strip()
                        if (
                            value in {"无", "未知", "未提及", "不详", "N/A", "不明"}
                            and value not in raw
                        ):
                            rec[field] = ""
                if small and not embedded:
                    for tag in re.split("[|｜;；]", rec["补充"]):
                        key, _, value = tag.partition("=")
                        if key.strip() in EXTRA and value.strip():
                            rec[key.strip()] = value.strip()
                v = rec["动作"].strip()
                if not v or len(v) > 48:
                    raise ValueError("谓词缺失或过长")
                gloss = ""
                if embedded and v not in raw and (head := transition_verb(rec, raw, v)):
                    gloss, rec["动作"], v = v, head, head
                    notes.append(f"{sid} 模型概括「{gloss}」按唯一受事、状态变化对齐原文「{head}」")
                quote = rec.get("证据", "").strip()
                if quote and (v not in quote or quote not in raw):
                    notes.append(sid + " 引文不符，独立定位原文谓词")
                    quote = ""
                matches = [
                    m
                    for m in CLAUSE.finditer(raw)
                    if v in m[0] and (not quote or quote in m[0])
                ]
                if len(matches) > 1:
                    matches = [
                        m
                        for m in matches
                        if any(
                            t and t in m[0]
                            for t in (rec["对象"], rec["去向"], rec.get("工具"))
                        )
                    ]
                if len(matches) != 1:
                    raise ValueError("没有唯一原文分句")
                m = matches[0]
                q = m[0]
                model_verb = ""
                if embedded:
                    v, model_verb = anchor_embedded(rec, q, notes, sid, seg)
                found = [
                    x
                    for x in re.finditer(re.escape(v), q)
                    if not nominal_context(q, *x.span())
                ]
                if len(found) != 1:
                    raise ValueError("谓词为名词内部成分或位置不唯一")
                completion = rec.get("状态", state(q))
                if completion not in (
                    "否定",
                    "计划",
                    "条件",
                    "进行中",
                    "完成",
                    "不确定",
                ):
                    completion = state(q)
                # A suggestion cannot turn a non-executed statement into a fact.
                if state(q) != "完成":
                    completion = state(q)
                ref = rec.get("指代", "")
                obj = rec["对象"].strip()
                if obj and obj not in q and not ref:
                    ref = obj
                u = Brief(
                    段=sid,
                    证据=q,
                    手=rec.get("手", ""),
                    动作=v,
                    对象=obj,
                    去向=rec["去向"],
                    工具=rec.get("工具", ""),
                    状态=completion,
                    变化=rec["变化"],
                    目的=rec.get("目的", ""),
                    指代=ref,
                    关系=rec["关系"],
                    工序=LABEL[rec.get("工序", "")],
                    备选=LABEL[rec.get("备选", "")],
                    核实=rec.get("核实", ""),
                ).project()
                parent = rec.get("前项", "")
                ante = by_slot.get(parent, {}).get("id", "") if parent else ""
                count = rec.get("数量" if embedded else "次数", "")
                if embedded and count and count not in q:
                    notes.append(sid + " 数量未按原文摘录，回查本句计量短语")
                    count = ""
                u.update(
                    modelVerb=model_verb or gloss,
                    actor=rec.get("主体", ""),
                    origin=rec.get("来源", ""),
                    offset=m.start() + (seg.get("_base", 0) if embedded else 0),
                    known=count if count in q else "",
                )
                u["motion"].update(
                    quantity=count,
                    direction=rec.get("方向", ""),
                    antecedentId=ante,
                    controlBefore=rec.get("控制前", "不明"),
                    controlAfter=rec.get("控制后", "不明"),
                    linkBasis="指代或连续关系需按前序持物核实" if ref or ante else "",
                )
                rows.append(Unit.model_validate(u, strict=True).model_dump())
            except (ValidationError, ValueError) as error:
                msg = (
                    "字段不符合契约"
                    if isinstance(error, ValidationError)
                    else str(error)
                )
                notes.append(f"{sid} 第 {idx + 1} 个事件未纳入 · {msg}")
    return rows, notes
