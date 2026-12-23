"""Answer alignment uses immutable source evidence. Sequence scores do not imply alignment."""

import re
import unicodedata
from collections import Counter, defaultdict

from .lexicon import match
from .roles import parse_clause
from .scope import state
from .semantic import _clauses
from .semantic_facts import NUM, number


def clean(text):
    """Ignore formatting around a quotation, never quantities, negation or inner punctuation."""
    return (
        re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or "")).strip("。,;!?、").casefold()
    )


def source_matches(actual, reference):
    """Compare engine provenance with V1.0 labels without losing its detail."""
    if actual == reference:
        return True
    if not actual:
        return False
    aliases = {
        "原文": "原文明示",
        "原文分档": "原文明示",
        "人工": "人工确认",
        "人工分档": "人工确认",
        "默认": "默认参数",
        "工序卡": "专业规则",
        "原文共享": "上下文推断",
        "人工共享": "上下文推断",
        "已确认工站": "工站配置",
        "已确认物料": "物料配置",
        "已确认设备": "设备配置",
    }
    return all(aliases.get(item.split(" · ", 1)[0]) == reference for item in actual.split("、"))


def display_code(row):
    """A list of possibilities is not an answer sequence or an accepted formal code."""
    return row.get("finalCode") or row.get("code") or row.get("candidateCode") or ""


def coded(row):
    return row.get("actionFamily") != "PROC" and row.get("outputState") not in (
        "不独立计码",
        "已合并",
    )


def options(unit):
    return [unit["codes"], *unit.get("acceptableAlternatives", [])] if unit.get("codes") else []


def sequence_paths(units, codes):
    """Match a sequence of variable-length alternatives, without expanding their product.

    Keep only ranges shared by all successful parses. A tie cannot justify a
    field correction. A wrong sequence gets scored as such even without ranges.
    """
    ends = {0}
    steps = []
    for unit in units:
        pieces = options(unit) or [[]]
        if not any(pieces) and unit.get("status") not in ("否定", "不独立计码", "已阻断"):
            return None, {}
        paths = set()
        for start in ends:
            for part in pieces:
                end = start + len(part)
                if codes[start:end] == part:
                    paths.add((start, end))
        ends = {j for _, j in paths}
        steps.append(paths)
    if not any(options(unit) for unit in units):
        return None, {}
    if len(codes) not in ends:
        return False, {}
    ends = {len(codes)}
    spans = {}
    for i in reversed(range(len(steps))):
        paths = {(a, b) for a, b in steps[i] if b in ends}
        if len(paths) == 1:
            spans[i] = next(iter(paths))
        ends = {a for a, _ in paths}
    return True, spans


def equivalent(left, right):
    """Allow a *single* approved lexical sense, never any keyword overlap."""
    a, b = clean(left), clean(right)
    if a == b:
        return True
    if not a or not b:
        return False

    def aliases(word):
        return {
            h["id"]
            for h in match(word)
            if not h["requiresReview"] and h["start"] == 0 and h["end"] == len(word)
        }

    x, y = aliases(a), aliases(b)
    return len(x) == 1 and x == y


