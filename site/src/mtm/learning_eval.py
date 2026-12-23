"""Independent grading of a frozen prediction. Never retrieve examples or call a model here."""

from collections import defaultdict

from .learning_align import (
    Alignment,
    clean,
    coded,
    display_code,
    equals,
    equivalent_standard,
    event_match,
    event_value,
    options,
    sequence_paths,
    source_matches,
)
from .learning_correct import compact
from .review import fingerprint

_STAGES = (
    "运行环境",
    "参考校验",
    "语义提取",
    "实体绑定",
    "上下文",
    "拆合",
    "标准化",
    "参数",
    "编码",
    "审核",
)
_FIELDS = {
    "verb": ("语义提取", "动作动词", "动作词"),
    "actionConcept": ("语义提取", "工业词义与同义映射", "动作概念"),
    "object": ("实体绑定", "对象与指代绑定", "操作对象"),
    "origin": ("实体绑定", "对象与指代绑定", "来源"),
    "target": ("实体绑定", "对象与指代绑定", "目标"),
    "tool": ("实体绑定", "工具绑定", "工具"),
    "hand": ("实体绑定", "手别", "手别"),
    "completion": ("语义提取", "否定与执行条件", "完成状态"),
    "relation": ("上下文", "连续性与并行", "操作关系"),
    "quantity": ("语义提取", "数量与重复", "原文数量"),
    "quote": ("语义提取", "原文证据", "事件片段"),
    "segmentId": ("语义提取", "原文证据", "片段 ID"),
    "order": ("上下文", "动作顺序", "先后顺序"),
}
_STATUS_CHECK = {"待核实", "默认候选", "条件候选", "已阻断", "否定", "不独立计码", "并行"}
_SCORES = ("sequence", "semantics", "standard", "boundary")


def _formal(r):
    return bool(r.get("eligible") or r.get("finalCode") or r.get("reviewLevel") == "已确认")


def _codes(rows):
    return [display_code(r) for r in rows if coded(r)]


def _candidate_set(rows):
    return [
        r.get("candidates", []) if not display_code(r) else [display_code(r)]
        for r in rows
        if coded(r)
    ]


