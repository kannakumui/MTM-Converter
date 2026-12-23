"""Local evidence and decision boundary for the Learning Center.

The IDB worker orchestrates the durable steps. No answer object is accepted by
the prediction endpoint. A test never visits Workspace.recent, .last, the
external provider, or the mutable legacy examples selection.
"""

import json
from contextlib import contextmanager
from time import perf_counter
from typing import Literal
from pydantic import Field

from .embedded import MODEL, REVISION
from . import document
from .learning_io import Question, parse_import, preview_import, template
from .models import ConvertRequest
from .models_base import Record
from .pipeline import convert
from .review import fingerprint


class BlindRequest(Record):
    question: Question
    mode: Literal["local", "embedded"]
    enhanced: bool
    evaluation: bool
    batchId: str
    version: int
    localFallback: bool = False
    excludeFamilies: list[str] = Field(default_factory=list)


def _ms(start):
    return round((perf_counter() - start) * 1000, 2)


def _take(data, keys):
    return {k: data[k] for k in keys if k in data}


def _snapshot(question, result, meta, trace, enhanced, duration):
    """Keep the evidence graph, never the model prompt, credentials or retrieved examples."""
    result = document.external_result(result,question["segments"])
    d = result["diagnostics"]
    rows = []
    for row in result["rows"]:
        keep = _take(
            row,
            (
                "stepId",
                "sourceText",
                "originalEvidence",
                "station",
                "groupId",
                "timestamp",
                "hand",
                "actionFamily",
                "parallelGroup",
                "standardDescription",
                "code",
                "quantity",
                "frequency",
                "parameters",
                "parameterSources",
                "assumptions",
                "ruleIds",
                "ruleVersion",
                "reviewReason",
                "reviewLevel",
                "reviewStatus",
                "candidates",
                "candidateCode",
                "eligible",
                "finalCode",
                "outputState",
                "counts",
                "semanticActionIds",
                "codingUnit",
                "reasonKind",
                "semantics",
            ),
        )
        keep["input"] = {
            k: v
            for k, v in row["input"].items()
            if k
            not in {"contextUnits", "observations", "evidenceUnits", "trailingUnits", "aiUnits"}
        }
        rows.append(keep)
    events = [
        {k: v for k, v in e.items() if k not in ("modelEvidence", "lexemes")}
        for e in result["semanticActions"]
    ]
    counters = [
        _take(
            b["runtime"],
            (
                "backend",
                "executed",
                "layers",
                "threads",
                "multi",
                "ms",
                "inputTokens",
                "outputTokens",
                "reusedTokens",
                "computedTokens",
                "prefillMs",
                "decodeMs",
            ),
        )
        for b in d.get("batches", ())
        if b.get("runtime")
    ]
    return dict(
        **_take(question, ("caseId", "sourceText", "sourceType", "station", "scenarioGroup")),
        **meta,
        enhanced=enhanced,
        mode=result["mode"],
        status=d["status"],
        segments=result["segments"],
        semanticActions=events,
        predictionEvidence=_take(
            d, ("inferredIds", "failedIds", "appliedFacts", "omissions", "routeDetails", "fusion")
        ),
        inputStats=d.get("input",{}),
        sourceIntervals=result.get("sourceMap",{}).get("spans",{}),
        objectStates=result.get("objectStates", []),
        objects=result.get("objects", []),
        modelConfig={
            "mode": result["mode"],
            "revision": REVISION,
            "model": MODEL,
            "inputMode": "工序动作描述",
        },
        excluded=result.get("excluded", []),
        unmapped=result.get("unmapped", []),
        rows=rows,
        trace=trace,
        callCount=d.get("callCount", 0),
        elapsedMs=duration,
        runtime=counters,
        fallback=bool(d.get("fallback") or d.get("partialFallback")),
        error=(
            f"{d['status']}，保留本地候选并单列运行异常"
            if d.get("fallback") or d.get("partialFallback")
            else ""
        ),
    )


