"""An immutable source graph around the existing normalized worksheet.

Internal IDs belong to the parser. External IDs and code-point intervals belong
to the source. Neither generated commas nor UTF-16 selection offsets are evidence.
"""
import re
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass

from .inputs import read_segments
from .segmentation import join_lines, split_segments

REVISION = "source/1.12.1"
SEMANTICS = "event-scope/2.3.0"


@dataclass
class Document:
    segments: list
    sources: dict
    sheet: object = None


def _anchors(segments, text):
    if text is None:
        return [{} for _ in segments]
    cursor, line, out = 0, 1, []
    for s in segments:
        literal = s["text"]
        pos = text.find(literal, cursor)
        if pos < 0:
            # No fallback to unrelated occurrences. Local offsets still refer
            # to a verified protocol segment.
            out.append({})
            continue
        line += len(re.findall(r"\r\n?|\n", text[cursor:pos]))
        out.append(dict(start=pos, end=pos+len(literal), line=line))
        cursor = pos + len(literal)
        line += len(re.findall(r"\r\n?|\n", literal))
    return out


def _wrap(previous, s, path, gap):
    if any(s.get(k) != previous.get(k) for k in ("station","groupId","equipment","material")):
        return False
    if (s.get("stepId") and path != "bank") or s.get("timestamp"):
        return False
    if gap.strip() or len(re.findall(r"\r\n?|\n", gap)) > 1:
        return False
    return join_lines(previous["text"], s["text"])


def prepare(segments, *, raw=None, locations=None, path="study", cuts=None, prior=None):
    """Join only unfinished lines, leaving every external segment addressable."""
    locations = locations if locations else _anchors(segments, raw)
    originals, blocks, parts = [], [], {}
    for seg, loc in zip(segments, locations, strict=True):
        source = dict(seg, **loc)
        originals.append(source)
        gap = ""
        if len(originals)>1 and raw is not None and loc and "end" in originals[-2]:
            gap = raw[originals[-2]["end"]:loc["start"]]
        if blocks and _wrap(originals[-2], source, path, gap):
            block = blocks[-1]
            start = len(block["text"]) + 1
            block["text"] += "\n" + seg["text"]
        else:
            block = seg.copy()
            blocks.append(block)
            start = 0
            parts[block["id"]] = []
        parts[block["id"]].append(dict(id=seg["id"], start=start, end=start+len(seg["text"])))
    if cuts and not set(cuts) <= set(parts):
        raise ValueError("原文已变化，请重新选择断句位置。")

    # Reuse the last successful document's independent lexical segmentation.
    # Grouping, state and all dependent rows are still checked in source order.
    old = (prior or {}).get("sourceMap", {})
    old_blocks = {b["id"]: b for b in old.get("blocks", [])}
    old_children = defaultdict(list)
    for child in (prior or {}).get("segments", []):
        edge = old.get("spans", {}).get(child["id"])
        if edge:
            old_children[edge["parentId"]].append((child,edge))
    children, spans, reused = [], {}, 0
    used = {s["id"] for s in segments}
    for block in blocks:
        parent = block["id"]
        saved = old_children.get(parent)
        if (saved and old.get("revision")==REVISION and old.get("semanticRevision")==SEMANTICS and old_blocks.get(parent)==block
                and old.get("cuts", {}).get(parent)==(cuts or {}).get(parent)):
            batch = [s for s, _ in saved]
            edges = {s["id"]:e for s,e in saved}
            reused += len(batch)
        else:
            try:
                batch, edges = split_segments([block], cuts=cuts)
            except (TypeError, KeyError, RecursionError, IndexError, ValueError):
                if cuts and parent in cuts:
                    raise
                batch = [block.copy()]
                edges = {parent: dict(parentId=parent, start=0, end=len(block["text"]),
                                      reason="断句异常，按原文保留", ambiguous=True, map=None)}
        for child in batch:
            edge = edges[child["id"]]
            sid = child["id"]
            if sid != parent:
                while sid in used:
                    sid += "~"
                used.add(sid)
            if len(parts[parent])>1 and not edge["reason"].startswith(("手动调整","跨行续接")):
                edge = dict(edge,reason="跨行续接 · "+edge["reason"])
            spans[sid] = edge
            children.append(dict(child,id=sid))
    return Document(children, dict(revision=REVISION, semanticRevision=SEMANTICS, path=path,
        unit="unicode-codepoint", raw=raw, originals=originals, blocks=blocks, parts=parts,
        spans=spans, cuts=cuts or {}, reused=reused))


