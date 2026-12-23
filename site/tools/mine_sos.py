"""Produce anonymized counts only. Run on extracted JSON rows outside dist/."""

from pathlib import Path
from collections import Counter
import json, sys

base = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(base / "src"))
from mtm.retrieval import mine
from mtm import lexicon


def aggregate(rows):
    totals = Counter()
    for i in range(0, len(rows), 200):
        for item in mine(rows[i : i + 200]):
            totals[item["kind"], item["concept"], item["value"]] += item["count"]
    patterns = []
    kinds = Counter()
    for (kind, concept, value), count in totals.most_common():
        kinds[kind] += 1
        if kind == "句型" and count > 1 and concept in lexicon.ontology():
            patterns.append(
                dict(
                    concept=concept,
                    pattern=value,
                    frequency=count,
                    status="待确认",
                    source="MOE1 · 文本结构统计",
                )
            )
    return dict(
        version=1,
        documents=len({x["documentId"] for x in rows}),
        rows=len(rows),
        distinct=len({x["text"] for x in rows}),
        kinds=kinds,
        patterns=patterns,
    )


if __name__ == "__main__":
    rows = json.loads(Path(sys.argv[1]).read_text(encoding="utf8"))
    data = aggregate(rows)
    print(
        data["documents"],
        data["rows"],
        data["distinct"],
        data["kinds"],
        len(data["patterns"]),
    )
    (base / "src" / "industrial" / "patterns.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
