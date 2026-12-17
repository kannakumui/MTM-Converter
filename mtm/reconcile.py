"""Reconcile observed independent goals with model units without a second model call."""

from collections import defaultdict

from .semantic import parse_local
from .semantic_facts import put, review


def reconcile(ai, segments, rules):
    """Preserve the model's semantics. Recover only units supported by explicit local evidence."""
    local = parse_local(segments, rules)
    groups = defaultdict(list)
    for ref in local:
        groups[tuple(ref["segmentIds"])].append(ref)
    model = defaultdict(list)
    for row in ai:
        row["analysisSource"] = "AI 解析"
        model[tuple(row["segmentIds"])].append(row)
    results = []
    notices = []
    for key, rows in model.items():
        refs = groups.get(key, [])
        if not refs:
            # Different span boundaries may be a correct model merge. Check for local interruptions.
            extras = [
                a
                for a in local
                if set(a["segmentIds"]) <= set(key) and a["actionFamily"] in ("K", "B", "Z", "PROC", "VA")
            ]
            if len(rows) == 1 and any(a["actionFamily"] != rows[0]["actionFamily"] for a in extras):
                review(rows[0], "跨段归并可能漏掉独立目的，请复核拆分")
            results.extend(rows)
            continue
        if (
            len(refs) == 1
            and refs[0]["actionFamily"] == "A"
            and refs[0]["target"]
            and not refs[0]["issue"]
            and [a["actionFamily"] for a in rows] == ["A", "P"]
            and not any(a["parallelGroup"] for a in rows)
        ):
            if all(
                a["evidence"] == "explicit" and (not a["object"] or a["object"] == refs[0]["object"])
                for a in rows
            ):
                item = refs[0]
                item["analysisSource"] = "本地复核合并"
                results.append(item)
                notices.append("按 A01 合并连续取放，详见判定依据")
                continue
        matched = {}
        for i, ref in enumerate(refs):
            possible = [
                (idx, a)
                for idx, a in enumerate(rows)
                if idx not in matched.values() and a["actionFamily"] == ref["actionFamily"]
            ]
            if not possible:
                continue
            idx, a = max(
                possible, key=lambda pair: bool(ref["object"] and ref["object"] == pair[1]["object"])
            )
            matched[i] = idx
            if ref["evidence"] in ("negated", "uncertain"):
                a["evidence"] = ref["evidence"]
                review(a, ref["issue"] or "有否定或不确定信息")
            if ref["issue"] and ("核实" in ref["issue"] or ref["parallelGroup"]):
                review(a, ref["issue"])
            if ref["parallelGroup"]:
                a["parallelGroup"] = ref["parallelGroup"]
            if len(refs) == 1 or len(rows) < len(refs):
                for k, v in ref["parameters"].items():
                    put(a, k, v)
                for k in ("quantity", "frequency"):
                    if ref[k] is not None:
                        put(a, k, ref[k])
                for k in ("origin", "target", "object"):
                    if (
                        not a[k]
                        and ref[k]
                        and ref[k] in a["sourceText"]
                        and a["actionFamily"] in ("A", "P")
                    ):
                        a[k] = ref[k]
            a["ruleHints"] += ref["ruleHints"]
        if len(refs) > len(rows) and len(matched) == len(rows):
            for i, ref in enumerate(refs):
                if i in matched:
                    a = rows[matched[i]]
                    # Local fragments give finer provenance when the model quoted a full sentence.
                    a["fragments"] = ref["fragments"]
                    a["quote"] = ""
                    if (
                        a["actionFamily"] == "A"
                        and "P01" in ref["ruleHints"]
                        and a["target"] != ref["target"]
                    ):
                        review(a, "独立检查前后目标不同，请复核取放边界")
                    results.append(a)
                else:
                    ref["analysisSource"] = "本地复核补入"
                    if (
                        ref["evidence"] == "explicit"
                        and not ref["issue"]
                        and ref["actionFamily"] not in ("B", "K", "Z", "VA", "PROC", "P", "A")
                    ):
                        ref["evidence"] = "uncertain"
                        review(ref, "请核对模型未单列的动作")
                    results.append(ref)
                    notices.append("模型遗漏了独立动作，已用原文复核补入，请查看详细依据")
        else:
            for i, row in enumerate(rows):
                if (
                    i not in matched.values()
                    and any(
                        ref["actionFamily"] and not ref["issue"] and ref["evidence"] == "explicit"
                        for ref in refs
                    )
                    and len(rows) == len(refs)
                ):
                    review(row, "模型与本地识别的动作类别不同，请复核")
                if len(rows) == 1 and len(refs) > 1 and not matched:
                    review(row, "存在多个操作目的，请复核拆分")
                results.append(row)
    return results, list(dict.fromkeys(notices))