def read(request, prior=None):
    locations = []
    segments, sheet = read_segments(request.text, request.station, request.format, locations=locations)
    if sheet is not None:
        sources = restore_map(sheet)
        return Document([s.model_dump() for s in sheet.segments] if sources else [], sources, sheet)
    if request.inputPath=="scope":
        # Already normalized child segments. Keep their IDs and source identity,
        # even if the user deliberately combined two independent predicates.
        return Document(segments, {})
    return prepare(segments, raw=request.text if request.format=="text" else None,
                   locations=locations, path=request.inputPath or request.format,
                   cuts=request.cuts, prior=prior)


def restore_map(sheet):
    """Recreate offsets from a worksheet's verified inputs. Never trust imported spans."""
    stored = sheet._source_map or {}
    if not stored or stored.get("revision") != REVISION:
        return {}
    from .models import Segment, ConvertRequest
    try:
        segments = [s.model_dump() for s in sheet.segments]
        raw = stored.get("raw")
        path = stored.get("path")
        if path not in ("text", "bank", "json", "table"):
            return {}
        request = ConvertRequest(text=raw if raw is not None else "[]",
                                 inputPath=path, cuts=stored.get("cuts", {}))
        if raw is not None:
            if not segments or path not in ("text", "table"):
                return {}
            request.station = segments[0].get("station", "")
            current = read(request)
        else:
            if path not in ("bank","json"):
                return {}
            original = [Segment.model_validate({k:s[k] for k in Segment.model_fields if k in s}).model_dump()
                        for s in stored["originals"] if isinstance(s, dict)]
            if (len(original)!=len({s["id"] for s in original}) or
                    sum(len(s["text"]) for s in original)>200000):
                return {}
            current = prepare(original, path=path, cuts=request.cuts)
        return current.sources if current.segments == segments else {}
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        return {}


