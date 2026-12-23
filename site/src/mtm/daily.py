"""V2 browser boundary. The formal UAS whitelist and bank protocols remain unchanged."""
from . import bps
from .models import Action
from .scope import scope


def attach(result):
    """All offsets are Unicode positions in the indicated source segment."""
    index, unmatched = {}, {}
    for s in result.get("segments", ()):
        sid, text = s["id"], s["text"]
        try:
            index[sid] = [dict(hit, segmentId=sid) for hit in bps.scan(text)]
            unmatched[sid] = bps.unmatched(text, index[sid])
        except (IndexError, TypeError, KeyError, ValueError, RecursionError):
            index.setdefault(sid, [])
            unmatched[sid] = [dict(word=text, start=0, end=len(text))]
            result["notice"] = "部分词条未能定位，已保留原文。"
    result["matches"] = index
    result["unmatchedSpans"] = unmatched
    result["bpsVersion"] = bps.VERSION
    return result


def recover(prepared, rules, defaults, profiles, mode):
    """Isolate a local analysis fault after validated input, never a failed file read."""
    from .pipeline import analyze_segments
    segments = prepared.segments
    out = dict(mode="local", rows=[], segments=segments, version=rules["版本"], excluded=[],
               objects={}, objectStates={}, semanticActions=[], unmapped=[],
               warnings=["局部解析异常。已分段保留原文和其余结果，请核对相关动作。"],
               diagnostics=dict(mode="local", status="分段恢复", success=True, callCount=0,
                                reviewCount=0, batches=[], failedIds=[], timings={}, cancelled=False))
    def process(part, prefix):
        if not part:
            return
        try:
            result = analyze_segments(part, rules, defaults, profiles=profiles, mode=mode)
        except Exception:
            if len(part) > 1:
                half = len(part)//2
                process(part[:half], prefix+"L")
                process(part[half:], prefix+"R")
                return
            s = part[0]
            try:
                _, omitted = scope(part)
                out["excluded"].extend(omitted)
            except Exception:
                pass
            a = Action(inputMode=mode, segmentIds=[s["id"]], sourceText=s["text"], quote=s["text"],
                       station=s["station"], stepId=s["stepId"], groupId=s["groupId"],
                       fragments=[(s["id"], s["text"])], evidence="uncertain",
                       issue="片段解析异常，保留原文待核实").facts()
            out["rows"].append(dict(input=a, sourceText=s["text"], technicalRecovery=True))
            return
        for e in result["semanticActions"]:
            e["actionId"] = prefix + e["actionId"]
        for r in result["rows"]:
            r["semanticActionIds"] = [prefix + i for i in r["semanticActionIds"]]
        out["unmapped"].extend(prefix+i for i in result["unmapped"])
        for key in ("rows","semanticActions","excluded"):
            out[key].extend(result[key])
        for key in ("objects","objectStates"):
            if isinstance(result.get(key), dict):
                out[key].update({prefix+k:v for k,v in result[key].items()})
    process(segments, "R:")
    if prepared.sources:
        out["sourceMap"] = prepared.sources
    return out


def reopen(sheet, rules, sources=None, *, trusted=False):
    """Preserve edited order and boundaries without feeding them back to the parser."""
    segments = [s.model_dump() for s in sheet.segments]
    ids = {s["id"] for s in segments}
    if len(ids) != len(segments):
        raise ValueError("片段编号不可重复")
    rows = []
    for entry in sheet.inputs:
        item = entry.facts(daily=True)
        if not set(item["segmentIds"]) <= ids:
            raise ValueError("工作表中存在无对应原文的片段编号")
        for span in item.get("spans", []):
            if (not isinstance(span.get("quote"), str)
                    or type(span.get("start")) is not int or type(span.get("end")) is not int
                    or span["start"] < 0 or span["end"] < span["start"]):
                raise ValueError("原文区间格式不正确")
        if not trusted:
            item.update(dailyConfirmed=False, confirmation="")
        rows.append(dict(input=item, ruleVersion=rules["版本"]))
    return dict(rows=rows, segments=segments, version=rules["版本"], mode="recode",
                warnings=[], sourceMap=sources, excluded=[], semanticActions=[], unmapped=[],
                diagnostics=dict(mode="recode", status="已恢复工作表", success=True, callCount=0,
                                 reviewCount=0, batches=[], timings={}, failedIds=[]))


def edit_hints(items, rules, defaults, profiles):
    """Only reparse newly inserted or reframed evidence. Never split a manual row."""
    from .pipeline import analyze_segments
    from .models import Segment

    hints = []
    for n, item in enumerate(items):
        text = (item.get("sourceText") or item.get("standardDescription") or "").strip()
        if not text:
            hints.append({})
            continue
        s = Segment(id=str(n), text=text, station=item.get("station", ""), hand=item.get("hand") or "")
        hint = {"bpsHits": bps.scan(text)}
        try:
            result = analyze_segments([s.model_dump()], rules, defaults, profiles=profiles)
            if result["rows"]:
                row = result["rows"][0]
                hint["facts"] = {k: row["input"].get(k) for k in (
                    "actionFamily", "verb", "object", "tool", "origin", "target",
                    "quantity", "frequency", "parameters", "standardDescription"
                )}
                hint["parameterSources"] = row["parameterSources"]
                if len(result["rows"]) > 1:
                    hint["notice"] = "当前边界涉及多个可能操作，请核实主动作"
            elif result.get("excluded"):
                hint["excluded"] = True
        except Exception:
            hint["notice"] = "局部复算未完成，已保留手动设置与词库候选"
        hints.append(hint)
    return hints