def equivalent_standard(left, right):
    """Compare the ordered predicate/role structure, protecting changed patients and goals."""
    if equivalent(left, right):
        return True
    if state(left) != state(right):
        return False

    def parse(t):
        return [e for part in _clauses(t) for e in parse_clause(part)]

    one, two = parse(left), parse(right)
    if not one or len(one) != len(two):
        return False

    # Preserve attributes outside the parser's role slots (e.g. result, direction, repetition).
    def rewrite(text, events):
        for event in events:
            verb = event["originalVerb"]
            if verb:
                text = text.replace(verb, "[" + event["actionConcept"] + "]", 1)
            source = event.get("sourceLocation")
            if source:
                text = re.sub(
                    re.escape(source) + r"[中里内](?=\[)",
                    lambda _, origin=source: origin,
                    text,
                    count=1,
                )
        return re.sub(r"[，。；、,;]|(?:然后|随后|并且|并|将|把)", "", clean(text))

    if len(one) >= 2 and len(one) == len(two):
        # An abbreviated standard may omit the source or inherited hand.
        # Preserve the patient, endpoint, direction, repeated counts and goals.
        def path(actions):
            person = patient = ""
            result = []
            for e in actions:
                person = e["hand"] or person
                obj = e["object"]
                if obj in ("", "其", "它", "该零件"):
                    obj = patient
                patient = obj or patient
                result.append((e["actionConcept"], patient, e["targetLocation"], e["tool"], person))
            return result

        p, q = path(one), path(two)
        if (
            p[0][0] in ("hold", "acquire")
            and p[-1][0] == "place"
            and all(t[0] in ("hold", "acquire", "move", "place") for t in p)
            and p[0][1]
            and p[-1][2]
            and all(a[:4] == b[:4] and (not a[4] or not b[4] or a[4] == b[4]) for a, b in zip(p, q))
            and all(
                not a["sourceLocation"]
                or not b["sourceLocation"]
                or equivalent(a["sourceLocation"], b["sourceLocation"])
                for a, b in zip(one, two)
            )
        ):
            attrs = r"[\d.]+|[一二三四五六七八九十]+[件次个]|反向|逆时针|顺时针|按压|锁定|对准|用力|精确|重复"
            if re.findall(attrs, left) == re.findall(attrs, right):
                return True
    for a, b in zip(one, two):
        concept = a["actionConcept"]
        if concept == "unknown" or concept != b["actionConcept"]:
            return False
        if concept not in ("acquire", "place", "inspect", "move") and not equivalent(
            a["originalVerb"], b["originalVerb"]
        ):
            return False
        if any(
            not equivalent(a[k], b[k])
            for k in ("hand", "object", "tool", "sourceLocation", "targetLocation")
        ):
            return False
    return rewrite(left, one) == rewrite(right, two)


def event_value(e, name):
    if name == "object" and e.get("contextEvidence") and e.get("objectName"):
        return e["objectName"]
    if name == "order":
        return e.get("order", -1) + 1
    if name == "quantity":
        value = e.get("quantity")
        if type(value) in (int, float):
            return value
        m = re.search(NUM, value or "")
        return number(m[0]) if m else None
    if name == "relation":
        if e.get("parallelGroup") or e.get("relation") == "并行执行":
            return "同时"
        if e.get("outputState") == "已合并" or (
            e.get("contextEvidence")
            and any(x.get("boundary") == "合并" for x in e.get("codingAudit", []))
        ):
            return "合并前项"
        return {
            "顺序执行": "独立",
            "独立动作": "独立",
            "伴随动作": "附带",
            "连续控制": "合并前项",
            "独立中断": "中断",
            "辅助保持": "附带",
        }.get(e.get("relation"), e.get("relation"))
    key = {
        "verb": "originalVerb",
        "completion": "executionStatus",
        "segmentId": "sourceSegmentId",
    }.get(name, name)
    return e.get(key, "")


def equals(key, actual, expected):
    if key == "hand":
        return (actual or "").replace("两手", "双手") == expected.replace("两手", "双手")
    if key in ("object", "target", "origin", "verb", "tool"):
        return equivalent(actual, expected)
    if key == "quote":
        a, b = clean(actual), clean(expected)
        return bool(b and a and b in a)
    return actual == expected


