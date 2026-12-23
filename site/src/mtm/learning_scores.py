"""Scoring masks come only from reviewed, aligned labels, never replay outputs."""
from .learning_align import coded, display_code, equivalent, options, sequence_paths

FIELDS = ("semantic", "standard", "boundary", "object", "quantity", "frequency", "parameters",
          "code", "formal", "candidate", "omitted", "wrongBlock", "codeCoverage", "unsafeNegative")


def score_unit(unit, link, state, rows, differences):
    scores = dict.fromkeys(FIELDS)
    active = [r for r in rows if coded(r)]
    status = unit.get("status")
    keys = {d["field"] for d in differences}
    if not link["matched"] or link.get("problem") or state["validity"]!="accepted":
        return scores
    if unit["codes"]:
        paths = options(unit)
        primary = [display_code(r) for r in active]
        formal = [r.get("finalCode","") for r in active]
        choices = [set(r.get("candidates",()))|{display_code(r)} for r in active]
        scores.update(
            code=primary in paths,
            formal=formal in paths,
            candidate=any(len(seq)==len(choices) and all(c in group for c,group in zip(seq,choices))
                          for seq in paths),
            omitted=not active,
            wrongBlock=any(r.get("outputState")=="已阻断" for r in active),
            codeCoverage=bool(choices) and all(any(group) for group in choices),
        )
    if status=="否定":
        scores["unsafeNegative"]=any(display_code(r) or r.get("candidates") for r in active)
    if status in ("独立","合并","并行","否定","不独立计码") or any(
        e.get("relation") for e in unit.get("events",())
    ):
        scores["boundary"]=not keys.intersection({"events.group","events.relation","status","mapping","unitCount"})
    if unit.get("standardDescription") and (rows or status not in ("否定","不独立计码")):
        scores["standard"]="standardDescription" not in keys
    for name in ("quantity","frequency"):
        if unit.get(name) is not None:
            scores[name]=name not in keys
    if any(v is not None for name in ("parameters","parameterSources")
           for v in (unit.get(name) or {}).values()):
        scores["parameters"]=not any(k.startswith(("parameters.","parameterSources.")) for k in keys)
    claims = unit.get("events",[])
    if any(e.get("object") for e in claims):
        scores["object"]=not keys.intersection({"events.object","events"})
    elif unit.get("standardDescription"):
        # A concrete patient actually present in the reviewed sentence is evidence.
        # Pronouns and inferred model attributes are not independent object labels.
        from .learning_correct import _roles
        from .sequence import refers
        import re
        objects = []
        for r in _roles(unit["standardDescription"]):
            name = r.get("object", "")
            if r["actionConcept"] == "inspect":
                name = re.sub(r"[（(](?:是否|有无|能否|有没有)[^()（）]*[)）]$", "", name)
            if name and not refers(name) and name in unit["standardDescription"]:
                objects.append(name)
        if objects and len(set(objects))==1 and status not in ("否定","不独立计码"):
            scores["object"]=any(equivalent(objects[0],r.get("input",{}).get("object")) for r in rows)
    if claims or unit.get("actionFamily"):
        scores["semantic"]=not any(k=="actionFamily" or k.startswith("events") or k=="execution" for k in keys)
    elif status=="否定":
        scores["semantic"]=scores["boundary"]
    for k in state.get("maskedFields",()):
        scores[k]=None
    return scores


def formal_sequence(grade, states):
    # Extra coded predictions count against whole-question correctness. No
    # prediction-dependent exclusion of a labelled omission or an extra act.
    if (not any(u["codes"] for u in grade.units) or any(
        states[u["unitId"]]["firstCorrect"] is None
        or states[u["unitId"]].get("maskedFields")
        or not u["codes"] and u.get("status") not in ("否定","不独立计码")
        for u in grade.units)):
        return None
    actual = [grade.align.rows[i].get("finalCode","") for i in grade.align.code_indices]
    return bool(sequence_paths(grade.units,actual)[0]
                and all(s["scores"].get("formal") is not False and not s["scores"].get("unsafeNegative")
                        for s in states.values()))
