"""Prove a segment can stay local using the audited event-to-unit mapping.

This layer only decides whether another semantic reading is useful. It never
edits a fact, assigns an MTM family, fills a parameter or approves a candidate.
"""

import re
from collections import Counter

from . import lexicon
from .distribution import BULK, EACH, PIECES, material
from .learning_apply import LOCAL, MEASUREMENT, learning_support, record_shortcut
from .physical import _ACQUIRE
from .roles import first_predicate, noun, patient
from .semantic import (
    BODY, CHECK, CONTROL, HAND, PICK, PLACE, PRESS, WAIT, Z, _clean, _NEW_GOAL,
)
from .semantic_facts import COUNT, NUM, number
from .sequence import refers

# Only allow unpriced metadata when the assembler attached it to a real row.
# A broad prefix such as “距离” must not hide another predicate.
_FACTOR = re.compile(
    r"\s*(?:(?:放置精度|精度|抓取难度)[为:：= ]*(?:紧密|松弛|大约|容易|困难|满手)|"
    r"容易抓取|抓取容易|抓取困难|混放)\s*"
)
_COMPLEX = re.compile(
    r"一边|同时|同步|左右手|双手|两手|轮流|换手|递给|交给|交接|各自|"
    r"反复|连续|多次|重复|往复|未能|试图|必要时|可能|或者|并非|并不|"
    r"以便|为了|用于|用作|直至|直到|使其|引导|携带|手持工具|机器人"
)
_OTHER_ROLE = re.compile(r"并|随后|然后|接着|进行|再将|再把|或者|以及|[、与和及]")
_BODY_LOAD = re.compile(r"携|携带|抱|提着|拿着|推着|拉着|搬运|扛|抬着|持有|推车")
_SINGLE = re.compile(rf"({NUM})\s*次")


def _literal(event, field, expected):
    raw = event[field]
    if not raw:
        return not expected
    if not expected or expected not in event["quote"] or refers(raw):
        return False
    return raw == expected or patient(noun(_clean(raw))) == expected


def _audited(row):
    a = row["input"]
    family = row["actionFamily"]
    if (
        a["evidence"] != "explicit"
        or not family
        or a["tool"]
        or a["parallelGroup"]
        or a["repeatRole"]
        or a["suggestions"]
        or row["audit"]["checks"]["原文证据"] != "已定位"
    ):
        return False
    if (
        family == "K"
        and a["verb"] == "行走"
        and a["quantity"] is None
        and len(row["alternatives"]) == 1
        and row["alternatives"][0]["family"] == "K"
        and not row["alternatives"][0]["selectable"]
    ):
        # Missing metres are a site measurement. Keep the conditional candidate.
        return all(i["status"] == "缺少必要参数" for i in row["audit"]["issues"])
    return bool(
        (row["code"] or family == "PROC")
        and not row["audit"]["issues"]
        and not row["alternatives"]
    )


def _one_action(row, event, learned):
    a, family = row["input"], row["actionFamily"]
    k, verb = event["actionConcept"], event["originalVerb"]
    missing = set(event["unresolvedFields"])
    if learned:
        missing.discard("学习词义适用性")
    if event["linkBasis"] or refers(event["object"]):
        return False
    if family == "K":
        return bool(
            k == "body"
            and not missing
            and (body := first_predicate(BODY, event["quote"]))
            and body[0] == verb
            and not _BODY_LOAD.search(event["quote"])
            and (not a["target"] or a["target"] in event["quote"])
        )
    if family == "PROC":
        return k == "process" and not missing and bool(re.fullmatch(WAIT, verb))
    obj = a["object"]
    if (
        not obj
        or not event.get("objectId")
        or not _literal(event, "object", obj)
        or _OTHER_ROLE.search(obj)
        or not _literal(event, "sourceLocation", a["origin"])
        or not _literal(event, "targetLocation", a["target"])
    ):
        return False
    if family == "VA":
        return bool(
            k == "inspect"
            and not missing
            and re.fullmatch(CHECK, verb)
            and a["parameters"].get("类型") == "独立视力控制"
            and not re.search(r"对准|对齐|分析|计算|多处|逐项", event["quote"])
        )
    if family == "B":
        return bool(
            k == "control"
            and not missing
            and re.fullmatch(PRESS, verb)
            and len(re.findall(CONTROL, obj)) == 1
            and not a["target"]
            and a["parameters"].get("类型") != "组合"
            and verb not in ("松开", "释放", "解除")
        )
    if family == "Z":
        return bool(
            k == "force"
            and not missing
            and re.fullmatch(Z, verb)
            and a["parameters"].get("类型") == "一个动作"
            and not set(event["hypotheses"]) & {"place", "assemble", "control", "tool"}
        )
    if family == "A" and k == "acquire" and not a["target"]:
        return bool(
            missing <= {"是否连续移放"}
            and (learned or re.fullmatch(PICK + "|" + _ACQUIRE, verb))
            and not re.search(PLACE, obj)
            and not set(event["hypotheses"]) & {"hold", "tool", "force", "assemble"}
        )
    if family == "P" and k in ("place", "move") and a["target"]:
        return bool(
            missing <= {"前置控制权"}
            and (learned or re.fullmatch(PLACE, verb))
            and not _OTHER_ROLE.search(a["target"])
            and not set(event["hypotheses"]) & {"force", "assemble", "transfer"}
        )
    return False