class Projection:
    """Map half-open child spans to one or more exact external slices."""

    def __init__(self, doc):
        self.sources = doc.sources
        self.segs = {s["id"]:s for s in doc.segments}
        self.external = {s["id"]:s for s in doc.sources["originals"]}
        self.ends = {sid:[p["end"] for p in ps] for sid,ps in doc.sources["parts"].items()}

    def project(self, sid, start=0, end=None):
        edge = self.sources["spans"].get(sid)
        if not edge:
            return []
        size = len(self.segs[sid]["text"])
        end = size if end is None else end
        if not 0 <= start < end <= size:
            return []
        offsets = edge["map"]
        a,b = (offsets[start], offsets[end]) if offsets else (edge["start"]+start,edge["start"]+end)
        parent = edge["parentId"]
        result = []
        pieces = self.sources["parts"][parent]
        for i in range(bisect_right(self.ends[parent],a),len(pieces)):
            p = pieces[i]
            if p["start"]>=b:
                break
            source = self.external[p["id"]]
            left,right = max(a,p["start"])-p["start"], min(b,p["end"])-p["start"]
            if right <= left:
                continue
            literal = source["text"][left:right]
            # The next token's boundary can include a trailing pause.
            if not literal.strip():
                continue
            left += len(literal)-len(literal.lstrip())
            right -= len(literal)-len(literal.rstrip())
            item = dict(segmentId=p["id"], start=left, end=right, quote=source["text"][left:right])
            if "start" in source:
                item.update(absoluteStart=source["start"]+left,absoluteEnd=source["start"]+right,
                            line=source["line"])
            result.append(item)
        return result

    def quote(self, pieces):
        raw = self.sources.get("raw")
        if raw is not None and pieces and all("absoluteStart" in p for p in pieces):
            left, right = pieces[0]["absoluteStart"], pieces[-1]["absoluteEnd"]
            if not any(raw[a["absoluteEnd"]:b["absoluteStart"]].strip(" \t\r\n，；,、。;")
                       for a,b in zip(pieces,pieces[1:])):
                return raw[left:right]
        return "\n".join(p["quote"] for p in pieces)

    def attach(self, result):
        result["sourceMap"] = self.sources
        for e in result["semanticActions"]:
            e["originalEvidence"] = self.project(e["sourceSegmentId"], *e["evidenceSpan"])
        for e in result["excluded"]:
            e["originalEvidence"] = self.project(e["segmentId"],e["start"],e["end"])
        for row in result["rows"]:
            a = row["input"]
            # Use the audited occurrence when a predicate repeats in one fragment.
            proof = row.get("trace", {}).get("events", [])
            originals = []
            for item in proof:
                if {"segmentId","start","end"} <= item.keys():
                    originals.extend(self.project(item["segmentId"],item["start"],item["end"]))
            if not originals:
                for sid in a["segmentIds"]:
                    originals.extend(self.project(sid))
            if originals:
                row["originalEvidence"] = originals
                row["sourceText"] = self.quote(originals)
        return result


def external_result(result, originals):
    """Evidence for supervision uses the question's original IDs, never parser IDs."""
    if not result.get("sourceMap"):
        return result
    projection = Projection(Document(result["segments"],result["sourceMap"]))
    rows, events, excluded = [], [], []
    for r in result["rows"]:
        a = r["input"]
        parts = r.get("originalEvidence", [])
        fragments = [(p["segmentId"],p["quote"]) for p in parts]
        if not fragments:
            fragments = [(p["segmentId"],p["quote"]) for sid in a["segmentIds"]
                         for p in projection.project(sid)]
        ids = list(dict.fromkeys(k for k,_ in fragments))
        data = dict(a,segmentIds=ids,fragments=fragments,sourceText=r["sourceText"])
        if data.get("quote"):
            data["quote"] = r["sourceText"]
        rows.append(dict(r,input=data))
    for event in result["semanticActions"]:
        pieces = event.get("originalEvidence", [])
        if not pieces:
            continue
        p = pieces[0]
        events.append(dict(event, sourceSegmentId=p["segmentId"],
            sourceSegmentIds=list(dict.fromkeys(x["segmentId"] for x in pieces)),
            quote=projection.quote(pieces), evidenceSpan=[p["start"],p["end"]],sourceEvidence=p))
    for e in result["excluded"]:
        for p in e.get("originalEvidence", []):
            excluded.append({**e,**p})
    return dict(result, segments=originals, rows=rows, semanticActions=events, excluded=excluded)


