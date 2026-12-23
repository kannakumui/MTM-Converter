"""Local knowledge revisions. No executable patterns, code assignments, or self-approval."""

from copy import deepcopy
from functools import lru_cache
from pathlib import Path
import json
from . import lexicon, retrieval
from .review import fingerprint


@lru_cache(maxsize=1)
def source():
    return json.loads(
        (Path(__file__).parent.parent / "industrial" / "patterns.json").read_text(
            "utf8"
        )
    )


def clean(x):
    if not isinstance(x, dict) or not set(x) <= {
        "custom",
        "disabled",
        "templates",
        "revision",
        "note",
        "resolved",
    }:
        raise ValueError("知识包字段无效，请导入软件导出的知识版本")
    data = {
        k: deepcopy(x.get(k, []))
        for k in ("custom", "disabled", "templates", "resolved")
    }
    if any(not isinstance(v, list) for v in data.values()):
        raise ValueError("知识库应为列表")
    if not all(isinstance(i, str) and len(i) < 320 for i in data["resolved"]):
        raise ValueError("复核记录无效")
    for t in data["templates"]:
        if (
            not isinstance(t, dict)
            or not t.keys()
            <= {"pattern", "source", "concept", "status", "enabled", "frequency"}
            or t.get("status") not in ("待确认", "已审核")
            or type(t.get("enabled")) != bool
            or not isinstance(t.get("source"), str)
        ):
            raise ValueError("模板状态或来源无效")
    if len(json.dumps(data, ensure_ascii=False)) > 480000:
        raise ValueError("单个知识版本过大，请减少自定义词条")
    return data


def activate(d):
    retrieval.configure(d["templates"])
    lexicon.configure(d["custom"], d["disabled"])


class History:
    def __init__(self, prefs):
        self.now = clean(prefs.get("vocabulary", {}))
        self.log = [
            {**clean(s), "note": str(s.get("note", ""))[:150]}
            for s in prefs.get("versions", [])[-8:]
        ]
        self.now["note"] = str(prefs.get("vocabulary", {}).get("note", "初始版本"))[
            :150
        ]
        activate(self.now)

    def update(self, d):
        candidate = clean(self.log[int(d["back"])] if "back" in d else d["data"])
        if d.get("imported"):
            for item in candidate["custom"]:
                if not isinstance(item, dict):
                    raise ValueError("导入词条无效")
                item.update(status="待确认", enabled=False)
            for item in candidate["templates"]:
                item.update(status="待确认", enabled=False)
            candidate["resolved"] = []
            candidate["disabled"] = []
        candidate["note"] = str(d.get("note", "人工调整"))[:150]
        try:
            activate(candidate)
        except Exception:
            activate(self.now)
            raise
        self.log = (self.log + [self.now])[-8:]
        while (
            len(self.log) > 1 and len(json.dumps(self.log, ensure_ascii=False)) > 850000
        ):
            self.log.pop(0)
        self.now = candidate

    def inspect(self):
        def meta(d):
            keys = {x["id"]: fingerprint(x) for x in d["custom"]}
            keys.update({"停用 " + i: "停用" for i in d["disabled"]})
            keys.update(
                {
                    x["pattern"] + " · " + x["concept"]: fingerprint(x)
                    for x in d["templates"]
                }
            )
            keys.update({"复核 " + i: "复核" for i in d["resolved"]})
            return keys

        current = meta(self.now)

        def changes(d):
            prev = meta(d)
            return dict(
                note=d["note"],
                revision=fingerprint(d)[:10],
                added=sorted(current.keys() - prev.keys()),
                removed=sorted(prev.keys() - current.keys()),
                modified=sorted(
                    k for k in prev.keys() & current.keys() if prev[k] != current[k]
                ),
            )

        return dict(
            entries=lexicon.entries(),
            ontology=lexicon.ontology(),
            stats=lexicon.stats(),
            aggregate=source(),
            data=self.now,
            revision=fingerprint(self.now)[:10],
            versions=[changes(s) for s in self.log],
        )
