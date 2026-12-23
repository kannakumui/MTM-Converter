"""Evaluate the fixed UAS collect table with @gorules/zen-engine-wasm."""

import json
from functools import lru_cache
from js import zenMatch


class Table:
    def __init__(self, table):
        # Only enumerated, pre-validated cell values and fixed field names reach ZEN.
        fields = [c["field"] for c in table["inputs"]]
        if table["hitPolicy"] != "collect" or fields != ["family", "weight", "grip", "precision", "kind"]:
            raise ValueError("不支持此决策表结构")
        cases = [" and ".join(f"{k} == {r[k]}" for k in fields if k in r) for r in table["rules"]]
        self.expression = "[" + ", ".join(cases) + "]"
        self.size = len(cases)

    @lru_cache(maxsize=512)
    def _collect(self, data):
        mask = json.loads(zenMatch(self.expression, data))
        if not isinstance(mask, list) or len(mask) != self.size or any(type(x) is not bool for x in mask):
            raise ValueError("决策表结果格式无效")
        return {"result": [{"rowIndex": i} for i, ok in enumerate(mask) if ok]}

    def evaluate(self, facts):
        return self._collect(json.dumps(facts, ensure_ascii=False, sort_keys=True))


def create_decision(data):
    return Table(json.loads(data)["nodes"][1]["content"])
