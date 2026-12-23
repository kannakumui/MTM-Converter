"""Validate the read-only data source before a V2.2 release, without a model or a journal."""

import json
import math
import sys
from pathlib import Path

src = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(src))
from mtm.reference_frames import index, signature
from mtm.reference_index import VERSION, library, lookup, pattern


def check():
    card = json.loads((src / "rules/mtm-uas.json").read_text("utf8"))
    data = json.loads((src / "industrial/reviewed.json").read_text("utf8"))
    entries = data["entries"]
    if sys.argv[1:] == ["--reindex"]:
        for t in entries:
            t.pop("frame", None)
            key = signature(t)
            if key:
                t["frame"] = key

        def compact(obj):
            return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))

        head = compact({k: v for k, v in data.items() if k != "entries"})[:-1]
        (src / "industrial/reviewed.json").write_text(
            head + ',"entries":[' + ",\n".join(compact(t) for t in entries) + "]}\n", "utf8"
        )
    legal = set(card["编码"]["允许清单"])
    assert data["version"] == VERSION and data["card"] == card["版本"]
    assert len(legal) == 77
    assert len(library()[0]) == len(entries) == len({t["id"] for t in entries})
    active = priority = omitted = unknown = 0
    for t in entries:
        text, units = t["text"], t["units"]
        e, kind, locate = lookup(text)
        assert t.get("frame") == signature(t), t["id"]
        assert kind == "exact" and e["id"] == t["id"], t["id"]
        priority += bool(t.get("priority"))
        omitted += not units
        if not units or t.get("priority") or t.get("conditional"):
            assert t.get("review"), t["id"]
        if units and not t.get("conditional"):
            assert tuple(t["anchors"]) == pattern(text).key, t["id"]
        else:
            assert not t.get("anchors"), t["id"]
        for u in units:
            active += 1
            assert u["code"] in legal and u["spans"], t["id"]
            if t.get("priority"):
                assert u["action"].strip(), t["id"]
            if u.get("unitOnly"):
                unknown += 1
                assert u["q"] is None and u["code"] == "KA" and t["conditional"]
            else:
                assert math.isfinite(u["q"]) and u["q"] > 0, t["id"]
            assert math.isfinite(u["f"]) and u["f"] > 0
            if u["code"].startswith("B"):
                assert u["q"] == 1
            for a, b in u["spans"]:
                assert 0 <= a < b <= len(text) and text[a:b].strip()
                assert text[locate(a, True) : locate(b, False)].strip() == text[a:b].strip(), t["id"]
    counts = (len(entries), priority, active, omitted, unknown)
    assert counts == (2600, 141, 4402, 181, 5), counts
    print("Unanimous role patterns, sources", len(index()), sum(map(len, index().values())))
    print(VERSION, "cases, priority, coded units, no separate charge, unknown travel", counts)


if __name__ == "__main__":
    check()
