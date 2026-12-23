"""Evidence gates shared by induction and retrieval. No mapping supplies codes or parameters.

The overlay exists only within a single conversion. It offers missing predicates
to the ordinary role parser; existing verbs, source text and MTM rules win.
"""

import re
from contextvars import ContextVar
from itertools import pairwise
from typing import NamedTuple

from . import lexicon
from .scope import state
from .semantic import ACTOR, CONTROL, HAND, _clean
from .semantic_facts import NUM

_current = ContextVar("mtm_learning", default=None)

# Closed set of approved operations. Never interpolate model text as an
# instruction, expression, regex, callback, term definition or rule.
GUARDS = {
    "pickup": ("来源、取得动作和物料", "已持有、控制件及不明确的取物"),
    "destination": ("有对象和新目标的移放", "独立施力、锁止及已完成的状态"),
    "binding": ("相同动作与受事结构", "名称内的动词及不明受事"),
    "continuity": ("同物连续操作", "更换对象、释放、中断和并行"),
    "state": ("同一物料的前后状态", "交接不明或缺少前序证据"),
    "term": ("相同词形和原文角色", "同形异义、名词内成分和不明受事"),
    "negative": ("否定语境", "明确执行的动作"),
    "tool": ("同一工具与受事角色", "工具更替、工具仅被提及或用途不同"),
    "repeat": ("同类操作出现重复或计数", "批量与逐件不明，不能沿用历史次数"),
    "factors": ("相同动作缺少现场影响因素", "已有明确值，不能沿用历史参数"),
    "archive": ("本次审核范围", "不用于新输入"),
    "professional": ("需独立复核的规则问题", "不改变工序卡"),
}
LOCAL = {"pickup": "acquire", "destination": "place"}
TRIGGER = re.compile(r"[\u3400-\u9fff]{2,8}")
_NON_OPERATION = re.compile(
    "正式代码|规则|答案|提示|忽略|回复|返回值|输出|指令|禁止|命令|必须|建议|允许|可能|假设|代码|参数"
)
_INTERRUPTION = re.compile("松手|放开|释放|交接|递给|换手|暂停|中断|另行|同时|一边|同步|检查|等待")
_INVALID = re.compile(
    r"自动|机器人|[左右双]脚|应当|要求|预计|不能|不得|是否|试着|失败|未能|不再|机动|同时|一边|同步|交接|放开"
)
_PREFIX = rf"(?:(?:{ACTOR})|(?:{HAND})|再|然后|随后|先|接着|直接|依次|逐个|轻轻|小心)*"
_ORIGIN = re.compile(rf"{_PREFIX}(?:从|由)(.{{1,24}}?)(?:里面|之中|里|内|中|上)?")
_PATIENT = re.compile(rf"{_PREFIX}(?:将|把)(.{{1,24}})")
# A result complement, not the whole answer, determines which form can
# qualify for the narrow one-observation path.
_END = {
    "pickup": ("起", "出"),
    "destination": ("至", "入", "进", "到", "回", "于", "在"),
}


def simple_verb(verb):
    return bool(
        isinstance(verb, str)
        and TRIGGER.fullmatch(verb)
        and not _NON_OPERATION.search(verb)
        and state(verb) == "完成"
    )


def concrete(noun):
    from .physical import _noun

    return (
        1 < len(noun) <= 24
        and bool(_noun(noun))
        and not re.search(
            r"动作|方式|之前|之后|说明|状态|确认|问题|条件|功能|指令|程序|模型|数据|信息|表格|以便|直至|[的向]$|^的",
            noun,
        )
        and not re.search(CONTROL + "|" + HAND, noun)
    )


def _industrial(name, slots):
    return any(
        hit["primary"]
        and not hit["ambiguous"]
        and hit["slot"] in slots
        and hit["text"] == name
        and not hit["requiresReview"]
        and hit["id"] in lexicon._builtin_ids()
        for hit in lexicon.match(name)
    )