def _continuous(row, events, states, reviewed):
    """One patient, one hand, one destination and no loss of control."""
    a = row["input"]
    first, last = events[0], events[-1]
    path = tuple(e["actionConcept"] for e in events)
    oid = first["objectId"]
    if (
        not oid
        or not a["object"]
        or not a["target"]
        or not _literal(first, "object", a["object"])
        or not _literal(first, "sourceLocation", a["origin"])
        or not _literal(last, "targetLocation", a["target"])
        or _OTHER_ROLE.search(a["object"] + a["target"])
        or last["actionConcept"] not in ("place", "move")
        or row["codingUnit"]["decision"] != "合并"
        or path[0] != {"A": "acquire", "P": "hold"}.get(row["actionFamily"])
        or not set(path[1:-1]) <= {"move", "orient", "hold"}
        or (not reviewed and (len(path) != 2 or (
            path[0] == "hold" and a["method"] != "已持有"
        )))
    ):
        return False
    for i, e in enumerate(events):
        if (
            e["objectId"] != oid
            or e["targetLocation"] and e["targetLocation"] != a["target"]
            or set(e["hypotheses"]) & {"force", "assemble", "transfer", "tool"}
            or set(e["unresolvedFields"]) - {"对象", "是否连续移放", "学习词义适用性"}
            or i and e["sourceLocation"]
        ):
            return False
        if not i:
            continue
        if refers(e["object"]):
            if not reviewed:
                return False
        elif e["object"] and not _literal(e, "object", a["object"]):
            return False
        before = states.get(e["stateBefore"], {})
        if (
            not before.get("gripped")
            or before.get("released")
            or before.get("interrupted")
            or before.get("uncertainty")
            or e["stateBefore"] != events[i - 1]["stateAfter"]
        ):
            return False
    return True


def _visual_result(row, group):
    """Require the assembler to have tied this outcome to one visual decision."""
    a = row["input"]
    if row["actionFamily"] != "VA" or len(group) != 2 or not a["method"]:
        return False
    first, outcome = group
    return bool(
        row["codingUnit"]["decision"] == "合并"
        and _one_action(row, first, False)
        and outcome["actionConcept"] == "inspect"
        and outcome["originalVerb"] != first["originalVerb"]
        and outcome["quote"].strip() == a["method"]
        and outcome["object"]
        and not outcome["targetLocation"]
        and not outcome["unresolvedFields"]
        and not outcome["linkBasis"]
        and not _OTHER_ROLE.search(outcome["object"])
        and first["evidenceSpan"][1] <= outcome["evidenceSpan"][0]
    )


def _distributed(row, group, text):
    """Verify an already-priced, explicitly itemwise transfer.

    Goods, cycles and target counts are separate evidence. One cue on a
    downstream placement is insufficient proof of repeated acquisitions.
    Never infer an execution count from this gate.
    """
    if (
        len(group) != 2
        or row["actionFamily"] != "A"
        or BULK.search(text)
        or re.search(COUNT, text)
    ):
        return False
    first, last = group
    acquire = first["actionEvidence"]["quote"]
    destination = last["actionEvidence"]["quote"]
    count, _ = material(acquire, row["input"]["object"])
    if (
        not count or count <= 1 or not count.is_integer()
        or count != row["quantity"] or count != row["input"]["quantity"]
        or not EACH.search(acquire) or not EACH.search(destination)
        or first["actionEvidence"]["end"] > last["actionEvidence"]["start"]
    ):
        return False
    # Retain the row's conditional status. A contradictory number of target
    # positions or any third count must go to the semantic path.
    pieces = list(PIECES.finditer(text))
    return (
        len(list(PIECES.finditer(acquire))) == 1
        and len(pieces) == 1 + len(list(PIECES.finditer(destination))) <= 2
        and all(number(m[1]) == count for m in pieces)
    )


def _prior_agrees(actions, states):
    """A case cannot silently inherit control from another part of the job."""
    initial = actions[0]
    before = states.get(initial.get("stateBefore"), {})
    if not before or before.get("uncertainty") or before.get("interrupted"):
        return False
    hands = {e["hand"] for e in actions if e["hand"]}
    held = set(before.get("hands", [])) - {"未指明"}
    return (
        len(hands) <= 1
        and (not held or not hands or held == hands)
        and not (initial["actionConcept"] == "acquire" and before.get("gripped"))
        and not (initial["actionConcept"] in ("move", "place") and before.get("released"))
    )


