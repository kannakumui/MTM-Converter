"""Incremental local postings and conversion-scoped use of reviewed knowledge."""

import re
from collections import Counter, OrderedDict, defaultdict
from contextlib import contextmanager
from copy import deepcopy
from math import log1p

from . import lexicon
from .learning_apply import (
    LOCAL,
    _current,
    applicable,
    continuity,
    cue,
    role_evidence,
    semantic_scope,
    structure,
)
from .retrieval import features
from .review import fingerprint
from .roles import CLAUSE
from .scope import scope, state
from .semantic import _clauses

# The local parser sometimes removes connectors at the start of a raw clause.
_PREFIX = re.compile(r"^(?:然后|之后|接着|最后|随后|再|并且|并|后(?!退)|接下来|先)+")


def _parts(text):
    parts = set()
    for match in CLAUSE.finditer(text):
        clause = match[0].strip()
        if clause and state(clause) == "完成":
            for s in (clause, *_clauses(clause)):
                parts.add(s)
                parts.add(_PREFIX.sub("", s).strip())
    return parts


class _Session:
    """Only literal parts of the current question may hit an executable overlay."""

    def __init__(self, trace):
        self.trace = trace
        self.hits = {}
        self.phrases = defaultdict(dict)
        self.advice = defaultdict(dict)
        self.confirmed = defaultdict(dict)

    def add(self, item, score, segment, clauses, exact, cached):
        key = item["id"]
        entry = self.hits.get(key)
        if entry is None:
            entry = {
                "id": key,
                "kind": item["kind"],
                "level": item["level"],
                "reason": (
                    "命中同物操作序列 · "
                    if item["guard"] in ("state", "continuity")
                    else "命中原文词形和"
                )
                + item["scope"],
                "hint": cue(item),
                "stage": "检索参考",
                "trigger": item["trigger"],
                "meaning": lexicon.ontology().get(item["concept"], {}).get("name", ""),
                "conflicts": [],
                "used": False,
                "ruleVersion": item["ruleVersion"],
                "version": item.get("version", 0),
                "sourceType": item["sourceType"],
                "polarity": item["polarity"],
                "segmentIds": [],
                "usedSegmentIds": [],
                "promptedSegmentIds": [],
                "fastSegmentIds": [],
                "retrievalCacheHitSegmentIds": [],
            }
            self.hits[key] = entry
            self.trace.append(entry)
        sid = segment["id"]
        if sid not in entry["segmentIds"]:
            entry["segmentIds"].append(sid)
        if cached and sid not in entry["retrievalCacheHitSegmentIds"]:
            entry["retrievalCacheHitSegmentIds"].append(sid)
        # A hand supplied by imported metadata is evidence too. If it was
        # absent from the reviewed construction, require model review.
        hand = segment.get("hand", "")
        if exact and item["level"] == "L2" and (not hand or hand in segment["text"]):
            self.confirmed[sid][key] = (item["guard"], item["trigger"], item["concept"])
        self.advice[sid][key] = score
        for clause, start, end in clauses:
            self.phrases[clause][key] = (start, end, item["concept"], item["trigger"])

    def overlay(self, text):
        candidates = list(self.phrases.get(text, {}).values())
        if len(candidates) != 1:
            return []
        start, end, concept, word = candidates[0]
        if text[start:end] != word:
            return []
        return [(start, end, [concept])]

    def record(self, sid, text, verb, concept):
        for key, (_, _, k, word) in self.phrases.get(text, {}).items():
            if verb == word and k == concept and sid in self.hits[key]["segmentIds"]:
                entry = self.hits[key]
                entry.update(stage="事件词义", used=True)
                if sid not in entry["usedSegmentIds"]:
                    entry["usedSegmentIds"].append(sid)
                return key
        return ""

    def support(self, sid, actions):
        result = {}
        for key, (guard, trigger, concept) in self.confirmed.get(sid, {}).items():
            if guard in LOCAL:
                # Require evidence that this exact overlay supplied the verb.
                if sid in self.hits[key]["usedSegmentIds"] and any(
                    a["provenance"]["actionConcept"] == "学习词义 · " + key
                    and a["originalVerb"] == trigger
                    and a["actionConcept"] == concept
                    for a in actions
                ):
                    result[key] = guard
            elif (
                guard in ("state", "continuity")
                and actions
                and actions[0]["actionConcept"] == concept
            ):
                result[key] = guard
        return result

    def shortcut(self, sid, keys):
        for key in keys:
            if key not in self.confirmed.get(sid, {}):
                continue
            entry = self.hits[key]
            entry.update(stage="已审核语义分流", used=True)
            for field in ("usedSegmentIds", "fastSegmentIds"):
                if sid not in entry[field]:
                    entry[field].append(sid)

    def hints(self, segments):
        scores = {}
        for s in segments:
            for key, score in self.advice.get(s["id"], {}).items():
                scores[key] = max(scores.get(key, 0), score)
        cues = []
        for key in sorted(scores, key=lambda k: (-scores[k], k)):
            row = self.hits[key]
            if row["hint"] and row["hint"] not in cues:
                if not row["used"]:
                    # Supplying a hint does not prove the model relied on it.
                    row["stage"] = "内置模型参考"
                row["prompted"] = True
                for s in segments:
                    sid = s["id"]
                    if sid in row["segmentIds"] and sid not in row["promptedSegmentIds"]:
                        row["promptedSegmentIds"].append(sid)
                cues.append(row["hint"])
            if len(cues) >= 2:
                break
        return cues