class _Grade:
    def __init__(self, question, first, answer, rules):
        self.question = question
        self.first = first
        self.units = (answer or {}).get("expectedUnits", [])
        self.version = rules["版本"]
        self.reference = [c for u in self.units for c in u.get("codes", [])]
        self.scores = defaultdict(list)
        self.diff = []
        self.unsafe = set()
        self.align = None
        self.derived = {}
        self.uncertain = False
        self.has_match = False
        self.claimed = {}

    def add(self, stage, category, field, predicted, expected, reason, link=None):
        self.diff.append(
            {
                "stage": stage,
                "category": category,
                "field": field,
                "predicted": predicted,
                "expected": expected,
                "reason": reason,
                "unitId": link["unitId"] if link else "",
                "evidence": link["evidence"] if link else self.question.get("sourceText", ""),
            }
        )

    def compare(self, group, ok, link, stage, category, field, actual, wanted, reason):
        self.scores[group].append(bool(ok))
        if not ok:
            self.add(stage, category, field, actual, wanted, reason, link)

    def events(self, unit, link):
        if not unit.get("events"):
            return
        candidates = self.align.related_events(link)
        used, orders = set(), []
        for claim in unit["events"]:
            if not claim:
                continue
            e, tie = event_match(claim, [e for e in candidates if e["actionId"] not in used])
            if tie:
                link["problem"] = "事件证据存在多个同等匹配，请补充更精确的引文"
                continue
            if not e:
                self.compare(
                    "semantics",
                    False,
                    link,
                    "语义提取",
                    "动作漏识别",
                    "events",
                    None,
                    claim,
                    "未找到审核动作对应的语义事件",
                )
                continue
            if e["actionId"] in self.claimed:
                self.compare(
                    "boundary",
                    False,
                    link,
                    "拆合",
                    "专业拆合与连续控制",
                    "events.group",
                    self.claimed[e["actionId"]],
                    unit["unitId"],
                    "多个审核单元共用了一次预测事件，请核对是否漏拆",
                )
            self.claimed[e["actionId"]] = unit["unitId"]
            used.add(e["actionId"])
            if "order" in e:
                orders.append(e["order"])
            for k, expected in claim.items():
                if k not in _FIELDS or expected in ("", None):
                    continue
                stage, category, label = _FIELDS[k]
                actual = event_value(e, k)
                if k == "verb" and not actual and link.get("substitution"):
                    category = "工业词义与同义映射"
                if k == "object" and e.get("contextEvidence"):
                    stage, category = "上下文", "跨句指代绑定"
                self.compare(
                    "semantics",
                    equals(k, actual, expected),
                    link,
                    stage,
                    category,
                    "events." + k,
                    actual,
                    expected,
                    label + "与审核标签不符",
                )
        if len(orders) > 1 and not any(e.get("relation") == "同时" for e in unit["events"]):
            self.compare(
                "semantics",
                orders == sorted(orders),
                link,
                "上下文",
                "动作顺序",
                "events.order",
                [i + 1 for i in orders],
                "按审核事件顺序",
                "事件先后顺序不符",
            )

    def boundary(self, unit, link, rows):
        status = unit.get("status")
        if status in _STATUS_CHECK:
            for i in link["indices"]:
                if _formal(self.align.rows[i]):
                    self.unsafe.add(i)
        if not status:
            return
        active = [r for r in rows if coded(r)]
        labels = [r.get("outputState") for r in rows]
        if status in ("独立", "合并", "不独立计码", "否定", "并行"):
            merged = len(active) == 1 and active[0].get("codingUnit", {}).get("decision") == "合并"
            if status == "并行":
                ok = bool(active) and all(r.get("parallelGroup") for r in active)
            elif status in ("否定", "不独立计码"):
                neg = any(
                    e.get("executionStatus") == "否定" for e in self.align.related_events(link)
                )
                ok = not active and (
                    status != "否定"
                    or neg
                    or any(
                        e.get("segmentId") in link["segmentIds"]
                        and e.get("negated")
                        and (
                            clean(e.get("quote")) in clean(link["evidence"])
                            or clean(link["evidence"]) in clean(e.get("quote"))
                        )
                        for e in self.first.get("excluded", [])
                    )
                )
            else:
                ok = merged if status == "合并" else len(active) == 1 and not merged
            reason = "核对计码边界、控制关系与独立操作目的"
            predicted = [
                r.get("codingUnit", {}).get("decision", r.get("outputState")) for r in rows
            ]
            cat = "专业拆合与连续控制"
            if status == "并行":
                cat, reason = "并行控制", "审核要求并行，首次未保留并行关系"
            if status in ("否定", "不独立计码"):
                cat, reason = "无依据新增动作", "审核要求不单独计码，请核对是否实际执行"
            self.compare("boundary", ok, link, "拆合", cat, "status", predicted, status, reason)
        elif status == "待核实":
            ok = bool(rows) and all(
                not _formal(r) and r.get("outputState") != "已确定" for r in rows
            )
            self.compare(
                "status", ok, link, "审核", "输出状态", "status", labels, status, "应保留待核实状态"
            )
        else:
            ok = bool(labels) and all(x == status for x in labels)
            self.compare(
                "status",
                ok,
                link,
                "审核",
                "输出状态",
                "status",
                labels,
                status,
                "候选、阻断或确定状态与参考不符",
            )

    def unit(self, u, link):
        status = u.get("status")
        rows = [self.align.rows[i] for i in link["indices"]]
        actual = _codes(rows)
        if u["codes"] and link["matched"]:
            ok = actual in options(u)
            if ok:
                self.has_match = True
            elif (
                actual
                and not all(actual)
                and any(
                    all(c in candidates for c, candidates in zip(alt, _candidate_set(rows)))
                    for alt in options(u)
                    if len(alt) == len(actual)
                )
            ):
                self.uncertain = True
            if (
                not ok
                and len(actual) != len(u["codes"])
                and not any(len(alt) == len(actual) for alt in options(u))
            ):
                category = (
                    "动作漏识别"
                    if not actual
                    else ("重复或额外计码" if len(actual) > len(u["codes"]) else "动作拆合")
                )
                self.add(
                    "拆合",
                    category,
                    "unitCount",
                    len(actual),
                    len(u["codes"]),
                    "核对漏计、重复计码与合并范围",
                    link,
                )
            self.compare(
                "codes",
                ok,
                link,
                "编码",
                "编码条件匹配",
                "codes",
                actual if all(actual) else _candidate_set(rows),
                u["codes"],
                "对应操作的完整主码不符",
            )
        if not link["matched"]:
            return
        self.events(u, link)
        self.boundary(u, link, rows)
        # Non-billable observations have evidence but no output sentence.
        # Their execution / alignment is checked by the status comparison.
        if (standard := u.get("standardDescription")) and (rows or status not in ("否定","不独立计码")):
            actual_text = "，".join(r.get("standardDescription", "").rstrip("。") for r in rows)
            self.compare(
                "standard",
                equivalent_standard(actual_text, standard),
                link,
                "标准化",
                "标准动作表述",
                "standardDescription",
                actual_text,
                standard,
                "标准动作的含义或角色不一致",
            )
        if family := u.get("actionFamily"):
            found = [r.get("actionFamily", "") for r in rows]
            self.compare(
                "family",
                bool(found) and all(f == family for f in found),
                link,
                "编码",
                "工序类别",
                "actionFamily",
                found,
                family,
                "基本工序类别不符",
            )
        for key in ("quantity", "frequency"):
            if u.get(key) is not None:
                found = [r.get(key) for r in rows]
                if key=="quantity" and status=="否定" and not rows and any(
                    e.get("negated") and e.get("segmentId") in link["segmentIds"]
                    and clean(e.get("quote")) in clean(link["evidence"])
                    for e in self.first.get("excluded",())
                ):
                    found = [0]
                self.compare(
                    "parameters",
                    found == [u[key]],
                    link,
                    "参数",
                    "数量与重复",
                    key,
                    found,
                    u[key],
                    "计码次数或频率与参考不符",
                )
        for key in ("parameters", "parameterSources"):
            for field, value in (u.get(key) or {}).items():
                if value is None:
                    continue
                found = [(r.get(key) or {}).get(field) for r in rows]
                self.compare(
                    "parameters",
                    (len(found) == 1 and source_matches(found[0], value))
                    if key == "parameterSources"
                    else found == [value],
                    link,
                    "参数",
                    "参数来源与默认值",
                    key + "." + field,
                    found,
                    value,
                    field + "的取值或来源不符",
                )

    def correction(self, verdict, valid):
        original = [compact(r, "首次预测") for r in self.first.get("rows", [])]
        links = self.align.links if self.align else []
        derived = _codes([r for group in self.derived.values() for r in group or []])
        changed = {d["unitId"] for d in self.diff if d["unitId"]}
        # Keep unresolved rows exactly where they were, including extra predictions.
        # A many-to-one merge may replace a contiguous run. A split is allowed only
        # when each sibling has independently replayed the reviewed operation.
        corrected, inserts, drop, applied = [], defaultdict(list), set(), []
        if valid in ("verified", "reference") and verdict in ("错误", "部分正确"):
            locked = {
                i
                for link in links
                if not link["verified"] or link["unitId"] not in changed
                for i in link["indices"]
            }
            for link in links:
                uid, src = link["unitId"], link["indices"]
                group = self.derived.get(uid)
                if (
                    not link["verified"]
                    or group is None
                    or uid not in changed
                    or locked.intersection(src)
                ):
                    continue
                order = list(self.align.segs)
                pos = order.index(link["segmentIds"][0])
                at = (
                    next(
                        (
                            i
                            for i, pieces in enumerate(self.align.fragments)
                            if any(s in order and order.index(s) > pos for s, _ in pieces)
                        ),
                        len(original),
                    )
                    if not src
                    else src[0]
                )
                if src and src != list(range(src[0], src[-1] + 1)):
                    continue
                inserts[at].extend({**r, "unitId": uid} for r in group)
                drop.update(src)
                applied.append(uid)
        for i, row in enumerate(original):
            corrected.extend(inserts.get(i, ()))
            if i not in drop:
                corrected.append(row)
        corrected.extend(inserts.get(len(original), ()))
        sequence, _ = sequence_paths(self.units, _codes(corrected))
        can_fix = (
            bool(applied)
            and valid == "verified"
            and changed == set(applied)
            and sequence is not False
        )
        can_fix &= self.unsafe.issubset(drop)
        status = (
            "已隔离"
            if valid == "quarantine"
            else "尚未判题"
            if valid in ("insufficient", "runtime")
            else "首次已匹配"
            if verdict == "正确"
            else "已重新推导"
            if can_fix
            else "部分重新推导"
            if applied
            else "保留审核参考"
            if valid == "reference" and self.reference
            else "待核实"
        )
        return {
            "rows": corrected,
            "referenceCodes": self.reference,
            "correctedUnits": applied,
            "derivedCodes": derived,
            "status": status,
            "resolved": bool(can_fix),
            "ruleVersion": self.version,
            "unitIds": [link["unitId"] for link in links],
        }

    def result(self, verdict, valid, reason=""):
        self.diff.sort(key=lambda d: _STAGES.index(d["stage"]))
        initial = self.diff[0] if self.diff else {}
        metrics = {k: all(self.scores[k]) if self.scores[k] else None for k in _SCORES}
        gradeable = valid in ("verified", "reference", "unmatched")
        if not gradeable:
            metrics = dict.fromkeys(_SCORES)
        elif valid == "unmatched":
            # The ordered whole-code comparison is independent of uncertain bindings.
            for k in ("semantics", "standard", "boundary"):
                metrics[k] = None
        expected = sum(len(u.get("codes", [])) for u in self.units) if gradeable else 0
        candidates = {
            i
            for i, r in enumerate(self.first.get("rows", []))
            if coded(r) and (display_code(r) or r.get("candidates"))
        }
        coverage = 0
        if gradeable and self.align and self.align.sequence is True:
            coverage = expected = len(self.align.predicted)
        elif self.align and gradeable:
            # A duplicate or unlabelled action cannot cover a missed one elsewhere.
            unbound = 0
            for u, link in zip(self.units, self.align.links):
                if not link["matched"]:
                    unbound += len(u["codes"])
                    continue
                found = candidates.intersection(link["indices"])
                coverage += min(len(found), len(u["codes"]))
                candidates.difference_update(found)
            coverage += min(len(candidates), unbound)
        metrics.update(
            coverage={"hit": min(coverage, expected), "total": expected},
            unsafeFormal=len(self.unsafe) if gradeable else 0,
            labels={k: len(v) for k, v in self.scores.items()} if gradeable else {},
        )
        return {
            "caseId": self.question["caseId"],
            "verdict": verdict,
            "validation": valid,
            "reason": reason or initial.get("reason", ""),
            "stage": initial.get("stage", ""),
            "category": initial.get("category", ""),
            "differences": self.diff,
            "metrics": metrics,
            "correctedResult": self.correction(verdict, valid),
            "aligned": self.align.links if self.align else [],
        }

    def reject(self, reason, valid="quarantine", link=None):
        level = "运行环境" if valid == "runtime" else "参考校验"
        category = {
            "runtime": "运行时或模型异常",
            "insufficient": "参考信息不足",
            "unmatched": "无法对齐",
        }.get(valid, "参考冲突")
        self.add(level, category, "validation", None, None, reason, link)
        return self.result("参考信息不足" if valid == "insufficient" else "待核实", valid, reason)