def classify_segment(segment, events, rows, states, *, decision=None):
    """Return the outstanding semantic question, or an empty reason."""
    sid, raw = segment["id"], segment["text"]
    if any(e["executionStatus"] in ("条件", "不确定") for e in events):
        return "执行条件待判定"
    active = [e for e in events if e["executionStatus"] == "完成"]
    if not rows and not active:
        return "" if events else "原文缺少可靠的动作证据"
    if not rows or not active:
        return "缺少经审核的动作与计码单元对应关系"
    hands = {h for h in (segment.get("hand"), *re.findall(HAND, raw)) if h}
    hands.update(e["hand"] for e in active if e["hand"])
    if (
        _COMPLEX.search(raw)
        or len(hands) > 1 or any(h not in {"左手", "右手"} for h in hands)
        or any(e["parallelGroup"] or e.get("componentLink") for e in events)
    ):
        return "多手协作、执行方式或目的待核实"
    # A tool word inside the terminal location of a measured walk
    # does not establish handling. Any other tool relation still needs review.
    destination = (rows[0]["input"]["target"] if len(rows)==len(active)==1
                   and active[0]["actionConcept"]=="body" else "")
    if any(e["tool"] or e.get("toolObjectId") for e in events) or any(
        h["slot"]=="TOOL" and h["primary"] and not (
            destination and raw.count(destination)==1 and
            raw.index(destination)<=h["start"]<h["end"]<=raw.index(destination)+len(destination))
        for h in lexicon.match(raw)
    ):
        return "工具身份与取用关系待核实"
    if any(not _audited(r) for r in rows):
        return "计码依据、类别或拆合仍需核对"
    if any(not _SINGLE.fullmatch(m[0]) or number(m[1]) != 1 for m in re.finditer(COUNT, raw)):
        return "次数或执行周期待核实"

    # Match *each* priced action to its own literal evidence. A valid code on
    # another event must not hide a missed predicate or an unresolved noun.
    links = Counter(k for r in rows for k in r["semanticActionIds"])
    actions = []
    for e in active:
        if links[e["actionId"]] != 1:
            return "存在遗漏或重复对应的动作"
        if MEASUREMENT.fullmatch(e["quote"]) or _FACTOR.fullmatch(e["quote"]):
            continue
        if (
            not e["originalVerb"]
            or e["originalVerb"] not in e["quote"]
            or not e.get("actionEvidence")
            or e["actionConcept"] == "unknown"
            or e["condition"]
            or e["force"] and e["actionConcept"] != "control"
            or e.get("evidenceStatus") != "完成"
        ):
            return "实际动作、受事或独立施力待判定"
        actions.append(e)

    repeated = bool(EACH.search(raw)) or any(number(m[1]) != 1 for m in PIECES.finditer(raw))
    if repeated and (len(rows) != 1 or not _distributed(rows[0], actions, raw)):
        return "需区分物料件数、抓取批次和执行次数"
    support = learning_support(sid, actions)
    if support and any(
        value and all(value not in (e["object"], e["sourceLocation"], e["targetLocation"]) for e in actions)
        for value in (segment.get("material"), segment.get("equipment"))
    ):
        return "物料或工装标注与已审核语义不一致"
    lexical = {key for key, guard in support.items() if guard in LOCAL}
    relations = set(support) - lexical
    used = set()
    prior_objects = set()
    visual = False
    for row in rows:
        group = [e for e in actions if e["actionId"] in row["semanticActionIds"]]
        if not group:
            return "计码单元没有独立的原文动作"
        objects = {e["objectId"] for e in group if e["objectId"]}
        if not prior_objects.isdisjoint(objects):
            return "同一对象的操作边界待核实"
        prior_objects.update(objects)
        senses = {
            e["provenance"]["actionConcept"].removeprefix("学习词义 · ")
            for e in group
            if e["provenance"]["actionConcept"].startswith("学习词义 · ")
        }
        if not senses <= lexical:
            return "学习词义的应用条件与当前动作不完全一致"
        if senses and not _prior_agrees(group, states):
            return "已审词义与起始控制状态不一致"
        if len(group) == 1:
            if not _one_action(row, group[0], bool(senses)):
                return "动作目的或对象角色待核实"
        elif (
            len(rows) != 1
            or _NEW_GOAL.search(raw)
            or re.search(r"[。；;！？\n]", raw[group[0]["evidenceSpan"][0] : group[-1]["evidenceSpan"][1]])
            or any(e["executionStatus"] != "完成" for e in events)
        ):
            return "存在独立目的或控制中断"
        elif _visual_result(row, group):
            visual = True
        elif not _continuous(row, group, states, False):
            if (
                not relations
                or not _prior_agrees(group, states)
                or not _continuous(row, group, states, True)
            ):
                return "连续操作的对象、手别或控制关系待核实"
            used.update(relations)
        used.update(senses)
    if used:
        record_shortcut(sid, used)
    if decision is not None:
        reason = (
            "已审案例与当前对象、动作及控制关系一致，按本次参数重算" if used else
            "前后均有逐件操作证据，按物料件数计次" if repeated else
            "观察与结果归属同一视觉判断" if visual else
            "同物连续控制，仅有一个目标位置" if len(actions) > 1 and len(rows) == 1 else
            "各动作均有独立证据和规则依据" if len(rows) > 1 else
            "动作、对象与计码依据一致"
        )
        decision.update(level=2 if used else 1, reason=reason)
    return ""
