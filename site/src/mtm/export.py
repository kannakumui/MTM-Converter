"""Serialize the authoritative worksheet snapshot. Excel-safe CSV and round-trip JSON."""

import csv
import io
import json

COLUMNS = dict(
    station="工站",
    groupId="大步骤编号",
    stepId="子步骤编号",
    timestamp="时间戳",
    hand="手别",
    sourceText="原始动作描述",
    standardDescription="MTM 标准动作描述",
    actionFamily="动作类别",
    code="显示代码（含候选）",
    candidateCode="暂定候选代码",
    finalCode="最终代码",
    eligible="可计入",
    outputState="候选状态",
    reasonKind="判断类别",
    nextAction="处理建议",
    counts="件数与执行依据",
    reviewLevel="审核状态",
    reviewStatus="审核明细",
    unitTMU="单位 TMU",
    totalTMU="折算 TMU（含候选）",
    estimatedSeconds="预估工时（秒，含已确认）",
    confirmedSeconds="正式工时（秒）",
    quantity="数量",
    frequency="频率",
    verification="待核实参数与条件",
    factors="参数及来源",
    semanticStatus="语义核对",
    parameterStatus="参数核对",
    ruleIdsText="适用规则",
    conditions="条件备选（不计时）",
    objectId="物料编号",
    eventIds="事件编号",
    decision="计码边界",
    mergeReason="拆合依据",
    modelRelations="AI 关系建议及审核",
    physicalEvents="物理变化与动作证据",
    parallelGroup="并行组",
    estimateStatus="工序预估范围",
    ruleVersion="规则版本",
)


def cell(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, str) and value.lstrip().startswith(
        ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    ):
        return "'" + value
    return value


def runtime_diagnostics(d):
    """Keep production evidence in worksheet fields, out of runtime telemetry."""
    if not d or d.get("mode") != "embedded":
        return d
    fields = (
        "mode",
        "input",
        "status",
        "success",
        "fallback",
        "partialFallback",
        "model",
        "protocol",
        "profile",
        "elapsedMs",
        "timings",
        "callCount",
        "reviewCount",
        "cancelled",
        "cached",
        "cachedCalls",
        "failedIds",
        "modelIds",
        "requestedIds",
        "inferredIds",
        "reusedIds",
        "firstGeneratedMs",
        "localIds",
        "learnedIds",
        "localRetry",
    )
    return {
        **{k: d[k] for k in fields if k in d},
        "batches": [
            {
                k: b[k]
                for k in ("called", "success", "elapsedMs", "runtime", "usage")
                if k in b
            }
            for b in d.get("batches", []) if not d.get("cached") and not b.get("reused")
        ],
    }


def serialize(result, fmt, defaults, diagnostics=None, *, incomplete=False, failed=()):
    d = diagnostics or {}
    failed = list(failed or d.get("failedIds") or ())
    incomplete = bool(incomplete or failed or d.get("fallback") or d.get("partialFallback"))

    if fmt == "json":
        data = {
            "schema": "mtm-converter/1",
            "ruleVersion": result["version"],
            "defaults": defaults,
            "timing": result["timing"],
            "segments": result["segments"],
            "sourceMap": result.get("sourceMap"),
            "rows": [
                {
                    **{
                        k: v
                        for k, v in row.items()
                        if k not in ("industrial", "context")
                    },
                    "context": {
                        side: part.get("ref", "")
                        for side, part in row["context"].items()
                    },
                }
                for row in result["rows"]
            ],
            "objects": result["objects"],
            "objectStates": result["objectStates"],
            "analysis": runtime_diagnostics(diagnostics),
            "analysisIncomplete": incomplete,
            "failedIds": failed,
            "diagnosticScope": "内置推理仅导出运行统计。业务原文与证据保留在工作表。"
            if diagnostics and diagnostics.get("mode") == "embedded"
            else "分析为本次会话的原始记录，明细按当前工作表重新计算",
            "semanticActions": result.get("semanticActions", []),
            "unmapped": result.get("unmapped", []),
            "excluded": result["excluded"],
        }
        return json.dumps(
            data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    columns = COLUMNS if not incomplete else {**COLUMNS, "completion": "语义分析进度"}
    writer.writerow(columns.values())
    missing = set(failed)
    for row in result["rows"]:
        # Match display.visibleCodes. Conditions never become a timed or confirmed code.
        visible = row["code"]
        if not visible and row["reviewLevel"] != "已阻断":
            visible = " / ".join(dict.fromkeys(filter(None, [
                *row["candidates"], *(a["code"] for a in row["alternatives"])
            ])))
        fields = dict(
            row,
            code=visible,
            verification="；".join(
                dict.fromkeys(
                    filter(
                        None,
                        [
                            row["reviewReason"],
                            *row["judgment"].get("questions", []),
                            "默认：" + "、".join(row["audit"]["defaultFields"])
                            if row["audit"]["defaultFields"]
                            else "",
                        ],
                    )
                )
            )
            if not row["eligible"]
            else "",
            conditions=" / ".join(
                f"{a['code']} {a['condition']}" for a in row["alternatives"]
            ),
            factors="；".join(
                f"{k}={v}（{row['parameterSources'].get(k, '未定')}）"
                for k, v in row["parameters"].items()
            ),
            semanticStatus=row["audit"]["semanticStatus"],
            parameterStatus=row["audit"]["parameterStatus"],
            ruleIdsText=" / ".join(row["ruleIds"]),
            objectId=row["input"]["objectId"],
            eventIds=" ".join(row["semanticActionIds"]),
            decision=row["codingUnit"]["decision"],
            mergeReason=row["codingUnit"]["basis"],
            modelRelations=row["codingUnit"]["relations"],
            physicalEvents=row["codingUnit"]["physicalEvents"],
            estimateStatus="不完整预估"
            if result["timing"]["incomplete"]
            else "已覆盖计码行",
        )
        if incomplete:
            local = missing.intersection(row["input"]["segmentIds"])
            fields["completion"] = "未完成 · 本地回退" if local else "整表分析未完成 · 暂存候选"
        writer.writerow([cell(fields[key]) for key in columns])
    return output.getvalue().encode("utf-8-sig")
