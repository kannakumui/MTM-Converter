"""Boundary checks for local extraction using the actual versioned vocabulary."""

import json
import unittest
from pathlib import Path

from mtm.models import Action
from mtm.semantic import parse_local, standardize

RULES = json.loads(
    (Path(__file__).resolve().parents[1] / "rules" / "mtm-uas.json").read_text(encoding="utf8")
)


def parse(*texts):
    segments = [{"id": f"s{i + 1}", "text": text} for i, text in enumerate(texts)]
    return [Action.model_validate(action).facts() for action in parse_local(segments, RULES)]


class Semantics(unittest.TestCase):
    def test_transfer_across_segments(self):
        rows = parse("右手从料盘中取出零件（取30cm）。", "将其放入夹具（放40cm）并松手。")
        self.assertEqual(len(rows), 1)
        self.assertEqual(standardize(rows[0]), "右手从料盘拿取零件放入夹具。")
        self.assertEqual(rows[0]["segmentIds"], ["s1", "s2"])
        self.assertEqual(rows[0]["parameters"], {"距离cm": 40})
        self.assertFalse(rows[0]["issue"])

    def test_independent_check(self):
        rows = parse("拿取零件至检查位，目视检查表面是否有裂纹，再装入夹具。")
        self.assertEqual([x["actionFamily"] for x in rows], ["A", "VA", "P"])
        self.assertEqual(rows[-1]["object"], "零件")
        self.assertTrue(all(not row["issue"] for row in rows))

    def test_storage_to_fixture(self):
        rows = parse("双手弯腰从料箱取出0.8kg的M10垫片并起身，步行2米，将其紧密放入夹具。")
        self.assertEqual([x["actionFamily"] for x in rows], ["K", "A", "K"])
        self.assertEqual(rows[1]["object"], "M10垫片")
        self.assertEqual(rows[1]["parameters"], {"重量kg": 0.8, "放置": "紧密"})
        self.assertEqual(rows[2]["quantity"], 2)
        self.assertIsNone(rows[1]["quantity"])

    def test_tool_trigger_and_evidence(self):
        rows = parse(
            "取扫码枪，对准条码，按下扳机扫码并放回挂架。",
            "未再次按下按钮，等待设备加工。",
            "操作者被遮挡，可能正在扫码。",
        )
        self.assertEqual([x["actionFamily"] for x in rows[:4]], ["H", "B", "B", "PROC"])
        self.assertTrue(all(not row["issue"] for row in rows[:2]))
        self.assertEqual(rows[2]["evidence"], "negated")
        self.assertEqual(rows[-1]["evidence"], "uncertain")
        self.assertIn("挂架", standardize(rows[0]))

    def test_mentions_and_simultaneous_actions(self):
        rows = parse("每8件操作一次，按下按钮。", "左手拿起螺母放入料盒，同时右手按下开关。")
        self.assertEqual(rows[0]["frequency"], 0.125)
        self.assertTrue(rows[1]["parallelGroup"])
        self.assertEqual(rows[1]["parallelGroup"], rows[2]["parallelGroup"])
        self.assertTrue(rows[2]["issue"])

    def test_pronouns_holds_and_incomplete_evidence(self):
        (transfer,) = parse("工人从料盒中拿出螺丝并将其放入夹具")
        self.assertEqual(standardize(transfer), "从料盒拿取螺丝放入夹具。")
        pick, denied = parse("拿起螺丝，暂不放入夹具")
        self.assertFalse(pick["target"])
        self.assertEqual(denied["evidence"], "negated")
        left, right = parse("左手拿取螺丝，同时右手扶住夹具")
        self.assertEqual(left["parallelGroup"], right["parallelGroup"])
        self.assertTrue(left["parallelGroup"])
        self.assertEqual(right["hand"], "右手")
        (place,) = parse("将零件放入夹具")
        self.assertTrue(place["issue"])

    def test_transfer_auxiliaries_and_tool_use(self):
        (row,) = parse("取出销轴，移动至夹具，对准孔位放入夹具，松手。")
        self.assertEqual((row["object"], row["target"], row["method"]), ("销轴", "夹具", "对准孔位"))
        tool, operation = parse("取电动螺丝刀拧紧螺钉后放回挂架。")
        self.assertEqual((tool["actionFamily"], operation["actionFamily"]), ("H", "Z"))
        self.assertFalse(tool["issue"])


if __name__ == "__main__":
    unittest.main()
