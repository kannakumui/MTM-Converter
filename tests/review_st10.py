"""Offline consistency review. Reads a separately supplied Excel workbook. Never imported by the app."""

import argparse
import csv
import io
import json
import re
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

from mtm.export import serialize
from mtm.models import Worksheet
from mtm.pipeline import recode


def facts(text, note):
    """Translate human notes and purposes, without reading the expected code."""
    params = {}
    if match := re.search(r"DC([123])", note):
        params["距离档"] = int(match[1])
    if "1-8kg" in note:
        params["重量档"] = "中"
    elif "≤1kg" in note:
        params["重量档"] = "轻"
    if match := re.search("等级([ABC])", note):
        params["放置"] = {"A": "大约", "B": "松弛", "C": "紧密"}[match[1]]
    if text.startswith(("转身", "弯腰")):
        return "K", {
            "类型": "弯腰、蹲下或跪下含直起" if text.startswith("弯腰") else "行走或符合条件的转身及台阶"
        }
    if text.startswith("目视检查"):
        return "VA", {}
    if "枪" in text and "放回" in text:
        return "H", params
    if "扳机" in text:
        return "B", params
    if "按压" in text:
        return "Z", {**params, "类型": "固定或松开" if "施力压紧" in note else "一个动作"}
    if "对位装入" in text and "拿取" not in text:
        return "P", params
    if re.search("掀起|拿取|取出|理顺|撕开|放入|盖合", text):
        return "A", params
    return "", params


def main(path):
    rules = json.loads((Path(__file__).resolve().parents[1] / "rules/mtm-uas.json").read_text("utf8"))
    sheets = load_workbook(path, read_only=True, data_only=True)
    source = [r for r in sheets.worksheets[0].values if re.fullmatch(r"\d+\.\d+", str(r[1]))]
    book = rules.pop("ST10参考")["明细"]
    assert len(source) == len(book)
    actions = []
    tags = []
    for row, ref in zip(source, book):
        station, step, text, code, _, qf, _, _, status, note = row[:10]
        status = status.split()[-1]
        assert [step, text, code, qf, status, note] == [
            ref[k] for k in ("序号", "原描述", "原码", "原数量频率", "原状态", "原标注")
        ]
        q, f = map(float, qf.split("×"))
        family, p = facts(text, note)
        evidence = {"待确认-补全": "inferred", "需核实": "uncertain"}.get(status, "explicit")
        actions.append(
            dict(
                station=station,
                groupId=step.split(".")[0],
                stepId=step,
                sourceText=text,
                standardDescription=text,
                actionFamily=family,
                parameters=p,
                quantity=q,
                frequency=f,
                evidence=evidence,
            )
        )
        tags.append(status)
    result = recode(Worksheet(inputs=actions), rules, rules["参数"]["默认值"])
    j = json.loads(serialize(result, "json", rules["参数"]["默认值"]))
    csvrows = list(csv.DictReader(io.StringIO(serialize(result, "csv", {}).decode("utf-8-sig"))))
    assert len(csvrows) == len(j["rows"]) == len(source)
    tally = Counter()
    print("工序组", len({r["groupId"] for r in j["rows"]}), "行", len(source), Counter(tags))
    for row, tag, record, c in zip(source, tags, j["rows"], csvrows):
        assert c["子步骤编号"] == record["stepId"] == row[1] and record["groupId"] == row[1].split(".")[0]
        if tag == "需核实":
            ok = not record["code"] and record["status"] == "需核实"
        elif tag == "待确认-补全":
            ok = not record["code"] and row[3] in record["candidates"]
        else:
            ok = record["code"] == row[3]
        tally[(tag, "符合" if ok else "差异")] += 1
        if not ok:
            print(row[1], tag, row[3], record["code"], record["candidates"], record["reviewReason"])
    print(tally)
    sheets.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("workbook")
    main(parser.parse_args().workbook)
