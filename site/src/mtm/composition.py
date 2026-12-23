"""Bridge industrial semantic actions to existing professional assembly and ZEN."""

import re
from collections import defaultdict
from . import lexicon
from .models_base import Record
from .roles import parse_clause, noun, events, LINK
from .semantic import CONTROL, PLACE, _set
from .scope import state
from .semantic_facts import review


class CodingUnit(Record):
    unitId: str
    sourceActionIds: list[str]
    physicalEvents: list[dict]
    relations: list[dict]
    ruleVersion: str
    ruleIds: list[str]
    decision: str
    basis: str
    candidates: list[str]
    status: str


def handover(seq, seg, text):
    receiver = re.search(r"(?:" + LINK + ")(左手|右手)(?:手中)?$", text)
    held = seq.held
    if not (
        receiver
        and held
        and held["object"]
        and not held["target"]
        and not seq.interrupted
        and state(text) == "完成"
        and not held["issue"]
    ):
        return False
    obj = noun(text[: receiver.start()])
    if obj and obj not in (held["object"], "其", "它", "该零件"):
        return False
    hand = receiver[1]
    if hand == held["hand"] or hand in seq.grips:
        return False
    held["fragments"].append((seg["id"], text))
    if seg["id"] not in held["segmentIds"]:
        held["segmentIds"].append(seg["id"])
        held["sourceText"] += "\n" + seg["text"]
    held["method"] = "、".join(filter(None, [held["method"], "递给" + hand]))
    held["assumptions"].append("交接仅记录控制手变化，核实是否另有独立移送或重新抓取")
    seq.grips[hand] = {**held, "hand": hand, "verb": "交接", "target": ""}
    seq.held = seq.tool = None
    seq.interrupted = True
    return True