def summarize(result, diagnostics):
    """Compact in-memory counters. No source text, labels or model content."""
    doc = result.get("sourceMap", {})
    rows, events = result["rows"], result["semanticActions"]
    pending = sum(not r["eligible"] and r["actionFamily"]!="PROC" for r in rows)
    candidates = sum(not r["eligible"] and bool(r.get("code") or r.get("candidates")) for r in rows)
    unresolved = set(result.get("unmapped", ()))
    event_ids = {e["sourceSegmentId"] for e in events}
    covered = {sid for r in rows for sid in r["input"]["segmentIds"]}
    excluded = result["excluded"]
    excluded_ids = {e["segmentId"] for e in excluded}
    accounted = event_ids | covered | excluded_ids
    unparsed = [s["id"] for s in result["segments"] if s["id"] not in accounted]
    missing = list(dict.fromkeys([*unparsed,
        *(e["sourceSegmentId"] for e in events if e["actionId"] in unresolved)]))
    if not rows:
        missing.extend(e["sourceSegmentId"] for e in events
            if e["sourceSegmentId"] not in missing and e.get("standalone", True)
            and e["executionStatus"] in ("完成","不确定") and e["actionConcept"] not in ("hold","release","transfer","process","goal","result"))
    legitimate = bool(excluded) and all(e["completion"] in ("否定","条件","计划","进行中","伴随","已观察")
                                      for e in excluded) and not missing and not rows
    reason = ("仍有未解析范围" if missing else "没有独立计码行为" if not rows and not legitimate
        else "全部动作均明确未执行" if legitimate and all(e["negated"] for e in excluded)
        else "仅有条件、未执行或附带行为" if legitimate else "")
    diagnostics["input"] = dict(path=doc.get("path","worksheet"),
        revision=REVISION, sourceCount=len(doc.get("originals",result["segments"])),
        fragments=len(result["segments"]), reusedFragments=doc.get("reused",0),
        events=len(events), recovered=sum(bool(e.get("locallyRecovered")) for e in events),
        units=len(rows), formal=sum(bool(r["finalCode"]) for r in rows),
        candidates=candidates, pending=pending, excluded=len(excluded), unresolvedIds=missing,
        legitimateEmpty=legitimate, reason=reason, cache="fresh")


def cacheable(result):
    d = result["diagnostics"]
    info = d.get("input",{})
    return bool(d.get("success") and (result["rows"] or info.get("legitimateEmpty"))
        and not info.get("unresolvedIds") and not result.get("timing",{}).get("incomplete")
        and not any(d.get(k) for k in ("failedIds","pendingIds","fallback","partialFallback","cancelled","omissions"))
        and all(b.get("success") and not b.get("unresolved") and not b.get("invalidIds")
                and not b.get("truncated") and (not b.get("review") or b["review"]["success"])
                for b in d.get("batches",())))



def extract(segments, memo):
    """Keep raw, pre-ledger events separate from the mutable evidence graph.

    Never reuse a learned interpretation with a different retrieval session.
    Leave one preceding fragment available to absorb a change at a boundary.
    """
    from copy import deepcopy
    from .roles import events
    from .progress import stage
    memory = memo["memory"]
    prefix = []
    key = None
    start = 0
    if not memo["learning"] and memory:
        for old,new in zip(memory["segments"],segments):
            if old != new:
                break
            start += 1
        start = max(0,start-1)
        if start:
            previous = segments[start-1]
            key = (previous.get("station"),previous.get("groupId"))
            ids = {s["id"] for s in segments[:start]}
            prefix = deepcopy([e for e in memory["events"] if e["sourceSegmentId"] in ids])
            # An empty last segment has no state with which to resume.
            if not prefix or prefix[-1]["sourceSegmentId"]!=previous["id"]:
                start, prefix, key = 0, [], None
    memo["reusedEvents"] = len(prefix)
    with stage("events"):
        raw = events(segments[start:],prefix,prefix_key=key)
    if not memo["learning"] and len(raw)<=1200:
        memo["saved"] = dict(segments=segments,events=deepcopy(raw))
    return raw


