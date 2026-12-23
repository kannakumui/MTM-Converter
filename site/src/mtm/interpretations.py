"""Only alternatives admitted by the same professional card may be offered."""

from .policy import policy
from .language import standardize
from .engine import encode
from .review import after, before
from .parameters import resolve


def choices(a, ref, desc, trace, idx, segments, profiles, rules, defaults, primary):
    if not ref or not ref.get("suggestions") or a["repeatRole"] or a["choice"]:
        return []
    valid = []
    if primary.get("code"):
        valid.append(
            dict(
                code=primary["code"],
                family=a["actionFamily"],
                parameters={},
                condition=rules["句型"][a["actionFamily"]]["进入条件"],
                assumptions=primary["assumptions"],
            )
        )
    for option in ref["suggestions"]:
        f = option["family"]
        if not f or f == "PROC" or f == a["actionFamily"] or not option["condition"]:
            continue
        applicable = policy(rules)["参数字段"][f]
        params = {k: v for k, v in a["parameters"].items() if k in applicable and k != "类型"}
        params.update(option["parameters"])
        trial = {
            **a,
            "actionFamily": f,
            "parameters": params,
            "standardDescription": "",
            "manualFields": [*a["manualFields"], "actionFamily"],
            "ruleHints": [],
        }
        action, _, errors = resolve(trial, ref, segments, profiles, rules)
        language = standardize(action)
        if errors or before(action, language, trace, idx, rules, defaults)[0]:
            continue
        decision = encode({**action, "issue": "", "evidence": "explicit"}, defaults, rules)
        if not decision["code"] or after(action, language, decision, rules, defaults):
            continue
        valid.append({**option, "code": decision["code"], "assumptions": decision["assumptions"]})
    return valid if len(valid) > 1 else []