class KnowledgeIndex:
    """Trigger-indexed shortlist, then role and BM25 ranking within the scope."""

    def __init__(self):
        self.documents = {}
        self.postings = defaultdict(set)
        self.frequency = Counter()
        self.length = 0
        self.paths = 0
        self._cache = OrderedDict()
        self._profiles = {}
        self._lexicon = lexicon._active_index()

    def reset(self, items):
        self.__init__()
        self.update(items)

    def update(self, items):
        from .learning_knowledge import _safe_record

        # A demotion, rollback or new contrary sense can invalidate a previous hit
        # or miss. Cache only immutable selections, never live session traces.
        self._cache.clear()
        for item in items:
            key = item["id"]
            self._profiles.pop(key, None)
            if key in self.documents:
                _, terms, _, size, prefix = self.documents.pop(key)
                self.paths -= isinstance(prefix, tuple)
                self.length -= size
                self.postings[prefix].discard(key)
                if not self.postings[prefix]:
                    del self.postings[prefix]
                for token in terms:
                    self.frequency[token] -= 1
                    if not self.frequency[token]:
                        del self.frequency[token]
            if item.get("status") != "active" or not _safe_record(item):
                continue
            prefix = (
                continuity(semantic_scope(item["evidence"]))
                if item["guard"] in ("state", "continuity")
                else item["trigger"][:2]
            )
            self.paths += isinstance(prefix, tuple)
            # Keep the cache lifetime equal to the live index, including on rollback.
            terms, roles = features.__wrapped__(item["evidence"])
            size = sum(terms.values())
            self.documents[key] = deepcopy(item), terms, roles, size, prefix
            self.length += size
            self.postings[prefix].add(key)
            self.frequency.update(terms.keys())

    def _rank(self, keys, text, eligible):
        terms, roles = features.__wrapped__(text[:4000])
        n = len(self.documents)
        mean = max(1, self.length / n)
        scores = []
        for key in keys:
            item, words, shape, size, prefix = self.documents[key]
            if (isinstance(prefix, str) and item["trigger"] not in text) or not eligible(item):
                continue
            bm25 = sum(
                log1p((n - self.frequency[k] + 0.5) / (self.frequency[k] + 0.5))
                * words[k]
                * 2.2
                / (words[k] + 1.2 * (0.25 + 0.75 * size / mean))
                for k in sorted(terms.keys() & words.keys())
            )
            score = (
                (12 if item["level"] == "L2" else 0)
                + min(7, bm25)
                + 3 * len(roles & shape) / max(1, len(roles | shape))
                + min(2, item["supportCount"] - 1)
                + bool(item["station"])
                + (item["polarity"] == "corrected")
            )
            scores.append((score, key))
        return sorted(scores, key=lambda pair: (-pair[0], pair[1]))

    def _lookup(self, raw, text, eligible, source_type):
        keys = set()
        for pair in {raw[i : i + 2] for i in range(len(raw) - 1)}:
            keys.update(self.postings.get(pair, ()))
        if not self.paths and not keys:
            return ()
        shape = semantic_scope(text)
        if self.paths and (path := continuity(shape)):
            keys.update(self.postings.get(path, ()))
        if not keys:
            return ()
        parts = sorted(_parts(text))
        selected = {}
        local_proofs = {}
        for score, key in self._rank(keys, raw, eligible):
            item = self.documents[key][0]
            word, guard = item["trigger"], item["guard"]
            if item.get("counterexamples") or item.get("disabledReason"):
                continue
            sense = (
                word,
                "sense" if guard in LOCAL or guard == "term" else guard,
                item["concept"],
            )
            overlays, exact = [], False
            if guard == "negative":
                if not applicable(item, raw):
                    continue
            else:
                if key not in self._profiles:
                    self._profiles[key] = role_evidence(item, semantic_scope(item["evidence"]))
                prior = self._profiles[key]
                if not prior and item["level"] == "L1" and guard == "term":
                    # Single-case retrieval is advisory and scoped to literal
                    # reviewed roles, never an executable fallback.
                    if semantic_scope(item["evidence"]) != shape or state(text) != "完成":
                        continue
                    selected.setdefault(sense, (score, key, (), False))
                    continue
                if not prior:
                    continue
                if guard in LOCAL:
                    clause = next((m[0].strip() for m in CLAUSE.finditer(text) if word in m[0]), "")
                    for part in parts:
                        token = (part, word, guard)
                        if token not in local_proofs:
                            proof = structure(part, word, guard)
                            facts = role_evidence(item, part, proof=proof) if proof else None
                            local_proofs[token] = proof, facts
                        proof, facts = local_proofs[token]
                        if not facts or (item["sourceType"] != source_type and not proof[-1]):
                            continue
                        if facts != prior:
                            # A corroborated structural sense may still identify a
                            # verb with new nouns. It cannot vouch for the new case.
                            if (
                                item["grounding"] != "structural"
                                or not proof[-1]
                                or facts.directions != prior.directions
                                or facts.repetitions != prior.repetitions
                                or (
                                    facts.quantities != prior.quantities
                                    and (
                                        prior.quantities or any(n != 1 for n, _ in facts.quantities)
                                    )
                                )
                            ):
                                continue
                        elif (
                            part in (clause, _PREFIX.sub("", clause).strip())
                            and raw.count(word) == 1
                            and state(raw) == "完成"
                            and text == raw
                            # A matched subclause may supply a missing verb,
                            # but cannot authorize unseen surrounding actions.
                            and shape in (clause, part)
                        ):
                            exact = True
                        overlays.append((part, *proof[:2]))
                    if not overlays:
                        continue
                elif guard in ("state", "continuity"):
                    # Postings already require the same uninterrupted ontology path.
                    exact = role_evidence(item, shape) == prior and text == raw
                    if not exact:
                        continue
                elif not any(
                    applicable(item, part) and role_evidence(item, part) == prior for part in parts
                ):
                    continue
            score += 8 * exact
            if sense not in selected or selected[sense][0] < score:
                selected[sense] = (score, key, tuple(overlays), exact)
        return tuple(sorted(selected.values(), key=lambda x: (-x[0], x[1]))[:4])

    def _select(self, session, segments, rules, source_type, excluded):
        from .learning_knowledge import permitted

        blocked_families, blocked_groups, blocked_batches = excluded
        rule_hash = fingerprint(rules)
        stations = {s.get("station", "") for s in segments}

        def eligible(item):
            if (
                item["ruleHash"] != rule_hash
                or item["ruleVersion"] != rules["版本"]
                or not permitted(item, source_type, stations)
            ):
                return False
            return not any(
                s["family"] in blocked_families
                or s["scenarioGroup"]
                and s["scenarioGroup"].strip().casefold() in blocked_groups
                or s["batchId"] in blocked_batches
                for s in item["sources"]
            )

        visible = {s["id"]: s["text"] for s in scope(segments)[0]}
        cache_scope = (rule_hash, rules["版本"], source_type, frozenset(stations))
        for segment in segments:
            raw = segment["text"]
            text = visible.get(segment["id"], "")
            # Independent evaluations must neither populate nor consult the
            # production cache. Segment IDs are rebound in the live session.
            cacheable = not any(excluded) and len(raw) <= 512
            identity = (cache_scope, raw, text)
            cached = cacheable and identity in self._cache
            if cached:
                self._cache.move_to_end(identity)
                found = self._cache[identity]
            else:
                found = self._lookup(raw, text, eligible, source_type)
                if cacheable:
                    self._cache[identity] = found
                    if len(self._cache) > 256:
                        self._cache.popitem(last=False)
            for score, key, overlays, exact in found:
                item = self.documents[key][0]
                opposed = [
                    k
                    for _, k, other, _ in found
                    if other
                    and overlays
                    and self.documents[k][0]["trigger"] == item["trigger"]
                    and self.documents[k][0]["concept"] != item["concept"]
                ]
                session.add(
                    item, score, segment, () if opposed else overlays, exact and not opposed, cached
                )
                if opposed:
                    entry = session.hits[key]
                    entry.update(stage="冲突未采用", conflicts=opposed)
                    session.advice[segment["id"]].pop(key, None)

    @contextmanager
    def session(
        self,
        segments,
        rules,
        *,
        source_type="production",
        exclude_families=(),
        exclude_groups=(),
        exclude_batches=(),
        enabled=True,
    ):
        # Mask any outer lookup during selection or an explicitly disabled run.
        outer = _current.set(None)
        trace = []
        try:
            if enabled and self.documents and segments:
                if self._lexicon is not lexicon._active_index():
                    self.reset([doc[0] for doc in self.documents.values()])
                instance = _Session(trace)
                self._select(
                    instance,
                    segments,
                    rules,
                    source_type,
                    (
                        set(exclude_families),
                        {g.strip().casefold() for g in exclude_groups if g},
                        set(exclude_batches),
                    ),
                )
                if trace:
                    _current.set(instance)
            yield trace
        finally:
            _current.reset(outer)
