"""Browser-local industrial terms. Lexical hypotheses never carry MTM codes or defaults."""

import json
import re
import unicodedata
from collections import Counter, defaultdict
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from . import bps

_DATA = Path(__file__).resolve().parent.parent / "industrial"
_SLOTS = {
    "VERB",
    "OBJ",
    "SRC",
    "DST",
    "EQP",
    "TOOL",
    "QTY",
    "DIR",
    "ATTR",
    "REL",
    "PHRASE",
    "PROC",
}
_FIELDS = {
    "id",
    "name",
    "aliases",
    "slot",
    "also",
    "type",
    "pos",
    "concepts",
    "status",
    "frequency",
    "source",
    "context",
    "exclude",
    "version",
    "priority",
    "enabled",
}
_MATCH_KEYS = (
    "id",
    "name",
    "slot",
    "also",
    "type",
    "status",
    "frequency",
    "priority",
    "source",
    "version",
)
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}")


@lru_cache(maxsize=2)
def _data(key):
    return json.loads((_DATA / (key + ".json")).read_text("utf8"))


def ontology():
    """Return the ontology, keyed by concept ID. Caller should treat its records as read-only."""
    return _data("ontology")


def _normalize(value):
    # Source offsets always use Unicode code points, including when a single input
    # character expands (e.g. a square unit symbol) or multiple spaces collapse.
    chars, origins = [], []
    for origin, char in enumerate(value):
        for cp in unicodedata.normalize("NFKC", char).casefold():
            if cp.isspace():
                cp = " "
                if chars and chars[-1] == cp:
                    continue
            chars.append(cp)
            origins.append(origin)
    return "".join(chars), origins


def _term(value, limit=96):
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > limit
        or not value.isprintable()
    ):
        raise ValueError("词条字段应为长度有效、非空的可打印文本")
    return value.strip()


def _forms(value, limit):
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError("词形或概念列表无效或过长")
    return [_term(x) for x in value]


def _clean(row):
    if type(row) is not dict or not row.keys() <= _FIELDS:
        raise ValueError("自定义词条字段无效，请勿导入编码或时间值")
    uid = _term(row.get("id"))
    if not _ID.fullmatch(uid) or uid in {"constructor", "prototype"}:
        raise ValueError("词条 ID 须为英文字母、数字及常用分隔符")
    name = _term(row.get("name"))
    aliases = _forms(row.get("aliases", []), 64)
    uniq = {}
    for word in [name, *aliases]:
        uniq.setdefault(_normalize(word)[0], word)
    slot = _term(row.get("slot"))
    also = _forms(row.get("also", []), len(_SLOTS))
    if slot not in _SLOTS or not set(also) <= _SLOTS:
        raise ValueError("词条包含未知语义槽位")
    status = _term(row.get("status", "待确认"))
    if status not in ("已审核", "已锁定", "待确认"):
        raise ValueError("词条审核状态不合法")
    concepts = list(dict.fromkeys(_forms(row.get("concepts", []), len(ontology()))))
    if not set(concepts) <= ontology().keys() or (
        slot == "VERB" and not concepts and status != "待确认"
    ):
        raise ValueError("请确认动词的工业动作概念")
    enabled = row.get("enabled", True)
    priority = row.get("priority", 90)
    frequency = row.get("frequency", 0)
    if (
        type(enabled) is not bool
        or type(priority) is not int
        or not 0 <= priority <= 100
    ):
        raise ValueError("词条启停值或优先级非法")
    if type(frequency) is not int or not 0 <= frequency <= 10**9:
        raise ValueError("词条频次非法")
    return {
        "id": uid,
        "name": name,
        "aliases": list(uniq.values())[1:],
        "slot": slot,
        "also": list(dict.fromkeys(x for x in also if x != slot)),
        "concepts": concepts,
        "status": status,
        "enabled": enabled,
        "priority": priority,
        "frequency": frequency,
        "type": _term(row.get("type", "自定义")),
        "pos": _term(row.get("pos", slot)),
        "source": _term(row.get("source", "人工维护"), 512),
        "version": _term(row.get("version", "1")),
        "context": _term(row.get("context") or "待核实适用语境", 512),
        "exclude": _term(row.get("exclude") or "不能替代专业审核", 512),
    }


