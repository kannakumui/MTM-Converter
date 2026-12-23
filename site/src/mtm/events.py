"""Attribute overlapping source spans to actual actions rather than whole rows."""

import re
from .grounding import predicate_spans
from .sequence import refers


def aligned(u, raw):
    """Narrow a shared quote only when roles bind to the same independent clause."""
    q = u["quote"].strip()
    verb = u["verb"]
    anchors = [u[k] for k in ("object", "tool", "target", "hand") if u[k] and u[k] in q]
    if verb and anchors:
        clauses = re.split(r"[，,；;。！？]", q)
        candidates = [p for p in clauses if verb in p and all(value in p for value in anchors)]
        if len(clauses) > 1 and len(candidates) == 1 and len([c for c in clauses if c]) > 1:
            q = candidates[0]
    return q


def predicate_key(u):
    """A provider's action id, category or explanation does not establish independence."""
    spans = predicate_spans(u)
    base = u.get("offset") or 0

    def fact(k):
        return u[k] if u[k] and u[k] in u["quote"] else ""

    return (
        u["segmentId"],
        tuple((base + i, base + j) for i, j in spans),
        fact("hand"),
        fact("object"),
        fact("target"),
    )


def event_key(a):
    return tuple(predicate_key(u) for u in a.get("aiUnits", []))


def same_event(old, new):
    _, a, h, obj, target = predicate_key(old)
    _, b, k, other, t = predicate_key(new)
    if not a or not b:
        return old["quote"] == new["quote"] and old["verb"] == new["verb"]
    if not any(i < y and x < j for i, j in a for x, y in b):
        return False
    if h and k and h != k and obj and other and obj != other:
        return False
    if obj and other and obj != other and not (refers(obj) or refers(other)):
        # Two patients must be independently grounded, not alternate lengths of a name.
        if obj not in other and other not in obj:
            return False
    if target and t and target != t and target not in t and t not in target:
        return False
    return True
