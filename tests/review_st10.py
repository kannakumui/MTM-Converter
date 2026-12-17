"""Compare a frozen prediction to the IE workbook offline. No model or MTM imports."""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook


def compare(path, expected_hash, workbook):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_hash:
        raise ValueError("冻结结果的 SHA-256 不匹配")
    result = json.loads(raw)
    rows = result["rows"]
    book = load_workbook(workbook, read_only=True, data_only=True)
    try:
        labels = [r for r in book.worksheets[0].values if re.fullmatch(r"\d+\.\d+", str(r[1]))]
    finally:
        book.close()
    if not labels:
        raise ValueError("标准表未读到子步骤")
    source_ids = {s["id"] for s in result["segments"]}
    covered = {sid for r in rows for sid in r["input"]["segmentIds"]}
    covered.update(e["segmentId"] for e in result["excluded"])
    if covered != source_ids:
        raise ValueError("存在未交代或无效的来源片段")
    # These two sequences have different granularity, no common action key.
    # A code histogram or matching ordinal number cannot establish accuracy.
    return dict(
        predictionSHA256=expected_hash,
        upstreamSHA256=result["sourceHash"],
        referenceSHA256=hashlib.sha256(workbook.read_bytes()).hexdigest(),
        model=result["model"],
        batches=len(result["usage"]),
        tokens=sum(x.get("total_tokens", 0) for x in result["usage"]),
        segments=len(source_ids),
        rows=len(rows),
        reviewCounts=Counter(r["reviewStatus"] for r in rows),
        blocked=sum(bool(r["audit"]["issues"]) for r in rows),
        proposed=Counter(r["code"] for r in rows if r["code"] and not r["eligible"]),
        final=Counter(r["finalCode"] for r in rows if r["eligible"]),
        referenceRows=len(labels),
        referenceGroups=len({r[1].split(".")[0] for r in labels}),
        referenceStatus=Counter(r[8].split()[-1] for r in labels),
        referenceTMU=sum(r[6] for r in labels),
        fullStationTimeDeviation=None,
        actionAccuracy=None,
        qualification="无逐事件对齐表，待审记录不能计为已完成的工序。参见定性对照报告。",
        decisions=[
            dict(
                segments=r["input"]["segmentIds"],
                stepId=r["stepId"],
                family=r["actionFamily"],
                ruleIds=r["ruleIds"],
                code=r["code"],
                finalCode=r["finalCode"],
                eligible=r["eligible"],
                quantity=r["quantity"],
                frequency=r["frequency"],
                parameters=r["parameters"],
                reviewStatus=r["reviewStatus"],
                reviewReason=r["reviewReason"],
                assumptions=r["assumptions"],
                before=r["audit"]["before"],
                after=r["audit"]["after"],
                parallelGroup=r["parallelGroup"],
                source=r["input"]["analysisSource"],
            )
            for r in rows
        ],
        excluded=[{k: v for k, v in event.items() if k != "quote"} for event in result["excluded"]],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("prediction", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("workbook", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.prediction, args.sha256, args.workbook), ensure_ascii=False, indent=2))
