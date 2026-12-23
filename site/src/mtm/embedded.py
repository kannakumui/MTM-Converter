"""Local Qwen transport. Only the constrained event contract crosses into inference."""

from types import SimpleNamespace
import json
from .llm import ModelError, compact
from .progress import current, stage
from .compact_events import INSTRUCTION, bind_spans, grammar, message, unpack_deltas
from .learning_apply import model_hints
from .prompt import request_data
from .sequence import complexity, identity, refers

MODEL = "Qwen3-4B-Instruct-2507 Q4_K_M"
REVISION = "3605803b982cb64a-4.1.0-3072-t0-delta-19.1"


def provider():
    return SimpleNamespace(
        model=MODEL, protocol="embedded", analysisProfile="compact", error=""
    )


async def local_call(body, log=None):
    from js import embeddedRequest

    r = json.loads(await embeddedRequest(compact(body)))
    if log is not None:
        stats = r.get("stats") or {}
        attempts = int(stats.get("attempts", int(stats.get("attempted", "reply" in r))))
        log.update(runtime=stats, called=attempts>0, attempts=attempts)
    if r.get("error"):
        raise ModelError(
            "已取消" if r.get("cancelled") else "内置模型不可用", r["error"]
        )
    return r


async def plan_tokens(conf, segments):
    # The same GGUF tokenizer counts the exact text. Never drop a long evidence span.
    try:
        result = await local_call(
            {"op": "lengths", "lines": [s["text"] for s in segments]}
        )
        return {
            "_capacity": result.get("capacity", 3072),
            "_threads": result.get("threads", 1),
            "_backend": result.get("backend", ""),
            "_resident": result.get("resident"),
            **{s["id"]: n for s, n in zip(segments, result["counts"], strict=True)},
        }
    except ModelError as e:
        if e.status == "已取消":
            current().cancelled = True
        conf.error = str(e)
        return {}


def effort(seg):
    # Count real predicates as well as discourse boundaries, including unpunctuated groups.
    from .roles import predicates
    from .lexicon import match

    t = seg["text"]
    return max(complexity(seg), sum(1 for _ in predicates(t, match(t))))


class Dependencies:
    """Only select context. Never modify the chronological evidence ledger."""
    def __init__(self, sequence, local):
        from collections import defaultdict

        self.objects = defaultdict(set)
        self.open = set()
        self.breaks = set()
        self.position = {s["id"]:i for i,s in enumerate(sequence)}
        started = set()
        for event in (local or {}).get("semanticActions",()):
            sid = event["sourceSegmentId"]
            self.objects[sid].update(x for x in (
                event.get("objectId"), event.get("toolObjectId"), event.get("parallelGroup")
            ) if x)
            k = event["actionConcept"]
            if ((sid not in started or not event.get("objectId")) and (
                    refers(event["object"]) or event.get("contextEvidence")
                    or (not event["object"] and k not in ("body","inspect","control","process")))):
                self.open.add(sid)
            started.add(sid)
            if k in ("inspect","process","control","body","transfer","release","tool","force"):
                self.breaks.add(sid)

    def linked(self, left, right):
        if identity(left)!=identity(right):
            return False
        a,b = left["id"],right["id"]
        return bool(self.objects[a] & self.objects[b] or
            (b in self.open and self.position[b]==self.position[a]+1))

    def surrounding(self, sequence, start, end):
        # Include a neighbour only if it can resolve an open role or shares a
        # physical entity. A gap elsewhere must not silently join two groups.
        first, last = sequence[start],sequence[end-1]
        before = [(s["id"],s["text"][:110]) for s in sequence[max(0,start-2):start]
                  if self.linked(s,first)]
        after = (sequence[end]["text"][:100] if end<len(sequence)
                 and self.linked(last,sequence[end]) else "")
        return before,after

    def interleave(self, left, right, between):
        relevant = [s for s in between if self.linked(left,s) or self.linked(s,right)
                    or (s["id"] in self.breaks and self.linked(left,right))]
        return " ".join(s["text"] for s in relevant)


