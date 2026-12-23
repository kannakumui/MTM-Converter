"""Small opt-in, local library of human-approved decisions. No fine-tuning."""

from typing import Literal
from pydantic import Field
from .models_base import Family, Record
from .review import fingerprint


class SaveChoice(Record):
    reviewer: Literal["人工修正", "IE 审核"] = "人工修正"
    scope: Literal["工站", "通用"]
    rejected: str = Field(default="", max_length=300)


class Case(Record):
    caseId: str = ""
    finalCode: str = ""
    unitTMU: int | float | None = None
    totalTMU: int | float | None = None
    ruleVersion: str = ""
    status: str = "历史审核"
    unitId: str = ""
    reviewer: Literal["人工修正", "IE 审核"] = "人工修正"
    source: str
    standard: str
    boundaries: str
    family: Family
    rules: list[str]
    parameters: dict
    rejected: str
    scope: Literal["工站", "通用"]
    station: str
    material: str
    equipment: str
    approval: str
    card: str


def load_examples(items, rules):
    saved = []
    card = fingerprint(rules)
    for data in items if isinstance(items, list) else []:
        try:
            entry = Case.model_validate(data, strict=True)
        except ValueError:
            continue
        if (
            entry.approval
            and entry.card == card
            and entry.family
            and (entry.scope == "通用" or entry.station)
        ):
            item = entry.model_dump()
            item["caseId"] = entry.caseId or entry.approval[:16]
            saved.append(item)
    return saved


def remember(items, result, position, choice, rules):
    row = result["rows"][position]
    a = row["input"]
    if (
        not row["eligible"]
        or not a["confirmation"]
        or not row["finalCode"]
        or row["audit"]["issues"]
        or row["parallelGroup"]
    ):
        raise ValueError("只有通过人工审核且可以独立计时的动作才能保存为案例")
    if choice.scope == "工站" and not row["station"]:
        raise ValueError("此动作未指定工站，请先核实适用范围")
    segs = [s for s in result["segments"] if s["id"] in a["segmentIds"]]

    def value(key):
        values = {s.get(key) for s in segs if s.get(key)}
        if len(values) > 1 and choice.scope == "工站":
            raise ValueError("跨多项物料或设备的案例，请先核对适用范围")
        return next(iter(values), "") if choice.scope == "工站" else ""

    scope = choice.scope
    parts = [q for _, q in a["fragments"]]
    relation = {"merge": "人工合并", "split": "人工拆分"}.get(
        a["boundary"], row["trace"]["relation"]
    )
    case = Case(
        caseId=a["confirmation"][:16],
        finalCode=row["finalCode"],
        unitTMU=row["unitTMU"],
        totalTMU=row["totalTMU"],
        ruleVersion=row["ruleVersion"],
        status=choice.reviewer,
        unitId=row["codingUnit"]["unitId"],
        reviewer=choice.reviewer,
        source=row["sourceText"],
        standard=row["standardDescription"],
        family=row["actionFamily"],
        rules=row["ruleIds"],
        boundaries=relation + " · " + " / ".join(parts),
        parameters={
            **row["parameters"],
            "数量": row["quantity"],
            "频率": row["frequency"],
        },
        rejected=choice.rejected.strip(),
        scope=scope,
        station=row["station"] if scope == "工站" else "",
        material=value("material"),
        equipment=value("equipment"),
        approval=a["confirmation"],
        card=fingerprint(rules),
    ).model_dump()
    keys = ("scope", "station", "material", "equipment", "source", "boundaries")
    return [x for x in items if any(x[k] != case[k] for k in keys)] + [case]