def evaluate(question, first, answer, rules, defaults, profiles=(), *, amendment=False):
    """Grade an ID-matched pair without mutating either input, even on a conflict."""
    grade = _Grade(question, first or {}, answer, rules)
    if not first or (first.get("error") and not (first.get("rows") or first.get("excluded"))):
        return grade.reject("首次转换未正常完成，请单独重试", "runtime")
    if not answer:
        return grade.reject("此题未提供审核答案", "insufficient")
    if not answer.get("reviewedByUser"):
        return grade.reject("尚未由用户确认审核答案")
    if first.get("caseId") != question["caseId"] or answer.get("caseId") != question["caseId"]:
        return grade.reject("题目、首次作答和答案 ID 不一致")
    if first.get("sourceText") != question["sourceText"] or any(
        k in first and k in question and first[k] != question[k]
        for k in ("sourceType", "station", "scenarioGroup")
    ):
        return grade.reject("首次作答原文与题目不符")
    if question.get("segments") and [(s["id"], s["text"]) for s in question["segments"]] != [
        (s["id"], s["text"]) for s in first["segments"]
    ]:
        return grade.reject("首次作答引用的片段或顺序与题目不符")
    if first.get("ruleVersion") != rules["版本"] or answer.get("ruleVersion") != rules["版本"]:
        return grade.reject("答案或首次作答的规则版本不一致")
    if first.get("ruleHash") and first["ruleHash"] != fingerprint(rules):
        return grade.reject("首次作答使用的规则内容已变化")
    ids = [u["unitId"] for u in grade.units]
    if len(set(ids)) != len(ids):
        return grade.reject("参考答案的单元 ID 重复")
    if not grade.units or not any(
        u.get(k) is not None and u.get(k) not in ("", [], {})
        for u in grade.units
        for k in (
            "codes",
            "standardDescription",
            "actionFamily",
            "status",
            "events",
            "parameters",
            "parameterSources",
            "quantity",
            "frequency",
        )
    ):
        return grade.reject("没有可比较的标签", "insufficient")

    from .learning_supervision import assess

    grade.align = Alignment(first, grade.units)
    return assess(grade, question, first, rules, defaults, profiles, amendment=amendment)
