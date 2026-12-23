"""Evidence scope and physical consistency, independent of eligibility or a code."""

from collections import defaultdict
from typing import Literal
import re
from pydantic import model_validator
from .models_base import Record
from .grounding import predicate_spans
from .scope import REACH
from .semantic import CONTROL

# A physical transition can have several professional interpretations.
TRANSITIONS = {
    "approach": ("接近物体",),
    "acquire": ("获取控制",),
    "hold": ("保持控制",),
    "move": ("移动物体", "改变位置"),
    "orient": ("改变方向",),
    "place": ("移动物体", "改变位置"),
    "assemble": ("装入或插入", "改变连接"),
    "force": ("施加作用力",),
    "deform": ("改变形态",),
    "release": ("释放控制",),
    "control": ("操纵控制件",),
    "tool": ("使用工具",),
    "inspect": ("观察与检查",),
    "body": ("身体移动",),
    "transfer": ("控制交接",),
    "process": ("设备过程",),
}
COMPATIBLE = {
    "acquire": {"A", "H"},
    "move": {"P", "A", "H"},
    "orient": {"P", "Z", "A"},
    "place": {"P", "A", "H"},
    "assemble": {"P", "Z", "A", "H"},
    "tool": {"H", "Z", "P", "A"},
    "inspect": {"VA"},
    "body": {"K"},
    "control": {"B", "Z"},
    "process": {"PROC"},
    "force": {"Z", "P"},
    "deform": {"Z", "P"},
    "hold": set(),
    "release": set(),
}
EFFECTS = {
    "acquire": {"取得控制"},
    "hold": {"保持控制"},
    "transfer": {"交接"},
    "inspect": {"独立视觉判断"},
    "body": {"身体动作"},
    "process": {"设备过程"},
    "orient": {"改变姿态", "改变位置", "保持控制"},
    "move": {"改变位置", "保持控制"},
    "place": {"改变位置", "保持控制", "连接或固定"},
    "release": {"释放"},
    "force": {"改变形态", "连接或固定", "保持控制", "使用工具", "改变位置"},
    "deform": {"改变形态", "连接或固定", "保持控制", "使用工具"},
    "control": {"操纵控制件"},
}


class Anchor(Record):
    segmentId: str
    start: int
    end: int
    quote: str
    predicate: str
    source: Literal["原文", "AI", "上下文"]

    @model_validator(mode="after")
    def exact(self):
        if (
            not self.quote
            or self.end - self.start != len(self.quote)
            or self.start < 0
            or self.predicate not in self.quote
        ):
            raise ValueError("动作谓词或证据范围无效")
        return self


def physical(e):
    k, v, q = e["actionConcept"], e["originalVerb"], e["quote"]
    if e["executionStatus"] not in ("完成", "伴随") or k in ("goal", "result"):
        return []
    changes = list(TRANSITIONS.get(k, ()))
    if REACH.search(q) and k == "acquire":
        changes.insert(0, "接近物体")
    if k == "body" and e.get("carriedObject") and e.get("stateAfter"):
        changes.extend(["保持控制", "移动物体"])
    if k == "orient" and "位置" in q:
        changes = ["改变位置"]
    if k == "place" and "入" in v:
        changes.append("装入或插入")
    if (
        k in ("force", "tool", "deform", "assemble", "control")
        and e.get("tool")
        and e["tool"] in q
        and "使用工具" not in changes
    ):
        changes.append("使用工具")
    return changes


def anchor_events(items):
    """Split predicates, retaining a separate literal argument span for shared objects."""
    groups = defaultdict(list)
    for e in items:
        groups[e["sourceSegmentId"], tuple(e["evidenceSpan"])].append(e)
    for (sid, (lo, hi)), group in groups.items():
        raw = group[0]["sourceText"]
        spans = []
        cursor = lo
        for e in group:
            v = e["originalVerb"]
            p = raw.find(v, cursor, hi) if v else lo
            if p < 0:
                p = raw.find(v, lo, hi)
            if p < 0:
                continue
            spans.append((p, e))
            cursor = p + len(v)
        spans.sort(key=lambda pair: pair[0])
        for i, (pos, e) in enumerate(spans):
            v = e["originalVerb"]
            start = lo if not i else pos
            stop = spans[i + 1][0] if i + 1 < len(spans) else hi
            if i:
                prefix = raw[
                    spans[i - 1][0] + len(spans[i - 1][1]["originalVerb"]) : pos
                ]
                m = re.search(
                    r"(?:并且|并|且|再|后|随后|然后|接着)([^并且再后]*)$", prefix
                )
                if m:
                    start -= len(m[1])
            if stop < hi:
                tail = re.search(
                    r"(?:并且|并|且|再|后|随后|然后|接着)[^并且再后]*$",
                    raw[pos + len(v) : stop],
                )
                if tail:
                    stop = pos + len(v) + tail.start()
            stop = max(pos + len(v), stop)
            if not raw[start:stop]:
                continue
            e["actionEvidence"] = Anchor(
                segmentId=sid,
                start=start,
                end=stop,
                quote=raw[start:stop],
                predicate=v,
                source="原文",
            ).model_dump()
            e["predicateSpan"] = (pos, pos + len(v))
            e["physicalChanges"] = physical(e)
            e["contextEvidence"] = []
            obj = e["object"]
            if obj and obj not in raw[start:stop] and obj in raw[lo:hi]:
                p = raw.index(obj, lo, hi)
                e["contextEvidence"].append(
                    Anchor(
                        segmentId=sid,
                        start=p,
                        end=p + len(obj),
                        quote=obj,
                        predicate="",
                        source="上下文",
                    ).model_dump()
                )
    return items


