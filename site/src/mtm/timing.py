"""P1 nominal times. Estimates are inclusive, never added to the confirmed subtotal."""

import json
from decimal import Decimal
from pathlib import Path

CARD = json.loads(
    (Path(__file__).resolve().parents[1] / "rules" / "standard-time.json").read_text(
        "utf8"
    )
)
TMU = {
    **CARD["fixedTMU"],
    **{
        f"{base}{i}": value
        for base, values in CARD["distanceTMU"].items()
        for i, value in enumerate(values, 1)
    },
}
SECONDS = Decimal(str(CARD["secondsPerTMU"]))


def _number(x):
    n = float(x)
    if not n < float("inf"):
        raise ValueError("工时结果过大，请核对数量及频率")
    return n


def measure(rows):
    confirmed = provisional = Decimal(0)
    for row in rows:
        official = row["eligible"] and bool(row["finalCode"])
        code = row["finalCode"] if official else row["candidateCode"]
        unit = TMU.get(code)
        row.update(
            unitTMU=unit, totalTMU=None, estimatedSeconds=None, confirmedSeconds=None
        )
        # Unresolved overlaps, alternatives and machine waits never add to a human cycle.
        if not unit or row["parallelGroup"] or row["audit"]["issues"]:
            continue
        tmu = unit * Decimal(str(row["quantity"])) * Decimal(str(row["frequency"]))
        seconds = _number(tmu * SECONDS)
        row.update(
            totalTMU=_number(tmu),
            estimatedSeconds=seconds,
            confirmedSeconds=seconds if official else None,
        )
        if official:
            confirmed += tmu
        else:
            provisional += tmu
    return dict(
        source=CARD["source"],
        secondsPerTMU=CARD["secondsPerTMU"],
        estimatedTMU=_number(confirmed + provisional),
        confirmedTMU=_number(confirmed),
        estimatedSeconds=_number((confirmed + provisional) * SECONDS),
        confirmedSeconds=_number(confirmed * SECONDS),
        candidateTMU=_number(provisional),
        candidateSeconds=_number(provisional * SECONDS),
        omittedCount=sum(r["totalTMU"] is None for r in rows),
    )