def refine(a, text):
    """Lexical senses require an object role and corroborating grammar."""
    if state(text) != "完成":
        return a
    roles = list(parse_clause(text, a["hand"]))
    first = roles[0]
    k = first["actionConcept"]
    obj = first["object"]
    v = first["originalVerb"]
    family = a["actionFamily"]
    if (
        k == "force"
        and family == "Z"
        and first["tool"]
        and a["tool"]
        and first["tool"].endswith(a["tool"])
        and first["tool"] in text
    ):
        a["tool"] = first["tool"]
    if not v:
        if (
            family == "P"
            and a["origin"]
            and a["target"]
            and a["verb"].endswith("上")
            and ("从" + a["origin"] + "上") in text
        ):
            review(a, "来源位置与动作词重叠，请核实实际操作")
        return a
    # A movement-only phrase in a polysemous "取出并移放" lexeme isn't a new pickup.
    if (
        k == "acquire"
        and obj
        and (family == "A" or (not family and first["sourceLocation"]))
    ):
        end = next(
            (
                r
                for r in roles[1:]
                if r["actionConcept"] in ("place", "move", "assemble")
                and r["targetLocation"]
            ),
            None,
        )
        if (
            not family
            and not re.search("(?:回|去|下|出|起|取|拿|抓|拾|拣|捞|搬|抬)", v)
            and not first["sourceLocation"]
        ):
            return a
        if not family and len(roles) > 1 and not end:
            return a
        if not family:
            _set(a, "A", "拿取", "A01", object=obj, origin=first["sourceLocation"])
            a["assumptions"].append("由来源、取得动作和对象推断控制权，需核实")
        if (
            a["object"]
            and noun(a["object"]) != a["object"]
            and noun(a["object"]) == obj
        ):
            a["object"] = obj
        if (
            end
            and obj in a["object"]
            and end["targetLocation"] in text
            and not a["target"]
            and len(roles) == 2
        ):
            a.update(
                object=obj,
                verb=end["originalVerb"]
                if re.fullmatch(PLACE, end["originalVerb"])
                else "放入",
                target=end["targetLocation"],
            )
            a["assumptions"].append("同一对象连续取送，核实目标位置与接合要求")
    elif (
        not family
        and k == "control"
        and obj
        and re.search(CONTROL, obj)
        and len(roles) == 1
    ):
        _set(a, "B", "踩下" if "脚" in text else "按下", "B01", object=obj)
        a["assumptions"].append("由控制件及动作词归一，需核实是否单一启动")
    elif (
        not family
        and k in ("place", "move", "assemble")
        and obj
        and first["targetLocation"]
        and len(roles) == 1
    ):
        _set(
            a,
            "P",
            "移至" if k == "move" else "放入",
            "P01",
            object=obj,
            target=first["targetLocation"],
        )
        a["assumptions"].append("依据对象和目标提出移放假设，核实是否需要独立施力")
    elif (
        not family
        and obj
        and len(roles) == 2
        and all(
            r["actionConcept"] == "orient"
            and r["object"] == obj
            and not r["targetLocation"]
            and not r["tool"]
            for r in roles
        )
        and any(r.get("shared") for r in roles)
        and not a["issue"]
    ):
        phrase = text[
            roles[0]["position"] : roles[-1]["position"]
            + len(roles[-1]["originalVerb"])
        ]
        _set(a, "P", phrase, "P01", object=obj, method=phrase)
        a["ruleHints"].append("N02")
        a["assumptions"].append(
            "同一对象连续姿态调整，暂按一个定位目的，请核实有无独立执行或中断"
        )
    elif (
        not family
        and k == "orient"
        and obj
        and len(roles) == 1
        and "L02" not in a["ruleHints"]
    ):
        _set(a, "P", "调整", "P01", object=obj, method=v)
        a["assumptions"].append("按位置或姿态调整提出候选，需核实独立执行目的")
    elif (
        not family
        and k == "inspect"
        and obj
        and len(roles) == 1
        and re.search("视|看|辨认|核对|观察", v)
    ):
        _set(a, "VA", "目视检查", "V01", "独立视力控制", object=obj)
        a["assumptions"].append("核实是否独立视觉判断，非随动目视引导")
    elif (
        not family
        and k in ("force", "deform", "tool")
        and obj
        and not re.search(CONTROL, obj)
        and len(roles) == 1
        and not a.get("issue")
        and not {"L01", "L02"}.intersection(a["ruleHints"])
    ):
        _set(a, "Z", v, "Z01", object=obj, tool=first["tool"])
        a["assumptions"].append("按独立执行提出假设，需核实工具、方向与实际循环")
    if not a["actionFamily"] and "L02" in a["ruleHints"] and a["assumptions"]:
        review(a, a["assumptions"][-1])
    if (
        a["actionFamily"] in ("P", "A")
        and not a["tool"]
        and first["tool"]
        and first["tool"] in text
        and first["tool"] in a["object"]
    ):
        a["tool"] = first["tool"]
    return a