def _build(custom, disabled):
    base = _data("vocabulary")["entries"]
    if (
        not isinstance(custom, list)
        or len(custom) > 4000
        or not isinstance(disabled, list)
        or len(disabled) > 10000
    ):
        raise ValueError("词库参数无效或超过本地索引容量")
    off = {_term(s) for s in disabled}
    records = {t["id"]: t for t in base}
    reviewed = set()
    for raw in custom:
        t = _clean(raw)
        if t["id"] in records:
            raise ValueError("词条 ID 重复，不能覆盖现有记录")
        records[t["id"]] = t
        if t["status"] != "待确认":
            reviewed.add(t["id"])
    if off - records.keys():
        raise ValueError("停用列表中有未知词条")
    if (
        sum(sum(len(s) for s in t.get("aliases", [])) + len(t["name"]) for t in custom)
        > 180000
    ):
        raise ValueError("自定义词形过多，请按工站分组管理")
    tree = {}
    terms_by_form = defaultdict(list)
    for uid, t in records.items():
        if uid in off:
            records[uid] = {**t, "enabled": False}
            continue
        if not t["enabled"] or (uid not in reviewed and uid not in _builtin_ids()):
            continue
        for form in [t["name"], *t["aliases"]]:
            key, _ = _normalize(form)
            if uid in terms_by_form[key]:
                continue
            terms_by_form[key].append(uid)
            node = tree
            for ch in key:
                node = node.setdefault(ch, {})
            concepts = t.get("senses", {}).get(key, t["concepts"])
            hit = {name: t[name] for name in _MATCH_KEYS}
            hit.update(
                concepts=concepts,
                requiresReview=t["status"] == "待确认" or bool(t.get("attention")),
            )
            node.setdefault(None, []).append(hit)
    conflicts = [
        {
            "kind": "自定义同形",
            "form": form,
            "ids": ids,
            "reason": "已有其他启用的同形解释，须结合语境审核",
        }
        for form, ids in terms_by_form.items()
        if len(ids) > 1 and reviewed.intersection(ids)
    ]
    return tree, records, conflicts


@lru_cache(maxsize=1)
def _builtin_ids():
    return {t["id"] for t in _data("vocabulary")["entries"]}


_active = None


def configure(custom, disabled):
    """Validate and atomically replace the active overlay. Failed imports retain the old trie."""
    global _active
    candidate = _build(custom, disabled)
    _active = candidate
    _matches.cache_clear()


def _active_index():
    if _active is None:
        configure([], [])
    return _active


def entries():
    """An editable snapshot independent of the in-use vocabulary."""
    return deepcopy(list(_active_index()[1].values()))


def stats():
    out = deepcopy(_data("vocabulary")["stats"])
    _, records, conflicts = _active_index()
    out["counts"]["custom"] = len(records) - len(_builtin_ids())
    out["counts"]["customConflicts"] = len(conflicts)
    out["conflicts"].extend(deepcopy(conflicts))
    return out


def _latin(c):
    return c.isascii() and c.isalpha()


def match(text):
    # Caller-owned hit dictionaries. Keep cache entries immutable to overlay edits.
    _active_index()
    res = _matches(text) if len(text) <= 512 else _matches.__wrapped__(text)
    return [dict(x, also=x["also"][:], concepts=x["concepts"][:]) for x in res]


@lru_cache(maxsize=1024)
def _matches(text):
    """Longest-first trie search, preserving ambiguous and nested alternatives for role review."""
    tree = _active_index()[0]
    seq, offsets = _normalize(text)
    found = []
    occupied = 0
    for i, ch in enumerate(seq):
        if ch not in tree or (i and offsets[i] == offsets[i - 1]):
            continue
        if i and _latin(ch) and _latin(seq[i - 1]):
            continue
        node = tree
        variants = []
        for j in range(i, len(seq)):
            node = node.get(seq[j])
            if node is None:
                break
            if None not in node:
                continue
            if j + 1 < len(seq) and (
                offsets[j + 1] == offsets[j] or (_latin(seq[j]) and _latin(seq[j + 1]))
            ):
                continue
            variants.extend((offsets[j] + 1, term) for term in node[None])
        if not variants:
            continue
        start = offsets[i]
        variants.sort(
            key=lambda v: (-v[0], -v[1]["priority"], -v[1]["frequency"], v[1]["id"])
        )
        boundary = None
        ambiguous = {
            end
            for end, count in Counter(end for end, term in variants).items()
            if count > 1
        }
        for end, term in variants:
            eligible = term["slot"] != "VERB" or bool(term["concepts"])
            if start >= occupied and eligible:
                occupied = boundary = end
            found.append(
                {
                    **term,
                    "text": text[start:end],
                    "start": start,
                    "end": end,
                    "primary": eligible and end == boundary,
                    "ambiguous": end in ambiguous,
                    "requiresReview": term["requiresReview"] or end in ambiguous,
                    "also": list(term["also"]),
                    "concepts": list(term["concepts"]),
                }
            )
    return bps.overlay(text, found)