class Learning:
    """A versioned index per Python Worker, with request-local applicability."""

    def __init__(self, workspace):
        self.owner = workspace
        self.version = -1
        self.items = {}
        self.index = None
        # Includes candidates for counterexample checks. The production
        # retrieval index deliberately holds only active entries.
        self._subjects = {}
        self._paths = set()
        self._config = None
        self._rule_hash = None

    @property
    def rule_hash(self):
        w = self.owner
        if self._config is not w.rules:
            self._rule_hash = fingerprint(w.rules)
            self._config = w.rules
        return self._rule_hash

    def metadata(self):
        w = self.owner
        rule_hash = self.rule_hash
        from .lexicon import _data

        # Keep the previous identity verifiable for unfinished local batches.
        fields = [
            rule_hash,
            w.defaults,
            w.profiles,
            w.knowledge.now,
            _data("vocabulary")["version"],
        ]
        previous = "3605803b982cb64a-4.1.0-3072-t0-delta-18.4"
        older = "3605803b982cb64a-4.1.0-3072-t0-events-16.4"
        return {
            "analysisRevision":"1.12",
            "ruleVersion": w.rules["版本"],
            "ruleHash": self._rule_hash,
            "modelVersion": MODEL + " · " + REVISION,
            "settingsHash": fingerprint([*fields, REVISION, "1.9"]),
            "legacySettingsHash": fingerprint([*fields, older, "1.7"]),
            "legacyModelVersion": MODEL + " · " + older,
            "previousSettingsHash": fingerprint([*fields, previous, "1.8"]),
            "previousModelVersion": MODEL + " · " + previous,
            "knowledgeVersion": max(0, self.version),
        }

    def sync(self, payload):
        """Consume deltas from this origin's knowledge ledger, never a backup directly."""
        from .learning_knowledge import KnowledgeIndex, validate_item

        version = payload["version"]
        reset = payload.get("reset") or self.index is None
        if reset:
            self.items = {}
            self.index = KnowledgeIndex()
            self._subjects.clear()
            self._paths.clear()
        metadata = self.metadata()
        selected = []
        for raw in payload["items"]:
            item = dict(raw)
            if item.get("ruleHash") != metadata["ruleHash"] or not validate_item(
                item, self.owner.rules, rule_hash=metadata["ruleHash"]
            ):
                # A revoked or stale entry must evict its prior in-memory form.
                if item["id"] not in self.items:
                    continue
                item = dict(self.items[item["id"]], status="quarantine")
            key = item["id"]
            previous = self.items.get(key)
            if previous:
                self._paths.discard(key)
                if ids := self._subjects.get(previous["trigger"][:2]):
                    ids.discard(key)
                    if not ids:
                        del self._subjects[previous["trigger"][:2]]
            if item["status"] in ("active", "candidate"):
                if item["guard"] in ("state", "continuity"):
                    self._paths.add(key)
                elif item["trigger"]:
                    self._subjects.setdefault(item["trigger"][:2], set()).add(key)
            selected.append(item)
            self.items[key] = item
        if reset:
            self.index.reset(selected)
        else:
            self.index.update(selected)
        self.version = version
        self.owner.recent = self.owner.retry = None
        self.owner.edit_cache.clear()
        return {"version": version, "count": len(self.items)}

    def neighbours(self, text):
        """Search potential conflicts by trigger, without scanning the ledger."""
        keys = self._paths.copy()
        for pos, char in enumerate(text):
            keys.update(self._subjects.get(char, ()))
            keys.update(self._subjects.get(text[pos : pos + 2], ()))
        return (self.items[key] for key in sorted(keys))

    @contextmanager
    def daily(self, path, data, enabled, *, prepared=None):
        """Scope all word/role advice to a local operation; never send it off-site."""
        eligible = (
            enabled
            and self.items
            and self.index
            and (
                path in ("approve", "recode")
                or path in ("convert", "retry")
                and data.get("mode", "local") in ("local", "embedded")
            )
        )
        if not eligible:
            yield []
            return
        if path in ("convert", "retry"):
            segments = prepared.segments
        else:
            segments = data.get("segments", [])
        if not segments:
            yield []
            return
        with self.index.session(segments, self.owner.rules, source_type="production") as hits:
            yield hits

    async def predict(self, body):
        """A fresh pass over a question; allow-list the entire request at this boundary."""
        start = perf_counter()
        request = BlindRequest.model_validate(body, strict=True)
        if request.version != self.version or self.index is None:
            raise ValueError("本地知识版本已变更，请重新载入批次")
        from .learning_knowledge import family

        q = request.question.model_dump()
        req = ConvertRequest(
            text=json.dumps({"segments": q["segments"]}, ensure_ascii=False),
            station=q["station"],
            format="json",
            mode="local" if request.localFallback else request.mode,
            useExamples=False,
        )
        w = self.owner
        prepared = document.prepare(q["segments"],raw=q["sourceText"])
        # No ID from the current set can be a source of suggestions. In particular,
        # holdouts also omit same-family/rephrased and same-scenario hints.
        with self.index.session(
            prepared.segments,
            w.rules,
            source_type=q["sourceType"],
            exclude_batches=(request.batchId,),
            exclude_families=(family(q),*request.excludeFamilies) if request.evaluation else (),
            exclude_groups=(q["scenarioGroup"],)
            if request.evaluation and q.get("scenarioGroup")
            else (),
            enabled=request.enhanced,
        ) as trace:
            result = await convert(
                req, w.rules, w.defaults, None, "", profiles=w.profiles, examples=(), prepared=prepared
            )
            if trace:
                from .learning_apply import describe_use
                describe_use(trace,result)
        if result["diagnostics"].get("cancelled"):
            return {"cancelled": True}
        first = _snapshot(q, result, self.metadata(), trace, request.enhanced, _ms(start))
        if request.localFallback:
            first["modelConfig"]["requestedMode"] = request.mode
            first.update(
                fallback=True, error="本机模型未就绪，已冻结快速分析结果", status="本地回退"
            )
        first["fingerprint"] = fingerprint(first)
        return first

    def import_data(self, payload, preview):
        kind = payload["kind"]
        read = preview_import if preview else parse_import
        doc = read(
            kind,
            payload["text"],
            batch_id=payload.get("batchId", ""),
            rule_version=self.owner.rules["版本"],
            reviewed=payload.get("reviewed", False),
            source_type=payload.get("sourceType", "synthetic"),
            format=payload.get("format", "auto"),
        )
        if not preview and kind == "questions":
            from .learning_groups import identities

            doc["fingerprint"] = fingerprint(doc)
            doc.update(identities(doc["cases"]))
        return doc

    def evaluate(self, payload):
        from .learning_eval import evaluate

        w = self.owner
        q, first, answer = (payload[k] for k in ("question", "firstPrediction", "answer"))
        signature = first.get("fingerprint")
        if signature and signature != fingerprint(
            {k: v for k, v in first.items() if k != "fingerprint"}
        ):
            raise ValueError("首次预测校验不一致，已停止此题判定")
        decision = evaluate(q, first, answer, w.rules, w.defaults, w.profiles,
                            amendment=payload.get("amendment") if "amendment" in payload else False)
        if decision.get("validation") in ("verified", "reference") and decision.get("verdict") in (
            "部分正确",
            "错误",
        ):
            from .learning_reflect import _target

            target = _target(q, first, answer, decision, w.rules)
            if target:
                _, unit, delta = target
                # Same error pattern and same verified action, independent of the
                # material name. This key never supplies knowledge to another case.
                decision["reflectionKey"] = fingerprint(
                    [
                        delta["stage"],
                        delta["field"],
                        decision.get("category"),
                        unit.get("actionFamily"),
                        unit.get("status"),
                        [
                            (e.get("verb"), e.get("actionConcept"), e.get("relation"))
                            for e in unit.get("events", ())
                        ],
                    ]
                )
        return decision

    async def learn(self, data):
        """One representative per verified semantic issue can call the existing model.

        Pattern sharing only suppresses a duplicate call. A proposal, fact or
        confidence from a different case cannot endorse the current example.
        """
        from .learning_knowledge import derive
        from .learning_reflect import _target, reflect
        from .llm import ModelError

        q, first, answer, judgement = (
            data[k] for k in ("question", "firstPrediction", "answer", "judgement")
        )
        start = perf_counter()
        w = self.owner
        if (
            data["purpose"] != "learn"
            or not answer
            or not answer.get("reviewedByUser")
            or first["ruleHash"] != self.metadata()["ruleHash"]
            or first["sourceText"] != q["sourceText"]
            or any(x["caseId"] != q["caseId"] for x in (first, judgement, answer))
        ):
            raise ValueError("样本来源未通过学习校验")
        info = {"attempted": False, "callCount": 0, "elapsedMs": 0, "proposal": None, "reason": ""}
        target = _target(q, first, answer, judgement, w.rules)
        if target and data.get("grouped"):
            info["reason"] = "同类语义差异已归因，本题单独核验证据"
        elif target and not data.get("available"):
            info["reason"] = "本机模型未就绪，已保留确定性校验结果"
            info["deferred"] = True
        elif target:
            try:
                info = await reflect(q, first, answer, judgement, w.rules)
            except ModelError as exc:
                if exc.status == "已取消":
                    return {"cancelled": True}
                info["reason"] = str(exc)[:140]
            if info.get("attempted") and not info["callCount"]:
                info["deferred"] = True
        changes = derive(
            q,
            first,
            answer,
            judgement,
            w.rules,
            batch_id=data["batchId"],
            existing=self.items,
            related=self.neighbours(q["sourceText"]),
            proposal=info.get("proposal"),
            rule_hash=self._rule_hash,
        )
        return {"items": changes, "reflection": info, "elapsedMs": _ms(start)}

    def safety(self, payload):
        """Check the small, affected neighbourhood with and without proposed advice."""
        from .learning_eval import evaluate
        from .learning_knowledge import KnowledgeIndex, may_affect
        from .pipeline import analyze_segments

        w = self.owner
        changes = payload["items"]
        recommendations = [k for k in changes if k["level"] == "L2" and k["status"] == "active"]
        if not recommendations:
            return changes
        test_index = KnowledgeIndex()
        # Avoid changing the live selection or running another model in this check.
        test_index.reset(list(self.items.values()))
        test_index.update(changes)
        for record in payload["witnesses"]:
            q, answer = record["question"], record["answer"]
            applicable = [k for k in recommendations if may_affect(k, q)]
            if not applicable:
                continue

            def check(index, q=q, answer=answer):
                prepared = document.prepare(q["segments"],raw=q["sourceText"])
                with index.session(prepared.segments, w.rules, source_type=q["sourceType"]) as hits:
                    out = analyze_segments(prepared.segments, w.rules, w.defaults, profiles=w.profiles)
                    document.Projection(prepared).attach(out)
                out["diagnostics"] = {"status": "本地分析"}
                snap = _snapshot(q, out, self.metadata(), hits, True, 0)
                judged = evaluate(q, snap, answer, w.rules, w.defaults, w.profiles)
                return (
                    {
                        k
                        for k in ("sequence", "semantics", "standard", "boundary")
                        if judged["metrics"].get(k) is True
                    },
                    sum(row["outputState"] == "已阻断" for row in out["rows"]),
                )

            before, blocked = check(self.index)
            after, now = check(test_index)
            for item in applicable:
                if before - after or now > blocked:
                    item.update(
                        status="quarantine",
                        level="L3",
                        reason="对已核实案例复算出现退化，已暂停此经验",
                    )
        return changes

    async def action(self, path, data):
        if path == "sync":
            return self.sync(data)
        if path == "groupKeys":
            from .learning_groups import identities
            return identities(data["questions"])
        if path == "meta":
            return self.metadata()
        if path == "template":
            return {
                "text": template(
                    data["kind"],
                    rule_version=self.owner.rules["版本"],
                    batch_id=data.get("batchId", ""),
                    case_ids=data.get("caseIds", ()),
                    format=data.get("format", "json"),
                )
            }
        if path in ("preview", "parse"):
            return self.import_data(data, path == "preview")
        if path == "predict":
            return await self.predict(data)
        if path == "judge":
            return self.evaluate(data)
        if path == "learn":
            return await self.learn(data)
        if path == "safety":
            return self.safety(data)
        raise ValueError("不支持的学习阶段")
