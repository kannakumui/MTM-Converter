"""Tests against the supplied card and representative evidence boundaries."""

import copy
import json
import unittest
from pathlib import Path

from mtm.engine import encode, validate_rules


class DecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "rules" / "mtm-uas.json"
        cls.library = json.loads(path.read_text(encoding="utf-8"))
        validate_rules(cls.library)

    def test_code_range_and_confirmed_rows(self):
        # Check the finite card once, including the five suffix-free basic operations.
        seen = set()
        for row in self.library["编码"]["条件表"]:
            for distance in (1, 2, 3) if row["需距离后缀"] else (None,):
                parameters = dict(row["条件"])
                if distance:
                    parameters["距离档"] = distance
                result = encode(
                    dict(actionFamily=row["类别"], parameters=parameters, quantity=1, frequency=1),
                    {},
                    self.library,
                )
                expected = row["基础码"] + (str(distance) if distance else "")
                self.assertEqual(result["code"], expected)
                self.assertEqual(result["status"], "确认")
                seen.add(result["code"])
        self.assertEqual(seen, set(self.library["编码"]["允许清单"]))

    def test_measurements_and_default_scope(self):
        action = dict(actionFamily="A", code="AN3", parameters={"重量kg": 1, "距离cm": 20})
        result = encode(action, {"放置": "紧密", "距离档": 3}, self.library)
        self.assertEqual(result["code"], "AC1")
        self.assertEqual(result["status"], "待确认-假设")
        self.assertEqual(result["ruleIds"], ["P1:AC"])
        self.assertNotIn("重量档", "".join(result["assumptions"]))
        self.assertNotIn("距离档", "".join(result["assumptions"]))
        action["parameters"] = {"重量kg": 8, "距离cm": 50, "难搬": True}
        result = encode(action, {}, self.library)
        self.assertEqual(result["code"], "AL2")
        self.assertNotIn("抓取", result["parameters"])
        self.assertIn("A02", result["ruleIds"])

    def test_insufficient_evidence_and_process(self):
        for action in [
            {"actionFamily": "A", "evidence": "negated"},
            {"actionFamily": "P", "issue": "初始持有状态待核实"},
            {"actionFamily": "H", "evidence": "uncertain"},
            {"actionFamily": "PROC"},
            {"actionFamily": ""},
        ]:
            result = encode(action, {}, self.library)
            self.assertEqual(result["code"], "")
            self.assertEqual(result["assumptions"], [])
            self.assertTrue(result["reviewReason"])
        proposed = encode(
            dict(actionFamily="H", evidence="inferred", issue="工具归位待核实"), {}, self.library
        )
        self.assertEqual((proposed["code"], proposed["status"]), ("", "待确认-补全"))
        self.assertEqual(proposed["candidates"], ["HA2"])

    def test_invalid_or_unavailable_facts(self):
        cases = [
            ("A", {"距离cm": 81}),
            ("A", {"重量kg": 9, "难搬": True}),
            ("A", {"重量档": "轻", "重量kg": 5}),
            ("A", {"距离档": True}),
            ("A", {"抓取": "满手", "放置": "紧密"}),
            ("Z", {}),
            ("K", {"类型": "行走或符合条件的转身及台阶"}),
        ]
        for family, params in cases:
            result = encode(dict(actionFamily=family, parameters=params), {}, self.library)
            self.assertEqual((result["code"], result["status"]), ("", "需核实"))
            self.assertTrue(result["reviewReason"])

    def test_conflicts_and_card_boundary(self):
        rules = copy.deepcopy(self.library)
        rows = rules["编码"]["条件表"]
        rows[1]["条件"] = dict(rows[0]["条件"])
        with self.assertRaisesRegex(ValueError, "冲突"):
            validate_rules(rules)
        result = encode({"actionFamily": "A"}, {}, rules)
        self.assertEqual(result["code"], "")
        self.assertEqual(result["candidates"], ["AA2", "AB2"])
        rules = copy.deepcopy(self.library)
        rules["编码"]["允许清单"].append("AA4")
        with self.assertRaisesRegex(ValueError, "清单"):
            validate_rules(rules)


if __name__ == "__main__":
    unittest.main()