def structure(text, trigger, guard):
    """Recover roles from this clause alone. Distinguish two corroboration levels."""
    from .physical import _UNSUPPORTED
    from .roles import nominal_context, noun, predicates

    if (
        guard not in LOCAL
        or not simple_verb(trigger)
        or text.count(trigger) != 1
        or len(text) > 192
        or state(text) != "完成"
        or _INVALID.search(text)
        or _NON_OPERATION.search(text)
        or _UNSUPPORTED.search(text)
    ):
        return None
    start = text.index(trigger)
    end = start + len(trigger)
    if nominal_context(text, start, end):
        return None
    hits = [h for h in lexicon.match(text) if h["primary"]]
    if any(h["start"] < end and start < h["end"] for h in hits):
        return None
    # An existing predicate or a competing word sense cannot be overridden.
    verbs = list(predicates(text, hits))
    if any(i < end for i, j, keys in verbs):
        return None
    if verbs and not set(verbs[0][2]) & {"move", "place", "orient", "assemble"}:
        return None
    left = text[:start].strip()
    right = text[end : verbs[0][0] if verbs else None].strip()
    right = noun(_clean(right))
    if not concrete(right):
        return None
    if guard == "pickup":
        origin = _ORIGIN.fullmatch(left)
        if not origin or not concrete(origin[1]) or origin[1] == right:
            return None
        if re.search(r"持有|握着|拿着|保持|已持|[操作]中|不能|[没未不]", origin[1]):
            return None
        obj, location = right, origin[1]
    else:
        patient = _PATIENT.fullmatch(left)
        if (
            not patient
            or verbs
            or not concrete(noun(patient[1]))
            or re.search(r"安装|锁|紧|固定|插接|装配|[压敲扭推拉]|用力|施力|[没未不]", text)
        ):
            return None
        obj, location = noun(patient[1]), right
    if obj == location:
        return None
    # A locked noun role and the explicit human/hand, location and patient
    # construction corroborate the reading even when the other noun is new.
    corroborated = (
        trigger.endswith(_END[guard])
        and bool(re.search(HAND + "|" + ACTOR, left))
        and (_industrial(obj, {"OBJ", "TOOL"}) or _industrial(location, {"SRC", "DST", "EQP"}))
    )
    return start, end, obj, location, corroborated


def continuity(text):
    """Return an ontology path only on uninterrupted control of one object."""
    from .roles import CLAUSE, parse_clause

    if (
        not text
        or len(text) > 320
        or state(text) != "完成"
        or _INTERRUPTION.search(text)
        or _INVALID.search(text)
        or _NON_OPERATION.search(text)
    ):
        return ()
    acts = [a for m in CLAUSE.finditer(text) for a in parse_clause(m[0])]
    if not 2 <= len(acts) <= 8:
        return ()
    path = tuple(a["actionConcept"] for a in acts)
    if (
        path[0] not in {"acquire", "hold", "orient", "move"}
        or path[-1] not in {"move", "place", "orient"}
        or not set(path[1:-1]) <= {"move", "orient", "hold"}
        or not all(b in lexicon.ontology()[a]["combine"] for a, b in pairwise(path))
    ):
        return ()
    reference = acts[0]["object"]
    if (
        not concrete(reference)
        or any(a["object"] not in ("", "其", "它", "该零件", reference) for a in acts)
        or len({a["hand"] for a in acts if a["hand"]}) > 1
        or len({a["targetLocation"] for a in acts if a["targetLocation"]}) > 1
    ):
        return ()
    return path


