"""Evidence and review, kept separate from the model and decision table."""

import re
from collections import Counter, defaultdict

from .semantic import CHECK, CONTROL, PICK, PLACE, PRESS, WAIT
from .semantic_facts import review

PRONOUN = re.compile(r"将其|把它|将它|该件|此零件|该零件|将之")
CUT = re.compile(r"[，,；;。！？\n]+|(?=并将其|再将其|并把它|随后将|然后将)")


def _events(text, quote, used, sid):
    """Return exact Unicode code-point intervals. Never guess offsets for rewritten text."""
    start = text.find(quote, used[(sid, quote)])
    if start < 0:
        start = text.find(quote)
    if start < 0 or not quote:
        return []
    used[(sid, quote)] = start + len(quote)
    spans = []
    pos = 0
    for match in CUT.finditer(quote):
        if pos < match.start():
            spans.append((pos, match.start()))
        pos = match.end()
    if pos < len(quote):
        spans.append((pos, len(quote)))
    result = []
    for i, j in spans:
        part = quote[i:j]
        if not part.strip():
            continue
        x = start + i + len(part) - len(part.lstrip())
        y = start + j - len(part) + len(part.rstrip())
        result.append(
            dict(id=f"{sid}@{x}-{y}", segmentId=sid, start=x, end=y, quote=text[x:y], refersTo="")
        )
    return result


def build_traces(actions, by_id, rules):
    use = Counter(s for a in actions for s in a["segmentIds"])
    used = defaultdict(int)
    last = {}
    traces = []
    vocab = rules["词汇"]["词条"]
    for a in actions:
        ids = a["segmentIds"]
        scope = (a["station"], a["groupId"])
        events = []
        coarse = False
        raw = "\n".join(by_id[s]["text"] for s in ids)
        if a["quote"] and a["quote"] not in raw:
            raise ValueError("证据内容与来源片段不一致，请重新转换")
        pieces = a["fragments"]
        if a["quote"]:
            pieces = list(zip(ids, a["quote"].split("\n"))) if len(ids) > 1 else [(ids[0], a["quote"])]
        for sid, query in pieces:
            if sid not in ids:
                raise ValueError("动作证据引用了其他片段")
            events.extend(_events(by_id[sid]["text"], query, used, sid))
        for sid in ids:
            if not any(e["segmentId"] == sid for e in events):
                text = by_id[sid]["text"]
                events.extend(_events(text, text, used, sid))
                coarse = True
        if not ids:
            raw = a["sourceText"]
            events = _events(raw, raw, used, "manual-" + a["stepId"])
        events = list({e["id"]: e for e in events}.values())
        obj = a["object"]
        for event in events:
            q = event["quote"]
            if PRONOUN.search(q) and (not a["standardDescription"] or obj):
                key = scope + (obj,)
                if obj and key in last:
                    event["refersTo"] = last[key]
                elif not a["standardDescription"] and (not obj or obj not in q):
                    review(a, "请核实指代对象")
            if obj and obj in q and a["evidence"] == "explicit":
                last[scope + (obj,)] = event["id"]
        words = []
        raw = "".join(e["quote"] + " " for e in events) or raw
        for item in vocab:
            found = [s for s in item["词"] + item.get("同义候选", []) if s in raw]
            if found:
                words.append(dict(id=item["id"], word=max(found, key=len)))
        how = [a["analysisSource"]] if a["analysisSource"] else []
        if len(ids) > 1:
            how.append("跨段合并")
        if any(use[s] > 1 for s in ids):
            how.append("同段拆分")
        if len(events) > 1 and not coarse:
            how.append("多条证据归入一个计码单元")
        if a["parallelGroup"]:
            how.append("并行关系保留")
        if a["standardDescription"] or not ids:
            how.append("人工编辑")
        if coarse:
            how.append("按原片段定位")
        traces.append(
            dict(
                events=events,
                vocabulary=words,
                vocabularyVersion=rules["版本"],
                relation=" · ".join(how) or "单一动作",
            )
        )
    return traces


def consistency(a, text):
    """Detect strong contradictions. A conflict blocks final coding."""
    family = a["actionFamily"]
    problem = False
    if (
        family
        and re.search(r"按下|按动|按压|踩下|拨动", text)
        and re.search(CONTROL, text)
        and not re.search(PICK, text)
    ):
        problem = family not in ("B", "Z")
    elif family and re.search(WAIT, text) and not re.search(PICK + "|" + PRESS, text):
        problem = family != "PROC"
    elif family and re.search(PICK, text) and re.search(PLACE, text):
        problem = family not in ("A", "H")
    elif family and re.search(r"^独立目检|^目视检查|^独立检查", text):
        problem = family != "VA"
    if problem:
        review(a, "标准描述与动作类别不一致，请修改描述或类别")
    if family == "A" and a["quote"] and not a["target"] and not a["issue"] and "P01" not in a["ruleHints"]:
        review(a, "取放目标未明确，请核实是否有后续动作")
    if family == "A" and a["quote"] and re.search(CHECK, a["quote"]) and re.search(PLACE, a["quote"]):
        review(a, "检查可能中断了取放，请核实是否需要拆分")
    if not text.strip(" 。"):
        review(a, "请填写有效动作描述")