def bind(u, events):
    """Ground by literal predicate and position, never by the proposed category."""
    q = u["quote"]
    if not events or not q:
        return []
    raw = events[0]["sourceText"]
    start = u.get("offset")
    if not isinstance(start, int) or not raw.startswith(q, start):
        if raw.count(q) != 1:
            return []
        start = raw.index(q)
    spans = predicate_spans(u)
    if not spans:
        return []
    hits = []
    for e in events:
        if not e.get("originalVerb") or not e.get("predicateSpan"):
            continue
        x, y = e["predicateSpan"]
        # For a whole complement, an interior lexical hit is not its head.
        if (
            u.get("modelVerb") in ("将", "把", "使", "使得", "令", "让")
            and u.get("goal") == u["verb"]
            and not any(start + i == x for i, _ in spans)
        ):
            continue
        if any(start + i < y and x < start + j for i, j in spans):
            hits.append(e)
    return hits


def check_batch(batch, units, index=None):
    """Address failures to the exact first-pass field. Lack of an MTM suggestion is legal."""
    from .ledger import Ledger

    index = index or Ledger(batch)
    problems = defaultdict(list)
    for seg in batch:
        sid = seg["id"]
        existing = [u for u in units if u["segmentId"] == sid]
        matched = set()

        def flag(field, why):
            problems[sid].append(dict(field=field, verb=v, quote=q, issue=why, index=i))

        for i, u in enumerate(existing):
            v, q = u["verb"], u["quote"]
            hits = bind(u, index.by_id[sid])
            if not hits:
                if not predicate_spans(u) or not q or q not in seg["text"]:
                    flag("verb", "谓词未定位到本段原文")
                continue
            for e in hits:
                matched.add(e["eventId"])
                k = e["actionConcept"]
                v = e["originalVerb"]
                q = e["actionEvidence"]["quote"]
                expected = e["executionStatus"]
                if expected != "伴随" and expected != u["completion"]:
                    flag("completion", "核对原文执行状态，应为" + expected)
                if expected != "完成" or len(hits) > 1:
                    continue
                effect = (u.get("motion") or {}).get("effect")
                if (
                    effect
                    and effect != "不明"
                    and k in EFFECTS
                    and effect not in EFFECTS[k]
                ):
                    flag(
                        "effect", "核对物理变化，" + v + "不能单凭当前证据推定" + effect
                    )
                if u["family"] and k in COMPATIBLE and u["family"] not in COMPATIBLE[k]:
                    flag("family", "专业建议与" + v + "的物理进入条件不符，可留空")
                if k == "body" and u["object"] and u["object"] == u["target"]:
                    flag("object", "目的地点不能充当被操作物")
                if (
                    u["target"]
                    and u["target"] == e["sourceLocation"]
                    and not e["targetLocation"]
                ):
                    flag("target", "来源不等于目的地")
                if k in ("hold", "release") and u["relation"] == "独立":
                    flag("relation", "单纯控制状态未证明有独立移放或执行")
                if k == "control" and u["family"] == "B" and not re.search(CONTROL, q):
                    flag("family", "操作控制件需有控制件证据")
        for e in index.by_id[sid]:
            if (
                e["eventId"] in matched
                or not e.get("actionEvidence")
                or not e["originalVerb"]
            ):
                continue
            if e["actionConcept"] in ("unknown", "result", "goal") or e[
                "executionStatus"
            ] not in ("完成", "否定", "条件", "进行中"):
                continue
            v, q, i = e["originalVerb"], e["actionEvidence"]["quote"], -1
            flag("event", "遗漏原文动作或状态，请补充事件，附带动作亦可不计时")
    return dict(problems)