def split_windows(windows, lengths, gaps=None, dependencies=None):
    capacity = lengths.get("_capacity", 3072)
    # A small device gets shorter, earlier checkpoints. This is a planning
    # reserve, never the hard limit of the generation.
    factor = 1 if lengths.get("_threads",1)>1 else .82
    if capacity < 3072:
        factor *= .92
    available = int((capacity - 480)*factor)
    gaps=gaps or {}
    for batch, future in windows:
        if future is None:
            yield batch, future
            continue
        # Reserve for system, carried state, next reference and template. Budget
        # both the literal source and possible expansions into named events.
        costs = [
            lengths.get(s["id"], len(s["text"]))
            + 7 * len(list(evidence_slots([s])))
            + 42 * effort(s) + len(gaps.get(s["id"], ""))*2
            for s in batch
        ]
        start = 0
        while start < len(batch):
            end, used = start, 0
            while end < len(batch) and (
                end == start or used + costs[end] <= available
            ):
                used += costs[end]
                end += 1
            if end < len(batch):
                # Keep a tool cycle, handover or pending target on the same
                # side where possible. Always leave at least one row.
                for i in range(end, max(start + 1, end - 5), -1):
                    if not dependencies or not dependencies.linked(batch[i-1],batch[i]):
                        break
                    end=i-1
            yield (
                batch[start:end],
                batch[end]["text"][:100] if end < len(batch) else future,
            )
            start = end


def evidence_slots(segments):
    """Expose original subspans in the SAME model call, never impose a unit count.

    A slot may yield no event, one event, or several. Preserve offsets even
    for equal/repeated text. A synthetic or non-contiguous quote is ineligible.
    """
    from .semantic import _clauses

    for segment in segments:
        raw = segment["text"]
        parts = list(_clauses(raw))
        if len(parts) < 2 or len(parts) > 24:
            yield segment
            continue
        cursor, slots = 0, []
        for part in parts:
            start = raw.find(part, cursor)
            if start < 0:
                slots = []
                break
            # Do not propagate a hand extracted elsewhere in the same line.
            # Multi-object fields are evidence only in their own subspan.
            slot = dict(segment, text=part, _base=start)
            for field in ("hand", "equipment", "material"):
                if slot.get(field) and slot[field] in raw:
                    slot[field] = ""
            slots.append(slot)
            cursor = start + len(part)
        yield from slots or [segment]



def packet(segments, knowledge, context, profiles, future, mode):
    """Send only context not recoverable from the numbered text."""
    data = request_data(segments, knowledge, context, profiles, future, mode, True)
    values = {}
    if mode == "视频观察记录":
        values["模式"] = mode
    if data.get("前段"):
        values["上文"] = " ".join(t for _, t in data["前段"])
    if data.get("参考上文"):
        text = " ".join(s["text"] for s in segments)
        known = values.get("上文","")
        carry = []
        for o in data["参考上文"]["objects"]:
            names = [n for n in o.get("names",()) if n and not refers(n)]
            if not names or (o.get("released") and not any(n in text for n in names)):
                continue
            name = next((n for n in reversed(names) if n in text), names[-1])
            if name in known and not o.get("interrupted"):
                continue
            if not (name in text or o.get("pending") or o.get("hands")):
                continue
            # Named, compact observations, never a positional state array.
            entry = dict(物=name, 手="、".join(o.get("hands") or []),
                         态=o.get("phase"), 位=o.get("location"),
                         中断="是" if o.get("interrupted") else "")
            carry.append(" ".join(k+"="+v for k,v in entry.items() if v))
        if carry:
            values["前态待核实"]="；".join(carry)
    if future:
        values["后文"] = future[:80]
    if roles:=data.get("已确认角色"):
        values["已确认角色"]=roles[:3]
    if hints:=model_hints(segments):
        values["已审提示"]=hints[:3]
    elif cases:=data.get("已审案例仅供理解"):
        values["已审案例仅供理解"]=cases[:1]
    return values


