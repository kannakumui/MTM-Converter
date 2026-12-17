"""Local evaluation. Only the separate comparison process may open the IE workbook."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

from mtm.inputs import read_segments
from mtm.llm import Unit, infer, payload
from mtm.models import Provider
from mtm.settings import BUNDLE


def digest(data):
    return hashlib.sha256(data).hexdigest()


def freeze(path, data):
    raw = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode()
    with path.open("xb") as f:
        f.write(raw)
    print(path.name, digest(raw), flush=True)


def upstream(path):
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True, data_only=True)
    sheet = book["操作步骤"]
    # Only use the upstream hand, timestamps, index and verbatim description.
    lines = sheet.iter_rows(values_only=True)
    fields = next(
        (r for r in lines if r[:7] == ("序号", "工序", "开始(s)", "结束(s)", "耗时(s)", "操作步骤", "手")),
        None,
    )
    if not fields:
        raise ValueError("缺少上游步骤表头")
    items = []
    for row in lines:
        if row[0] is None and not row[5]:
            continue
        if not isinstance(row[5], str) or not isinstance(row[0], int):
            raise ValueError("原始序号或描述无效")
        items.append(
            dict(
                id="s" + str(row[0]),
                stepId=str(row[0]),
                text=row[5],
                start=row[2],
                end=row[3],
                hand={"无": "", "R": "右手", "L": "左手", "LR": "双手", "RL": "双手"}[row[6]],
            )
        )
    book.close()
    return read_segments(json.dumps(items), "ST10", "json")[0]


def library():
    rules = json.loads(BUNDLE.read_text("utf-8"))
    rules.pop("ST10参考", None)
    return rules


def signature(conf, batch, rules):
    return digest(json.dumps(payload(conf, batch, rules), sort_keys=True).encode())


async def extract(args):
    segments = upstream(args.upstream)
    conf = Provider(
        baseUrl=f"http://127.0.0.1:{args.port}/v1", enabled=True, model=args.model, protocol="llama"
    )
    rules = library()
    args.folder.mkdir(parents=True, exist_ok=False)
    freeze(
        args.folder / "segments.json",
        dict(
            segments=segments,
            provider=conf.model_dump(),
            batch=args.batch,
            sourceHash=digest(args.upstream.read_bytes()),
        ),
    )
    for idx in range(0, len(segments), args.batch):
        batch = segments[idx : idx + args.batch]
        units, usage = await infer(conf, "", batch, rules)
        freeze(
            args.folder / f"events-{idx}.json",
            dict(
                requestHash=signature(conf, batch, rules),
                usage=usage,
                events=[u.model_dump() for u in units],
            ),
        )


def analyze(args):
    from mtm.engine import validate_rules
    from mtm.pipeline import analyze_segments

    rules = library()
    validate_rules(rules)
    meta = json.loads((args.folder / "segments.json").read_bytes())
    segments = meta["segments"]
    conf = Provider(**meta["provider"])
    n = meta["batch"]
    events = []
    usage = []
    for idx in range(0, len(segments), n):
        raw = json.loads((args.folder / f"events-{idx}.json").read_bytes())
        batch = segments[idx : idx + n]
        if raw["requestHash"] != signature(conf, batch, rules):
            raise ValueError("抽取请求与冻结的原文、模型或提示词不匹配")
        usage.append(raw["usage"])
        events.append((batch, [Unit.model_validate(r, strict=True) for r in raw["events"]]))
    result = analyze_segments(segments, rules, rules["参数"]["默认值"], events)
    result.update(model=conf.model, usage=usage, sourceHash=meta["sourceHash"])
    freeze(args.folder / "prediction.json", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    stages = parser.add_subparsers(dest="stage", required=True)
    step = stages.add_parser("extract")
    step.add_argument("upstream", type=Path)
    step.add_argument("folder", type=Path)
    step.add_argument("--port", type=int, default=8189)
    step.add_argument("--model", default="Qwen3-1.7B")
    step.add_argument("--batch", type=int, default=4, choices=range(1, 9))
    stages.add_parser("analyze").add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.stage == "extract":
        asyncio.run(extract(args))
    else:
        analyze(args)