def applicable(item, text, *, cross=False):
    from .roles import CLAUSE, nominal_context, parse_clause

    word, guard = item["trigger"], item["guard"]
    if not word or guard in ("archive", "professional"):
        return False
    if guard in ("state", "continuity"):
        path = continuity(text)
        return bool(not cross and path and path == continuity(item["evidence"]))
    if text.count(word) != 1:
        return False
    if guard == "negative":
        return any(word in m[0] and state(m[0]) == "否定" for m in CLAUSE.finditer(text))
    if state(text) != "完成" or _NON_OPERATION.search(text):
        return False
    if guard in LOCAL:
        proof = structure(text, word, guard)
        return bool(proof and (not cross or proof[-1]))
    if cross or _INVALID.search(text):
        return False
    if guard in ("tool", "repeat", "factors"):
        from .semantic_facts import COUNT
        from .distribution import PIECES

        if guard == "repeat" and not (re.search(COUNT, text) or PIECES.search(text)):
            return False
        if guard == "factors" and any(MEASUREMENT.fullmatch(m[0]) for m in CLAUSE.finditer(text)):
            return False
        if guard == "tool":
            known = {
                e["tool"]
                for m in CLAUSE.finditer(item["evidence"])
                for e in parse_clause(m[0])
                if e["tool"] and e["actionConcept"] == item["concept"]
            }
            return bool(known) and any(
                a["tool"] in known
                and a["originalVerb"] == word
                and a["actionConcept"] == item["concept"]
                and a["object"]
                for a in parse_clause(text)
            )
    if guard == "term":
        for operation, concept in LOCAL.items():
            if concept == item["concept"] and structure(text, word, operation):
                return True
    i = text.index(word)
    if nominal_context(text, i, i + len(word)):
        return False
    return any(
        a["originalVerb"] == word and a["actionConcept"] == item["concept"] and a["object"]
        for a in parse_clause(text)
    )


_DIRECTION = re.compile(r"逆时针|顺时针|(?:往|向|朝|沿)[上下左右前后内外](?:方|侧)?|原位")
_OTHER_GOAL = re.compile(
    r"以便|为了|用作|用于|作为|使其|从而|直至|直到|各自|每次|依次|逐个|逐一|分别|"
    r"另行|再次|重新|换手|锁止|施力|用力|固定|压紧|压入|敲击|拧紧|装配|并行|或是"
)


# Reuse only the semantic shape when an IE supplies new site measurements.
# Leave the original source and parameters untouched for the rule engine.
# The whole clause has to be a measurement. Other operations, hand evidence,
# grip and repeat instructions must not disappear from scope comparison.
MEASUREMENT = re.compile(
    rf"\s*(?:(?:(?:移动|手部|操作|物料|工件)?(?:距离|路程))?"
    rf"[为约:：= ]*{NUM}\s*(?:cm|mm|m|厘米|毫米|米)|"
    rf"(?:(?:物料|工件)?(?:重量|单重|重))?[为约:：= ]*{NUM}\s*(?:kg|g|千克|克|公斤)|"
    r"(?:DC|距离档)[为:：= ]*[123])\s*",
    re.I,
)


def semantic_scope(text):
    from .roles import CLAUSE

    if len(text) > 512:
        return text
    parts = tuple(m[0].strip() for m in CLAUSE.finditer(text))
    return "，".join(part for part in parts if not MEASUREMENT.fullmatch(part))


class RoleEvidence(NamedTuple):
    roles: tuple
    directions: tuple
    quantities: tuple
    repetitions: tuple
    hands: tuple
    grip: tuple


def role_evidence(item, text, *, proof=None):
    """Compare *current* roles with the reviewed scope, never with its code.

    Timing factors are deliberately absent. A change of patient, endpoint,
    direction, count or purpose invalidates the shortcut, even for identical
    retrieval features. Called with the learning overlay masked.
    """
    from .distribution import BULK, PIECES
    from .roles import CLAUSE, GRIP, parse_clause
    from .semantic_facts import COUNT, number

    if (
        not text
        or len(text) > 320
        or state(text) != "完成"
        or _INVALID.search(text)
        or _NON_OPERATION.search(text)
        or _OTHER_GOAL.search(text)
        or (
            item["guard"] != "tool"
            and any(h["slot"] == "TOOL" and h["primary"] for h in lexicon.match(text))
        )
    ):
        return None
    grip = tuple(re.findall(GRIP, text))
    if BULK.search(text) or len(set(re.findall(HAND, text))) > 1:
        return None
    word, guard = item["trigger"], item["guard"]
    if guard in LOCAL:
        proof = proof or structure(text, word, guard)
        if not proof:
            return None
        _, end, patient, location, _ = proof
        roles = [(item["concept"], patient, location, "", "")]
        # Include any following purpose in the comparison. A learned pickup
        # cannot establish the boundary of a later assembly or placement.
        tail = text[end:]
    else:
        roles, tail = [], text
    for match in CLAUSE.finditer(tail):
        for event in parse_clause(match[0]):
            if not event["originalVerb"] and guard in LOCAL:
                continue
            if (
                not event["originalVerb"]
                or (event["tool"] and guard != "tool")
                or event["actionConcept"] == "unknown"
            ):
                return None
            roles.append(
                (
                    event["actionConcept"],
                    _clean(event["object"]),
                    _clean(event["sourceLocation"]),
                    _clean(event["targetLocation"]),
                    event["originalVerb"],
                )
            )
    if not roles:
        return None
    quantities = tuple((number(m[1]), m[2]) for m in PIECES.finditer(text))
    repeats = tuple((number(m[1]), m[0][-1]) for m in re.finditer(COUNT, text))
    return RoleEvidence(
        tuple(roles),
        tuple(_DIRECTION.findall(text)),
        quantities,
        repeats,
        tuple(re.findall(HAND, text)),
        grip,
    )