async def infer_local(conf, segments, knowledge, context, profiles, future, mode, log,
                      *,local=None, gaps=None):
    if conf.error:
        raise ModelError("内置模型不可用", conf.error)
    slots=bind_spans(evidence_slots(segments),local)
    metadata=packet(segments, knowledge, context, profiles, future, mode)
    text=message(slots,metadata,gaps or {})
    # Keep model labels and local reconstruction distinguishable in diagnostics.
    log["request"] = dict(
        system=INSTRUCTION,
        segmentMap={f"s{i}": s["id"] for i, s in enumerate(slots, 1)},
        data={"片段数":len(segments),"证据组":len(slots)},
        outputFormat={"contract":"named-delta/4","fields":["变化","关系","动作","对象","工具","去向","数量","核实"]},
        recovered={f"s{i}":s["_anchor"] for i,s in enumerate(slots,1)},
    )
    with stage("model","内置模型正在分析工序"):
        response=await local_call(dict(op="infer",system=INSTRUCTION,text=text,
            grammar=grammar(slots,metadata,gaps),effort=sum(map(effort,segments)),
            reserveTokens=24+sum(12 if "动作" in s["_anchor"] else 26 for s in slots)),log)
    try:
        with stage("parse", announce=False):
            rows,usage,notes,original=unpack_deltas(response,slots,log)
        if not rows:
            raise ModelError("模型输出格式错误", notes[0] if notes else "没有可定位的语义事件")
        return rows,usage,notes,MODEL,original
    except (ValueError,TypeError,IndexError,KeyError,AttributeError) as e:
        raise ModelError("模型输出格式错误", str(e) if isinstance(e,ModelError)
                         else "未取得可验证的完整语义事件") from None


def preview(sheet, pending, *,failed=(), checked=(), stage_name="preview"):
    """A transient structured sheet. No secrets, prompt or learned records."""
    from js import notifyProgress

    progress = {
        "firstGeneratedMs":current().data.get("firstGeneratedMs"),
        "stage":stage_name,"phase":2 if stage_name=="preview" else 3,
        "total":len(sheet["segments"]), "pendingIds":list(pending),
        "failedIds":list(failed), "processed":len(checked),
        "sheet":{k:sheet[k] for k in (
            "segments","version","rows","timing","excluded","warnings",
            "objects","objectStates","semanticActions","unmapped"
        ) if k in sheet},
    }
    # The engine worker may be waiting on generation. A CSV snapshot allows
    # an immediate, clearly provisional download from the main thread.
    from .export import serialize
    progress["csv"] = serialize(sheet, "csv", None, incomplete=True).decode("utf-8")
    notifyProgress(compact(progress))


def plan_batches(sequence, requested, lengths, dependencies=None):
    """Pack related questions across short deterministic interleaves.

    The intervening text is context only, never given a generation key. It
    still advances physical custody at its actual place in the operation.
    """
    dependencies=dependencies or Dependencies(sequence,None)
    groups, gaps, pending, between=[],{},[],[]
    for seg in sequence:
        if seg["id"] not in requested:
            between.append(seg)
            continue
        if pending:
            if identity(seg)!=identity(pending[-1]) or any(identity(x)!=identity(seg) for x in between):
                groups.append(pending)
                pending=[]
            elif between:
                # A blank separator says these questions are unrelated. The
                # audit still sees the actual intervening physical events.
                background=dependencies.interleave(pending[-1],seg,between)
                if len(background)>96:
                    groups.append(pending)
                    pending=[]
                else:
                    gaps[seg["id"]]=background
        pending.append(seg)
        between=[]
    if pending:
        groups.append(pending)
    positions={s["id"]:i for i,s in enumerate(sequence)}
    plan=[]
    start=0
    for group in groups:
        for batch,future in split_windows([(group,"")],lengths,gaps,dependencies):
            i=positions[batch[0]["id"]]
            if i>start:
                plan.append((sequence[start:i],None))
            gaps.pop(batch[0]["id"],None)
            start=positions[batch[-1]["id"]]+1
            plan.append((batch,future))
    if start<len(sequence):
        plan.append((sequence[start:],None))
    return plan,gaps


def progress(batch, checked, total, failed):
    from js import notifyProgress

    notifyProgress(compact(dict(
        stage="embedded",phase=3,processed=len(checked),total=total,
        changedIds=batch["ids"],failedIds=sorted(failed),
        updates=[[u["segmentId"],u["verb"],u["object"],u["goal"]] for u in batch["output"]],
    )))
