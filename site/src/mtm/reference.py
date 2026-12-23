"""Audited examples for the V2 local daily path.

Proposals are separate from the legacy rows so a personal correction attached
to the previous segmentation can still take precedence. The reference answer
is never supplied as a code to ZEN, copied into an MTM override, or confirmed.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from math import isfinite

from . import engine, parameters
from .models import Action
from .reference_index import VERSION, lookup
from .semantic_facts import NUM, apply_facts, number

_RULE = {"A": "A01", "P": "P01", "H": "H01", "B": "B01", "Z": "Z01", "K": "K02", "VA": "V01"}
_RULE["KA"] = "K01"
_NAMES = {
    "A": "取放",
    "P": "移放",
    "H": "取用并归还工具",
    "BA": "单一操纵",
    "BB": "组合操纵",
    "ZA": "单次执行",
    "ZB": "动作次序",
    "ZC": "移回并执行",
    "ZD": "施力固定或松开",
    "KA": "行走、转身或台阶",
    "KB": "弯腰或下蹲并直起",
    "KC": "坐下与站起",
    "VA": "独立目检",
}
_PUNCT = " ，、：；,。;:!?！？.\t\r\n"
_TRAVEL = re.compile(rf"({NUM})\s*(?:米|m(?![ma-z])|级|阶|步)", re.IGNORECASE)
_TIMES = re.compile(
    rf"(?<!第)(?<!每)({NUM})\s*(?:个(?:完整)?(?:来回|循环|往返)|次|趟|下(?![层侧料表])|遍|回(?!到)|圈|个点|个来回)"
)
_PIECES = re.compile(rf"({NUM})(?:件|枚|个|只|块|张|支|片|颗|盒|瓶|包|根|条|台|副|套)")
_CHARACTERS = re.compile(rf"({NUM})(?:位|个字母|个字符)")
_RATE = re.compile(
    rf"每(?:生产|完成|装配|加工|检验|检测|处理|做|取|装|放)?(?:完|好|满)?\s*({NUM})\s*(?:件|个|片|台|只|颗|套|次|箱|层|批)(?:发生|操作|执行)?(?:一|1)?次?|频率\s*[为:：=]?\s*({NUM})(?:\s*/\s*({NUM}))?"
)
_HEIGHT = re.compile(rf"({NUM})\s*(?:厘米|cm|毫米|mm|公斤|千克|kg|g|克|米|m\b)", re.IGNORECASE)
_UNCERTAIN = re.compile(
    "未知|大概|好像|推测|可能|似乎|看不清|不确定|无法确认|未能确认|也许|仿佛|疑似|看起来"
)
_UNSAFE = re.compile(
    "如果|假如|尚未|没有进行|试图|准备|取消|放弃|禁止|没能|失败|未遂|未成功|不要|不得|不能|拒绝|看不出|不允许|并未|没做|没去|未执行|不做|只想|无动作"
)
_ALLOWED = re.compile(r"^(?:A[ABCDEFGHJKLMN][123]|[PH][ABC][123]|B[AB][123]|Z[ABC][123]|ZD|K[ABC]|VA)$")


def _tag(code):
    return code[0] if code[0] in "APH" else code[:2]


def _upper(n):
    return 0 < n <= 1000000 and isfinite(n)


def _quantity(tag, text, role):
    """Use current counts only. No denominator, number or unit from the neighbor."""
    if tag == "KA":
        if re.search("转身|转体", text) and not re.search("步行|走|前行|后退", text):
            angle = re.search(rf"({NUM})\s*(?:度|°)", text)
            if not angle or number(angle[1]) <= 90:
                return False
            return 1
        values = [
            number(m[1]) for m in _TRAVEL.finditer(text) if not text[: m.start()].endswith(("厘", "毫"))
        ]
        if len(set(values)) != 1 or not _upper(values[0]):
            return False
        if re.search("负荷|并脚|两脚|同一级", text):
            return False
        return values[0]
    if tag == "KB":
        return 2 if "双膝" in text else 1
    if tag == "KC":
        return 2 if re.search("坐站两用|坐立两用", text) else 1
    if tag == "VA":
        m = _CHARACTERS.search(text)
        if m and re.search("读|看清|辨认|辨读", text):
            count = number(m[1])
            if count > 0 and count.is_integer():
                return int((count + 2) // 3)
        if re.search("两端|两面|四角|分别|逐一|逐项|每个", text):
            return False
        return None
    values = []
    for m in _TIMES.finditer(text):
        if text[: m.start()].endswith(
            ("第", "每", "手指", "计作", "计为", "算作", "一次为", "为一", "算", "各")
        ):
            continue
        v = number(m[1])
        if not _upper(v) or not v.is_integer():
            return False
        values.append(v)
    if len({v for v in values if v > 1}) > 1:
        return False
    total = max(values, default=None)
    if role == "first":
        return 1
    if role == "following":
        if not total:
            return False
        if re.search("随后|后续|然后|接着|又|再[按踩]", text) and not re.search(
            "共|连续|连按|连扣|连踩", text
        ):
            return total
        return total - 1 if total > 1 else False
    if tag[0] == "B":
        if total and total > 1:
            return False
        return 1 if total else None
    if tag in ("A", "P", "H"):
        if re.search("逐一|逐件|逐个|依次|分别|先后|逐块", text):
            counts = {number(m[1]) for m in _PIECES.finditer(text)}
            if len(counts) > 1:
                return False
            if counts:
                pieces = next(iter(counts))
                if total and total != pieces:
                    return False
                return pieces if _upper(pieces) else False
        if total and total > 1 and not re.search(r"重复|连续|共(?:做|取|拿|放)", text):
            return False
    return total


def _transfer(u, text, shared=1):
    """Only the control/operation subtype and repeat relationship are structural."""
    tag = _tag(u["code"])
    family = "VA" if tag == "VA" else tag[0]
    facts = {
        "actionFamily": family,
        "parameters": {},
        "quantity": None,
        "frequency": None,
        "issue": "",
        "ruleHints": [],
        "assumptions": [],
    }
    role = u.get("repeat", "")
    rate = _RATE.search(text)
    frequency = None
    if rate:
        denominator = number(rate[1] or rate[3] or "1")
        if not _upper(denominator):
            return None
        frequency = number(rate[2] or "1") / denominator
        text = text[: rate.start()] + text[rate.end() :]
    count = _quantity(tag, text, role)
    if tag == "VA" and not _CHARACTERS.search(text):
        locations = re.search(
            rf"({NUM})\s*(?:端|侧|面|角|处|个(?:独立)?(?:表头|压力表|仪表|工位|读数))", text
        )
        if locations and re.search("分别|逐|独立|两面|两端|两侧|四角", text):
            val = number(locations[1])
            if not _upper(val) or not float(val).is_integer() or (shared > 1 and shared != val):
                return None
            count = val if shared == 1 else 1
        elif shared > 1:
            return None
    if count is False:
        return None
    # A new explicit total must not be mistaken for old structural multiplicity.
    if count is None and u["q"] != 1:
        return None
    if role:
        distances = list(_HEIGHT.finditer(text))
        # Split an initial reach from the repeated stroke, even if a single
        # clause supplies the evidence for both B and Z.
        chosen = []
        for m in distances:
            before = text[max(0, m.start() - 10) : m.start()]
            after = text[m.end() : m.end() + 4]
            cycle = bool(re.search("行程|往返|回程|按下距离|压下距离|每次|单次|单程|重复", before))
            reach = bool(re.search("伸|初次|首次|够|距手|离手", before) or "处" in after)
            if not (cycle or reach) or cycle and reach:
                return None
            if cycle == (role == "following"):
                chosen.append(m[0])
        if len(chosen) > 1:
            return None
        if distances:
            text = _HEIGHT.sub("", text) + "，" + "".join(chosen)
    # An explicit handling grade overrides a presentation cue, e.g. a
    # separately staged part that is still explicitly hard to grasp.
    if family == "A" and re.search("抓取(?:难度)?(?:为)?困难|难以抓取|难以捏取", text):
        text = re.sub("单独摆放|单独放置|整齐排列|摆放整齐", "", text)
    apply_facts(facts, text)
    if facts["frequency"] is not None:
        if frequency is not None and frequency != facts["frequency"]:
            return None
        frequency = facts["frequency"]
    if facts["issue"] or facts["assumptions"] and "难搬" in str(facts["assumptions"]):
        return None
    p = facts["parameters"]
    if family == "A":
        if (
            re.search("费力|费劲|困难|吃力|艰难", text)
            and re.search("分取|分离|分出|捏取|抓取|抓出", text)
            and not re.search("不费力|并不|没有困难|轻松", text)
        ):
            p.setdefault("抓取", "困难")
        if re.search("轻且|轻质|很轻但|轻型", text) and "重量kg" not in p and p.get("抓取") != "满手":
            p["重量档"] = "轻"
        if re.search("单独摆放|整齐排列|轻易|轻松|容易地|便于抓|易于拿取", text):
            p.setdefault("抓取", "容易")
        if (
            "重量kg" in p
            and re.search("各重|每件重|每只重", text)
            and not facts["assumptions"]
            and not re.search("逐|分别|依次|各自", text)
        ):
            return None
    if family in ("A", "P", "H") and re.search(
        "位置不限|随便|随意|无需找正|不需要对正|随手(?:放|丢|扔|搁)|大致放", text
    ):
        p.setdefault("放置", "大约")
    if "类型" in u.get("facts", {}):
        p["类型"] = u["facts"]["类型"]
    if tag == "ZD" and not re.search("用力|施力|加力|短促|锁紧|短程|拧紧|拧松|扳松|扳紧|松脱", text):
        return None
    if tag == "ZC" and not re.search("准确|精确|精密|精度", text):
        return None
    if (
        tag == "ZB"
        and re.search("准确移回|精确移回", text)
        and not re.search("不(?:要求|用|需)准确移回", text)
    ):
        return None
    if family == "B" and tag == "BA" and re.search("啮合|脱开|克服阻力|需(?:要)?额外施力", text):
        return None
    if family == "K" and tag != "KA" and _TRAVEL.search(text):
        return None
    if tag == "ZD" and "距离cm" in p:
        return None
    if facts["quantity"] and count is None:
        if facts["quantity"] != 1:
            return None
        count = 1
    if count is not None and not _upper(count):
        return None
    return p, count, frequency


def _trim(text, i, j):
    while i < j and text[i] in _PUNCT:
        i += 1
    while j > i and text[j - 1] in _PUNCT:
        j -= 1
    return i, j


@dataclass
class Scope:
    """A contiguous portion of the source graph. Manual boundaries stay authoritative."""

    text: str
    original: list
    children: list

    def evidence(self, ranges):
        pieces = []
        fragments = []
        events = []
        for i, j in ranges:
            for offset, seg in self.original:
                a, b = max(0, i - offset), min(j - offset, len(seg["text"]))
                a, b = _trim(seg["text"], a, b) if b > a else (0, 0)
                if b <= a:
                    continue
                q = {"segmentId": seg["id"], "start": a, "end": b, "quote": seg["text"][a:b]}
                if "start" in seg:
                    q.update(
                        absoluteStart=seg["start"] + a, absoluteEnd=seg["start"] + b, line=seg["line"]
                    )
                pieces.append(q)
            for seg, offsets in self.children:
                loc = [
                    x
                    for x in range(len(offsets) - 1)
                    if offsets[x] < j and offsets[x + 1] > i and offsets[x] < offsets[x + 1]
                ]
                if not loc:
                    continue
                a, b = _trim(seg["text"], loc[0], loc[-1] + 1)
                if b <= a:
                    continue
                text = seg["text"][a:b]
                fragments.append((seg["id"], text))
                events.append({"segmentId": seg["id"], "start": a, "end": b, "quote": text})
        return pieces, fragments, events


def _scopes(result):
    graph = result["sourceMap"]
    blocks = graph.get("blocks", [])
    originals = {s["id"]: s for s in graph.get("originals", [])}
    groups = defaultdict(list)
    for s in result["segments"]:
        edge = graph["spans"][s["id"]]
        groups[edge["parentId"]].append((s, edge))

    def scope(items):
        segments = []
        children = []
        offset = 0
        for b in items:
            idx = b["id"]
            for piece in graph["parts"][idx]:
                segments.append((offset + piece["start"], originals[piece["id"]]))
            for s, e in groups[idx]:
                offsets = e.get("map") or range(e["start"], e["start"] + len(s["text"]) + 1)
                children.append((s, [offset + i for i in offsets]))
            offset += len(b["text"]) + 1
        return Scope("\n".join(b["text"] for b in items), segments, children)

    # A deliberate step number, a new fixture or another group is a hard boundary.
    # Only a whole match may span physical lines; never cherry-pick sentence fragments.
    soft = graph.get("path") == "text"
    i = 0
    while i < len(blocks):
        first = blocks[i]
        if first["id"] in graph.get("cuts", {}) or len(first["text"]) > 260:
            i += 1
            continue
        end = i + 1
        if soft and not first["stepId"] and not first["timestamp"]:
            while end < min(len(blocks), i + 4):
                b = blocks[end]
                if (
                    b["stepId"]
                    or b["timestamp"]
                    or b["id"] in graph.get("cuts", {})
                    or any(first[k] != b[k] for k in ("station", "groupId", "material", "equipment"))
                    # Text input can extract hands from the sentence itself.
                    # A blank on a subsequent line is not a handover.
                    or any(x["hand"] and x["hand"] not in x["text"] for x in (b, first))
                    or len(b["text"]) > 260
                ):
                    break
                end += 1
        found = None
        for j in range(end, i, -1):
            part = blocks[i:j]
            key = "\n".join(b["text"] for b in part)
            match = lookup(key)
            if match and (
                j == i + 1 or match[1] == "exact" or match[0]["text"].count("\n") == j - i - 1
            ):
                found = (scope(part), match)
                i = j
                break
        if found:
            yield found
        else:
            i += 1


def _link(events, index):
    ids = []
    for e in events:
        for item in index.get(e["segmentId"], ()):
            a, b = item.get("evidenceSpan") or (0, len(item.get("quote", "")))
            if a < e["end"] and b > e["start"] and item["actionId"] not in ids:
                ids.append(item["actionId"])
    return ids


def _description(seed, tag, phrase, unchanged):
    if unchanged and seed.get("standardDescription"):
        return seed["standardDescription"]
    if tag == "KA" and "转身" in phrase:
        name = "独立转身"
    elif tag == "KA":
        name = "行走或登阶" if re.search("台阶|阶梯|楼梯", phrase) else "行走"
    elif tag == "KB":
        name = "弯腰、下蹲或跪下"
    else:
        name = _NAMES[tag]
    return name + " · " + phrase.strip(_PUNCT) + "。"


def _make(scope, match, index, rows, segments, rules, defaults, profiles):
    entry, kind, locate = match
    exact = kind == "exact"
    if not exact and (_UNCERTAIN.search(scope.text) or _UNSAFE.search(scope.text)):
        return
    segids = [s["id"] for s, _ in scope.children]
    if not segids:
        return
    active = set(segids)
    entries = [r for r in rows if active.intersection(r["input"]["segmentIds"])]
    if any(
        not active.issuperset(r["input"]["segmentIds"])
        or r.get("eligible")
        and r["input"].get("confirmation")
        or r["input"].get("manualFields")
        or r["input"].get("boundary")
        for r in entries
    ):
        return
    if not exact and any(r["input"].get("parallelGroup") or r.get("technicalRecovery") for r in entries):
        return
    if not exact and len(entry["units"]) > 1 and _RATE.search(scope.text):
        return
    prop = {
        "id": entry["id"],
        "match": kind,
        "version": VERSION,
        "segmentIds": segids,
        "units": [],
        "review": (
            entry.get("review", "") if exact else "仅复用动作顺序与拆合，本次参数按当前原文和设置重算。"
        ),
        "conditional": bool(entry.get("conditional")),
    }
    if entry.get("support"):
        prop["review"] = (
            f"库中 {entry['support']} 条同类工序的拆合与类别一致。仅参考结构，参数按本次原文和设置重算。"
        )
        prop["support"] = entry["support"]
    if not entry["units"]:
        return prop if exact else None
    used = set()
    for u in entry["units"]:
        base = u["code"]
        tag = _tag(base)
        family = tag[0] if tag != "VA" else tag
        spans = [_trim(scope.text, locate(l, True), locate(r, False)) for l, r in u["spans"]]
        if not spans or any(b <= a for a, b in spans):
            return
        evidence, fragments, events = scope.evidence(spans)
        if not fragments or not evidence:
            return
        phrase = "，".join(q["quote"] for q in evidence)
        ids = list(dict.fromkeys(s for s, _ in fragments))
        eventids = _link(events, index)
        sid = ids[0]
        seg = segments[sid]

        def rank(row, ids=ids, eventids=eventids, family=family):
            ov = len(set(ids).intersection(row["input"]["segmentIds"]))
            if not ov:
                return -1
            related = len(set(row.get("semanticActionIds", ())).intersection(eventids))
            return 3 * ov + 4 * related + 4 * (row["input"]["actionFamily"] == family)

        anchor = max(
            (r for i, r in enumerate(entries) if i not in used and rank(r) >= 0), key=rank, default={}
        )
        if anchor:
            used.add(entries.index(anchor))
        raw = anchor.get("input", {})
        aligned = raw.get("actionFamily") == family and set(raw.get("segmentIds", ())) == set(ids)
        if exact:
            p = dict(u.get("facts", {}))
            count = None if "数量" in u.get("defaults", ()) else u["q"]
            rate = None if "频率" in u.get("defaults", ()) else u["f"]
        else:
            shared = sum(s["code"] == base and s["spans"] == u["spans"] for s in entry["units"])
            prepared = _transfer(u, phrase if len(entry["units"]) > 1 else scope.text, shared)
            if prepared is None:
                return
            p, count, rate = prepared
            # A condition that changed to a manual release or an automatic
            # return must not carry across from a different physical cycle.
            if (
                u.get("repeat")
                and not entry.get("support")
                and ("自动" in scope.text) != ("自动" in entry["text"])
            ):
                return
            if (
                aligned
                and raw.get("parameters", {}).get("类型")
                and family in ("B", "Z", "K")
                and p.get("类型") != raw["parameters"]["类型"]
                and not raw.get("issue")
            ):
                return
        rule = _RULE["KA" if tag == "KA" else family]
        hands = set(re.findall(r"(?<![前后])[左右双]手(?!边)", phrase))
        hand = seg["hand"] or (
            next(iter(hands)) if len(hands) == 1 else raw.get("hand", "") if aligned else ""
        )
        args = {
            k: raw[k]
            for k in (
                "verb",
                "object",
                "origin",
                "target",
                "tool",
                "objectId",
                "actor",
                "method",
                "heldConfirmed",
            )
            if k in raw and aligned
        }
        if not aligned:
            for key in ("verb", "object", "origin", "target", "tool"):
                if raw.get(key) and raw[key] in phrase:
                    args[key] = raw[key]
        unchanged = aligned and raw.get("fragments") == fragments and not raw.get("issue")
        # Do not keep a misleading description when one former row now
        # represents two actions, or a former independent event is absorbed.
        if aligned and not unchanged:
            unchanged = (
                all(q in phrase for _, q in raw.get("fragments", ()))
                and not raw.get("issue")
                and not entry.get("review")
            )
        desc = _description(raw if raw.get("standardDescription") else anchor, tag, phrase, unchanged)
        if exact and u.get("action"):
            desc = u["action"]
        elif u.get("repeat"):
            obj = args.get("object") or "同一控制件"
            if obj not in phrase:
                obj = "同一控制件"
            if u["repeat"] == "first":
                desc = f"首次操纵{obj}。"
            elif count:
                work = {"ZA": "单向操作", "ZB": "往复操作", "ZC": "准确移回并操作"}.get(tag, "重复操作")
                desc = f"在{obj}上继续{work}{count:g}次。"
        main = Action(
            inputMode=raw.get("inputMode", "工序动作描述"),
            segmentIds=ids,
            sourceText=phrase,
            quote=phrase,
            hand=hand,
            station=seg["station"],
            groupId=seg["groupId"],
            timestamp=seg["timestamp"],
            stepId=raw.get("stepId") or seg["stepId"],
            fragments=fragments,
            spans=events,
            standardDescription=desc,
            actionFamily=family,
            ruleHints=[rule],
            parameters=p,
            quantity=count,
            frequency=rate,
            repeatRole=u.get("repeat", ""),
            evidence="inferred" if not exact or prop["conditional"] else "explicit",
            linkBasis=prop["review"],
            noCount=False,
            **args,
        ).facts(daily=True)
        inferred = set(u.get("inferred", ())) if exact else set()
        observed = {**main, "parameters": {k: v for k, v in p.items() if k not in inferred}}
        action, origins, problems = parameters.resolve(observed, observed, segments, profiles, rules)
        for k in inferred:
            if k not in action["parameters"] and parameters.PAIRS.get(k) not in action["parameters"]:
                action["parameters"][k] = p[k]
                origins[k] = "上下文推测"
        if problems:
            return
        if u.get("unitOnly"):
            action["quantity"] = 1
            origins["quantity"] = "仅列单位"
        result = engine.encode(action, defaults, rules)
        # ZEN deliberately keeps an inference in candidates, even for a unique match.
        # It stays provisional: never promote it to a confirmed or manually pinned code.
        code = result["code"]
        if not code and result["status"] == "待确认-补全" and len(result["candidates"]) == 1:
            code = result["candidates"][0]
        if not _ALLOWED.fullmatch(code) or code not in rules["编码"]["允许清单"]:
            return
        sources = parameters.provenance(action, result, origins)
        if u.get("unitOnly"):
            main["quantity"] = None
        prop["units"].append(
            {
                "input": main,
                "code": code,
                "parameters": result["parameters"],
                "quantity": result["quantity"],
                "frequency": result["frequency"],
                "parameterSources": sources,
                "originalEvidence": evidence,
                "semanticActionIds": eventids,
                "ruleIds": result["ruleIds"],
                "sourceText": phrase,
                "standardDescription": desc,
                "trace": {"events": events, "relation": "内置参考"},
                "suppliedStep": seg.get("stepId"),
                "unitOnly": bool(u.get("unitOnly")),
                "inferred": sorted(inferred),
                "codingUnit": {"decision": "内置同句" if exact else "相似结构", "basis": prop["review"]},
            }
        )
    return prop


def attach(result, rules, defaults, profiles):
    if (
        "referencePlans" in result
        or not result.get("sourceMap")
        or result.get("mode") != "local"
        or result.get("diagnostics", {}).get("cancelled")
    ):
        return
    segments = {s["id"]: s for s in result["segments"]}
    index = defaultdict(list)
    for e in result.get("semanticActions", ()):
        index[e["sourceSegmentId"]].append(e)
    byseg = defaultdict(list)
    for r in result.get("rows", ()):
        for sid in r["input"]["segmentIds"]:
            byseg[sid].append(r)
    plans = []
    errors = 0
    for scope, match in _scopes(result):
        try:
            connected = {id(r): r for s, _ in scope.children for r in byseg.get(s["id"], ())}
            proposal = _make(
                scope, match, index, connected.values(), segments, rules, defaults, profiles
            )
            if proposal:
                plans.append(proposal)
        except (ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError):
            errors += 1
    result["referencePlans"] = plans
    if errors:
        result["diagnostics"]["referenceErrors"] = errors