def explain(result, ev=None):
    ev = events(result["segments"]) if ev is None else ev
    by_id = defaultdict(list)
    for e in ev:
        by_id[e["sourceSegmentId"]].append(e)
    result["semanticActions"] = list(ev)
    sources = {s["id"]: s for s in result["segments"]}
    used = set()
    for row in result["rows"]:
        a = row["input"]
        trace = row["trace"]
        matched = {}
        for span in trace["events"]:
            for e in by_id[span["segmentId"]]:
                x, y = e["evidenceSpan"]
                if x >= span["end"] or y <= span["start"]:
                    continue
                if (
                    e["originalVerb"]
                    and e["originalVerb"] not in span["quote"]
                    and e["originalVerb"] not in a["verb"]
                ):
                    continue
                matched[e["actionId"]] = e
        # Persist the aligned model evidence with its coding unit, including
        # through manual recode and re-import. Retain the local evidence too.
        used.update(matched)
        if a["aiUnits"]:
            from .fusion import projections

            selected = projections(
                {"batches": [{"output": a["aiUnits"]}]},
                [sources[sid] for sid in a["segmentIds"]],
                prefix="accepted:" + row["stepId"],
            )
            if selected:
                # A recovered literal predicate may already have an audited
                # ledger ID. Keep that identity across re-encoding, even while
                # its physical interpretation is still awaiting confirmation.
                def anchor(e):
                    return (
                        e["sourceSegmentId"],
                        tuple(e["evidenceSpan"]),
                        e["originalVerb"],
                        e["object"],
                        e["executionStatus"],
                    )

                seen = defaultdict(list)
                for e in matched.values():
                    if e.get("modelEvidence"):
                        seen[anchor(e)].append(e["hand"])
                missing = [
                    e
                    for e in selected
                    if sum(
                        not e["hand"] or h == e["hand"] for h in seen.get(anchor(e), ())
                    )
                    != 1
                ]
                matched = {
                    k: v
                    for k, v in matched.items()
                    if v["actionConcept"] != "unknown" or anchor(v) in seen
                }
                matched.update((e["actionId"], e) for e in missing)
                result["semanticActions"].extend(missing)
        ids = list(matched)
        row["semanticActionIds"] = ids
        for event in matched.values():
            event.setdefault("eventId", event["actionId"])
            if "sourceSegmentIds" not in event:
                event.update(
                    sourceSegmentIds=[event["sourceSegmentId"]],
                    sourceEvidence=dict(
                        segmentId=event["sourceSegmentId"],
                        quote=event["quote"],
                        start=event["evidenceSpan"][0],
                        end=event["evidenceSpan"][1],
                    ),
                    objectName=event["object"],
                    objectId=a["objectId"],
                    origin=event["sourceLocation"],
                    target=event["targetLocation"],
                    relation=event["rolePattern"],
                    stateBefore=row["context"]["before"].get("ref", ""),
                    stateAfter=row["context"]["after"].get("ref", ""),
                    unknownFields=event["unresolvedFields"],
                    evidenceStatus=event["executionStatus"],
                )
            event.setdefault("codingUnitIds", []).append(row["stepId"])
        row["wordMatches"] = [
            h for _, q in a["fragments"] for h in lexicon.match(q) if h["primary"]
        ][:35]
        rs = row["ruleIds"]
        basis = trace["relation"]
        if len(ids) > 1:
            basis += " · " + " → ".join(
                e["purpose"] or "待核实" for e in matched.values()
            )
        if a["repeatRole"]:
            basis += " · B01 首次与后续分别审核"
        if row["reviewReason"]:
            basis += " · " + row["reviewReason"]
        status = (
            "已确认"
            if row["eligible"]
            else "不计入"
            if row["actionFamily"] == "PROC"
            else "待人工消歧"
            if row["alternatives"] and row["code"]
            else "条件性候选"
            if row["alternatives"]
            or row["judgment"].get("attribution", "").startswith("规则调整")
            or row["reviewLevel"] == "待确认－语义假设"
            else "默认参数候选"
            if row["code"]
            else "无适用编码"
        )
        row["codingUnit"] = CodingUnit(
            unitId=row["stepId"],
            sourceActionIds=ids,
            physicalEvents=[],
            relations=[],
            ruleVersion=row["ruleVersion"],
            ruleIds=rs,
            decision="重复拆分"
            if a["repeatRole"]
            else "合并"
            if len(a["fragments"]) > 1 or sum(":accepted:" not in v for v in ids) > 1
            else "独立或待核实",
            basis=basis,
            candidates=row["candidates"],
            status=status,
        ).model_dump()
    result["unmapped"] = [
        e["actionId"]
        for e in ev
        if e["executionStatus"] == "完成"
        and e.get("standalone", True)
        and e["actionId"] not in used
        and e["actionConcept"] not in ("hold", "release", "transfer")
    ]
    return result