def focus(local, prepared, criteria):
    """An AI route is a request to resolve a specific uncertainty, not to fill defaults."""
    events, rows = defaultdict(list),defaultdict(list)
    for e in local["semanticActions"]:
        events[e["sourceSegmentId"]].append(e)
    for r in local["rows"]:
        for sid in r["input"]["segmentIds"]:
            rows[sid].append(r)
    omitted = set(local.get("unmapped",()))
    for s in prepared.segments:
        sid = s["id"]
        batch = events[sid]
        active = [e for e in batch if e["executionStatus"] in ("完成","不确定","条件")]
        edge = prepared.sources.get("spans",{}).get(sid,{"ambiguous":False})
        detail = local["routeDetails"][sid]
        if batch and not active and not rows[sid]:
            reason = "有明确的非执行或附带证据"
        elif not batch or any(e["actionId"] in omitted for e in batch):
            criteria[sid] = "缺少可靠的动作证据或计码去向"
            continue
        elif not rows[sid] or any(e["executionStatus"]!="完成" or
                    e["actionConcept"]=="unknown" for e in active):
            if edge["ambiguous"] or any(e.get("standalone",True) for e in active):
                criteria.setdefault(sid,"执行条件或操作目的待判定")
            continue
        elif detail["level"]<3:
            continue
        elif any(e.get("parallelGroup") or e.get("tool") or e.get("force") and e["actionConcept"]!="control"
                or e.get("condition") or e.get("componentLink") for e in active):
            continue
        elif len(rows[sid])!=1:
            continue
        else:
            row = rows[sid][0]
            a = row["input"]
            if (not row["code"] or a["evidence"]!="explicit" or row["alternatives"]
                or row["audit"]["issues"] or a["suggestions"] or row["parallelGroup"]
                or row["audit"]["checks"]["原文证据"]!="已定位"
                or set(row["semanticActionIds"])!={e["actionId"] for e in active}):
                continue
            if (len(active)==2 and [e["actionConcept"] for e in active] in
                    (["acquire","place"],["acquire","move"]) and a["actionFamily"]=="A"
                    and a["object"] and a["target"] and a["object"] in active[0]["quote"]
                    and a["target"] in active[1]["quote"]
                    and row["codingUnit"]["decision"]=="合并" and active[0].get("objectId")
                    and active[0]["objectId"]==active[1]["objectId"]
                    and active[0]["stateAfter"]==active[1]["stateBefore"]
                    and len({e["hand"] for e in active if e["hand"]})<=1
                    and all(not set(e.get("unresolvedFields",()))-{"对象","是否连续移放"} for e in active)
                    and not local["objectStates"].get(active[1]["stateBefore"],{}).get("uncertainty")):
                reason = "同物连续取放，控制权、对象与目标可核实"
            else:
                continue
        criteria.pop(sid,None)
        detail.update(level=1,reason=reason)


def resume_unchanged(segments, criteria, memo):
    """Rebind only proven independent model windows from this user's last success."""
    from .sequence import identity
    prior = memo.get("prior")
    if not prior or memo.get("learning") or prior["diagnostics"].get("learning",{}).get("hits"):
        return
    old = prior["segments"]
    stable = set()
    for i,(a,b) in enumerate(zip(old,segments)):
        if a!=b:
            break
        # Local prompts can look ahead one piece. Leave it out of the reusable prefix.
        if i+1==len(old)==len(segments) or (i+1<min(len(old),len(segments)) and old[i+1]==segments[i+1]):
            stable.add(a["id"])
    # Identity changes reset the entire sequence. A later unaffected station is safe.
    if len(old)==len(segments):
        start = len(segments)
        for i in reversed(range(len(segments))):
            if segments[i]!=old[i]:
                break
            if not i or (identity(old[i-1])!=identity(old[i]) and
                         identity(segments[i-1])!=identity(segments[i])):
                start = i
        stable.update(s["id"] for s in segments[start:])
    d = prior["diagnostics"]
    batches = [b for b in d.get("batches",()) if b["success"] and b.get("output")
               and set(b["ids"])<=stable and set(b["ids"])<=set(criteria)]
    reusable = {u["segmentId"] for b in batches for u in b["output"] if u["segmentId"] in b["ids"]}
    if not reusable:
        return
    return dict(d,batches=batches,failedIds=sorted(set(criteria)-reusable))


def restore_model(prior):
    return dict(mode=prior["mode"],model=prior["model"],protocol=prior["protocol"],
        profile=prior.get("profile",""),inputMode=prior.get("inputMode"),batches=[],
        status="已复用未变化的语义片段",success=True,fallback=False,
        checkedIds=[],failedIds=[],callCount=0,reviewCount=0)