def event_match(claim, candidates):
    """Unique, evidence-weighted association, not n-th row versus n-th row."""
    hits = []
    for e in candidates:
        if claim.get("segmentId") and claim["segmentId"] != e.get("sourceSegmentId"):
            continue
        q = clean(claim.get("quote"))
        literal = clean(e.get("quote"))
        if q and (not literal or (q not in literal and literal not in q)):
            continue
        score = 6 if q and q == literal else 0
        for k, weight in (
            ("verb", 5),
            ("object", 4),
            ("actionConcept", 3),
            ("hand", 2),
            ("order", 1),
        ):
            if k in claim and equals(k, event_value(e, k), claim[k]):
                score += weight
        hits.append((score, e))
    best = max((s for s, _ in hits), default=-1)
    winners = [e for s, e in hits if s == best]
    return (winners[0] if len(winners) == 1 else None), len(winners) > 1


def literal_scopes(raw):
    """Recover literal atomic phrases independently of an old parser's omissions."""
    from .segmentation import split_segments
    children,edges = split_segments([{"id":"source","text":raw}])
    for s in children:
        edge = edges[s["id"]]
        a,b = edge["start"],edge["end"]
        yield raw[a:b]


def _overlap(x, y):
    return bool(x and y and (x in y or y in x))


class Alignment:
    """Bind units to source parts, then relate those parts to frozen row/event IDs."""

    def __init__(self, first, units):
        self.rows = first["rows"]
        self.events = first.get("semanticActions", [])
        self.segs = {s["id"]: s["text"] for s in first["segments"]}
        self.by_segment = defaultdict(set)
        self.fragments = []
        self.code_indices = []
        for i, r in enumerate(self.rows):
            if coded(r):
                self.code_indices.append(i)
            a = r.get("input", {})
            parts = [(sid, clean(t)) for sid, t in a.get("fragments", [])]
            if not parts:
                parts = [
                    (sid, clean(a.get("quote") or r.get("sourceText", "")))
                    for sid in a.get("segmentIds", [])
                ]
            self.fragments.append(parts)
            for sid in a.get("segmentIds", []):
                self.by_segment[sid].add(i)
            for sid, _ in parts:
                self.by_segment[sid].add(i)
        self.predicted = [display_code(self.rows[i]) for i in self.code_indices]
        self.sequence, _ = sequence_paths(units, self.predicted)
        self.shared = Counter(
            clean(u.get("sourceEvidence")) for u in units if u.get("sourceEvidence")
        )
        self.links = [self.locate(unit, i, len(units)) for i, unit in enumerate(units)]

    def locate(self, unit, index, total):
        """Resolve the source first. A missing prediction is a valid empty edge."""
        quote = unit.get("sourceEvidence", "")
        declared = unit.get("segmentIds", [])
        if not quote and not declared:
            claims = unit.get("events", [])
            declared = list(dict.fromkeys(e["segmentId"] for e in claims if e.get("segmentId")))
            quote = "\n".join(dict.fromkeys(e["quote"] for e in claims if e.get("quote")))
            if not quote and not declared and total == 1 and len(self.segs) == 1:
                # A single legacy case can compare codes without turning them into evidence.
                declared = list(self.segs)
            if not quote and not declared:
                return dict(
                    unitId=unit["unitId"],
                    indices=[],
                    evidence="",
                    method="未对齐",
                    segmentIds=[],
                    problem="请补充逐字证据或片段编号",
                    conflict="",
                    matched=False,
                    verified=False,
                    verifiedFields=[],
                    spans=[],
                )
        link = dict(
            unitId=unit["unitId"],
            indices=[],
            evidence=quote,
            method="原文位置与动作角色",
            segmentIds=[],
            problem="",
            conflict="",
            matched=False,
            verified=False,
            verifiedFields=[],
            spans=[],
        )
        parts = [(k, v) for k, v in self.segs.items() if not declared or k in declared]
        if declared and [k for k, _ in parts] != declared:
            link["conflict"] = "片段不存在、重复或顺序不符"
            return link
        if any(
            e.get("segmentId") and e["segmentId"] not in dict(parts) for e in unit.get("events", [])
        ):
            link["conflict"] = "审核事件引用了范围外片段"
            return link
        joined = "\n".join(t for _, t in parts)
        literal = quote or joined
        ranges, cursor = [], 0
        for line in [literal] if literal in joined else literal.splitlines():
            if not line.strip():
                continue
            pos = joined.find(line, cursor)
            if pos < 0:
                link["conflict"] = "审核证据无法在对应原文逐字定位"
                return link
            if joined.find(line, pos + 1) >= 0 and literal.count(line) == 1:
                link["problem"] = "引文重复，请标明片段编号或扩大引文范围"
            cursor = pos + len(line)
            ranges.append((pos, cursor))
        scoped, offset = {}, 0
        for sid, text in parts:
            for start, stop in ranges:
                a, b = max(start - offset, 0), min(stop - offset, len(text))
                if a < b:
                    scoped[sid] = text
                    link["spans"].append([sid, a, b])
            offset += len(text) + 1
        if not scoped:
            link["problem"] = "缺少可核实的原文"
        link.update(segmentIds=list(scoped), evidence=literal, originalEvidence=literal)
        if link["problem"]:
            return link
        standard = unit.get("standardDescription", "")

        # Identify independent clauses even when several labels quote the same sentence.
        def score(text):
            best = 0
            for clause in _clauses(standard):
                for role in parse_clause(clause):
                    points = sum(
                        w
                        for k, w in (
                            ("hand", 8),
                            ("object", 6),
                            ("tool", 5),
                            ("targetLocation", 4),
                            ("sourceLocation", 4),
                            ("originalVerb", 3),
                        )
                        if role.get(k) and role[k] in text
                    )
                    if role.get("actionConcept") not in ("unknown", None, "") and any(
                        x.get("actionConcept") == role["actionConcept"] for x in parse_clause(text)
                    ):
                        points += 3
                    best = max(best, points)
            return best

        if standard and unit.get("status") != "合并" and len(list(_clauses(standard))) == 1:
            weighted = [
                (score(t), sid, t)
                for sid, t in scoped.items()
                for group in literal_scopes(scoped[sid])
                for t in _clauses(group)
                if clean(t) and clean(t) in clean(literal)
            ]
            if len(weighted) > 1:
                value, sid, t = max(weighted)
                if value >= 5 and sum(n == value for n, *_ in weighted) == 1:
                    scoped = {sid: scoped[sid]}
                    link.update(evidence=t, segmentIds=[sid], method="共享证据 · 手别、目的与对象")
        pool = sorted({i for sid in scoped for i in self.by_segment[sid]})
        proof = clean(link["evidence"])
        linked = [
            i
            for i in pool
            if any(sid in scoped and _overlap(q, proof) for sid, q in self.fragments[i] if q)
        ]
        if not linked and len(pool) == 1 and len(list(_clauses(literal))) == 1:
            linked = [
                i
                for i in pool
                if not self.fragments[i]
                or any(not q for _, q in self.fragments[i])
                or score(self.rows[i].get("sourceText", "")) >= 6
            ]
        if len(linked) > 1 and self.shared[clean(quote)] > 1 and unit.get("status") != "合并":
            ranked = [(score(self.rows[i].get("standardDescription", "")), i) for i in linked]
            best = max(n for n, _ in ranked)
            if best >= 5 and sum(n == best for n, _ in ranked) == 1:
                linked = [i for n, i in ranked if n == best]
        link.update(
            indices=linked,
            matched=True,
            mapping="遗漏" if not linked else "多对一" if len(linked) > 1 else "一对一",
        )
        return link

    def related_events(self, link):
        ids = set(link["segmentIds"])
        by_row = {
            event for i in link["indices"] for event in self.rows[i].get("semanticActionIds", [])
        }
        return [
            e
            for e in self.events
            if e.get("actionId") in by_row
            or (
                (e.get("sourceSegmentId") in ids or ids.intersection(e.get("sourceSegmentIds",())))
                and _overlap(clean(e["quote"]), clean(link["evidence"]))
            )
        ]
