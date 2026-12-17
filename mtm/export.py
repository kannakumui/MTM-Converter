"""Export only recalculated decisions. Excel-safe CSV and round-trip JSON."""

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
    code="MTM-UAS 代码",
    finalCode="最终代码",
    eligible="可计入",
    reviewStatus="审核状态",
    quantity="数量",
    frequency="频率",
    status="状态",
    parameters="参数标注",
    assumptions="默认参数及假设",
    ruleIds="匹配规则",
    reviewReason="核对原因",
    candidates="候选代码",
    parallelGroup="并行组",
    ruleVersion="规则版本",
    trace="证据",
    input="结构化动作输入",
    semantics="动作语义",
    audit="独立审核",
)


def cell(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
        return "'" + value
    return value


def serialize(result, fmt, defaults):
    if fmt == "json":
        data = {
            "schema": "mtm-converter/1",
            "ruleVersion": result["version"],
            "defaults": defaults,
            "segments": result["segments"],
            "rows": result["rows"],
            "excluded": result["excluded"],
        }
        return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(COLUMNS.values())
    for row in result["rows"]:
        writer.writerow([cell(row[key]) for key in COLUMNS])
    return output.getvalue().encode("utf-8-sig")
