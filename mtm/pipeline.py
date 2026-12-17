"""Independent A → B → C → D → E orchestration."""

from collections import Counter, defaultdict

from .audit import build_traces, consistency
from .engine import encode
from .inputs import read_segments
from .llm import anchor, infer
from .models import Worksheet
from .reconcile import reconcile
from .semantic import parse_local, standardize
from .semantic_facts import review


def reparse(a, rules):
    phrase = a["standardDescription"] or a["sourceText"]
    parsed = parse_local([{"id": "edit", "text": phrase, "hand": a["hand"]}], rules)
    if len(parsed) != 1:
        raise ValueError("请为每行填写一个独立动作，多个动作请用“拆分”处理")
    fresh = parsed[0]
    previous = a["actionFamily"]
    for k in ["actionFamily", "verb", "object", "target", "tool", "origin", "method", "ruleHints"]:
        a[k] = fresh[k]
    for k in ["actor", "hand"]:
        if fresh[k]:
            a[k] = fresh[k]
    if previous and previous != a["actionFamily"]:
        a["parameters"] = {}
        a["quote"] = ""
    a["parameters"].update(fresh["parameters"])
    for k in ("quantity", "frequency"):
        if fresh[k] is not None:
            a[k] = fresh[k]
    if fresh["evidence"] != "explicit":
        a["evidence"] = fresh["evidence"]
    if fresh["issue"]:
        review(a, fresh["issue"])
    a["reparse"] = False


def recode(sheet: Worksheet, rules, defaults):
    segments = [s.model_dump() for s in sheet.segments]
    by_id = {s["id"]: s for s in segments}
    order = {sid: i for i, sid in enumerate(by_id)}
    if len(by_id) != len(segments):
        raise ValueError("片段编号不可重复")
    actions = []
    seq = Counter()
    previous = defaultdict(set)
    version = rules["版本"]
    legal = {r["id"] for r in rules["拆分与例外"]}
    for item in sheet.inputs:
        a = item.facts()
        ids = a["segmentIds"]
        if not set(ids) <= by_id.keys() or len(ids) != len(set(ids)) or ids != sorted(ids, key=order.get):
            raise ValueError("片段编号无效、重复或顺序不符")
        refs = [by_id[sid] for sid in ids]
        if refs:
            if len({(s["station"], s["groupId"]) for s in refs}) > 1:
                raise ValueError("不可跨工站或大步骤合并片段")
            for field in ("station", "groupId"):
                a[field] = a[field] or refs[0][field]
            a["timestamp"] = " / ".join(dict.fromkeys(r["timestamp"] for r in refs if r["timestamp"]))
            a["sourceText"] = "\n".join(r["text"] for r in refs)
        elif a["quote"] or a["fragments"]:
            raise ValueError("证据缺少原片段编号")
        a["groupId"] = a["groupId"] or "1"
        key = (a["station"], a["groupId"])
        seq[key] += 1
        if not a["stepId"]:
            a["stepId"] = f"{key[1]}.{seq[key]}"
        base = a["stepId"]
        n = 1
        while a["stepId"] in previous[key]:
            n += 1
            a["stepId"] = f"{base}.{n}"
        previous[key].add(a["stepId"])
        if a["reparse"]:
            reparse(a, rules)
        a["ruleHints"] = list(dict.fromkeys(i for i in a["ruleHints"] if i in legal))
        actions.append(a)
    traces = build_traces(actions, by_id, rules)
    rows = []
    counted = set()
    for a, trace in zip(actions, traces):
        desc = a["standardDescription"] or standardize(a)
        checked = {**a}
        consistency(checked, desc)
        if checked["issue"] != a["issue"]:
            checked["evidence"] = "uncertain"
        identity = (tuple(e["id"] for e in trace["events"]), a["actionFamily"], desc, a["hand"])
        if identity in counted and a["segmentIds"]:
            review(checked, "同一原文证据出现重复计码，请核对或合并数量")
        counted.add(identity)
        decision = encode(checked, defaults, rules)
        if decision["code"] and decision["code"] not in rules["编码"]["允许清单"]:
            raise ValueError("规则引擎给出的代码超出允许清单，已停止导出")
        meta = {
            k: a[k]
            for k in (
                "station",
                "groupId",
                "stepId",
                "sourceText",
                "timestamp",
                "hand",
                "actionFamily",
                "parallelGroup",
            )
        }
        rows.append(
            dict(**meta, standardDescription=desc, **decision, input=a, trace=trace, ruleVersion=version)
        )
    return dict(rows=rows, segments=segments, version=version, warnings=[])


async def convert(request, rules, defaults, provider, key):
    segments, sheet = read_segments(request.text, request.station, request.format)
    if sheet is not None:
        result = recode(sheet, rules, defaults)
        result.update(
            mode="recode",
            usage=None,
            warnings=["已读取原始证据和人工修改，按当前版本的规则及默认参数重新编码。"],
        )
        return result
    usage = None
    notices = []
    if request.mode == "ai":
        units, usage = await infer(provider, key, segments, rules)
        facts, notices = reconcile(anchor(units, segments, rules), segments, rules)
    else:
        facts = parse_local(segments, rules)
    linked = {sid for a in facts for sid in a["segmentIds"]}
    index = {s["id"]: n for n, s in enumerate(segments)}
    for s in segments:
        if s["id"] not in linked:
            if request.mode == "ai" and "模型漏掉原文片段，已保留为需核实，建议分段重试。" not in notices:
                notices.append("模型漏掉原文片段，已保留为需核实，建议分段重试。")
            facts.append(
                dict(
                    segmentIds=[s["id"]],
                    sourceText=s["text"],
                    hand=s["hand"],
                    evidence="uncertain",
                    issue="模型漏掉此片段，请复核后补录"
                    if request.mode == "ai"
                    else "片段缺少独立操作目的，请确认是否属于相邻动作",
                )
            )
    facts.sort(key=lambda a: index[a["segmentIds"][0]])
    for a in facts:
        a["stepId"] = segments[index[a["segmentIds"][0]]]["stepId"]
    result = recode(Worksheet(segments=segments, inputs=facts), rules, defaults)
    result.update(mode=request.mode, usage=usage, warnings=notices)
    return result