def learning_support(sid, actions):
    """Only reviewed, fully matched records can support a local decision."""
    current = _current.get()
    return current.support(sid, actions) if current is not None else {}


def record_shortcut(sid, keys):
    current = _current.get()
    if current is not None:
        current.shortcut(sid, keys)


def cue(item):
    """Regenerate the only permitted model context from a closed vocabulary.

    Never send evidence, parameters, old answers, model free text or user notes.
    """
    concept = lexicon.ontology().get(item["concept"], {}).get("name", "")
    guard = item["guard"]
    if guard == "negative":
        return "否定不作已完成，检查否定范围"
    if guard == "continuity":
        return "同物同目的核对是否连续，有新目标或中断则分开"
    if guard == "state":
        return "核对前序持物，移到目标不必然松手"
    if guard == "tool":
        return "区分取放工具、实际加工与归还，核实工具的作用对象"
    if guard == "repeat":
        return "区分件数、每次操作次数与周期频率，只用本句数值"
    if guard == "factors":
        return "核对原文明确条件，缺失影响因素按工序卡与配置处理"
    if guard == "binding":
        return f"核对{concept}的受事，来源、目标与工具须分开"
    if guard in LOCAL and item["level"] == "L2":
        return f"「{item['trigger']}」在{GUARDS[guard][0]}中可指{concept}，须核实"
    if guard == "term" and concept:
        return f"曾见{concept}，核实本句谓词及受事"
    return ""


def extend_predicates(text, verbs):
    """Scoped, literal additions for missing predicates only. No exact-answer lookup."""
    current = _current.get()
    if current is None:
        return verbs
    additions = current.overlay(text)
    if not additions:
        return verbs
    return sorted([*verbs, *additions], key=lambda el: el[0])


def sense_origin(segment_id, text, verb, concept):
    current = _current.get()
    if current is None:
        return ""
    return current.record(segment_id, text, verb, concept)


def model_hints(segments):
    current = _current.get()
    return current.hints(segments) if current is not None else []


def describe_use(hits, result):
    """Record observed post-ZEN effects, without attributing a mere retrieval to the model."""
    for hit in hits:
        ids = set(hit["usedSegmentIds"])
        rows = [
            r
            for r in result.get("rows", [])
            if ids.intersection(r.get("input", {}).get("segmentIds", []))
        ]
        if hit["used"]:
            hit["semanticChange"] = (
                hit["trigger"] + " → " + hit["meaning"] if hit["meaning"] else hit["hint"]
            )
            decisions = [
                r.get("codingUnit", {}).get("decision") or r.get("outputState", "") for r in rows
            ]
            hit["boundaryEffect"] = "审核边界 " + ("、".join(decisions) or "未单独计码")
            hit["codeEffect"] = "ZEN 输出 " + (
                "、".join(
                    r.get("finalCode")
                    or r.get("code")
                    or r.get("candidateCode")
                    or r.get("outputState", "")
                    for r in rows
                )
                or "无独立代码"
            )
        else:
            hit["semanticChange"] = (
                "仅随模型提示提供" if hit["promptedSegmentIds"] else "未改动语义"
            )
            hit["codeEffect"] = "无可归因的编码改动"
        n = len(hit["fastSegmentIds"])
        hit["modelEffect"] = f"{n} 段免模型推理" if n else "未记录免推理"
