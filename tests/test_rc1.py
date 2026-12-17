"""Targeted regression tests using the supplied rule book and installed ZEN."""

import json
from pathlib import Path
from unittest import IsolatedAsyncioTestCase

from mtm.engine import encode
from mtm.models import ConvertRequest, Worksheet
from mtm.pipeline import convert, recode
from mtm.review import after


class Reliability(IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = json.loads(
            (Path(__file__).resolve().parents[1] / "rules" / "mtm-uas.json").read_text("utf8")
        )
        cls.defaults = cls.rules["参数"]["默认值"]

    async def analyze(self, text):
        return await convert(ConvertRequest(text=text), self.rules, self.defaults, None, "")

    def edit(self, result, inputs, defaults=None):
        return recode(
            Worksheet(segments=result["segments"], inputs=inputs), self.rules, defaults or self.defaults
        )

    async def test_negation_has_no_phantom_row(self):
        result = await self.analyze("右手伸手去按启动按钮，但最终没有按下。")
        self.assertEqual(result["rows"], [])
        self.assertEqual([e["completion"] for e in result["excluded"]], ["已观察", "计划", "否定"])
        for e in result["excluded"]:
            self.assertEqual(result["segments"][0]["text"][e["start"] : e["end"]], e["quote"])
        old = dict(
            segmentIds=["s1"], actionFamily="B", object="启动按钮", standardDescription="按下启动按钮。"
        )
        self.assertFalse(self.edit(result, [old])["rows"])
        scope = await self.analyze(
            "左手从料盒拿取销子放入夹具，但未按下按钮。\n如果指示灯变红，按下复位按钮。\n正在取出压块。"
        )
        self.assertEqual([r["code"] for r in scope["rows"]], ["AA2"])
        self.assertEqual({e["completion"] for e in scope["excluded"]}, {"否定", "条件", "进行中"})

    async def test_control_repetition(self):
        result = await self.analyze("右手连续按下启动按钮三次。")
        first, follow = result["rows"]
        self.assertEqual((first["actionFamily"], first["code"], first["quantity"]), ("B", "BA2", 1))
        self.assertEqual((follow["actionFamily"], follow["code"], follow["quantity"]), ("Z", "", 2))
        self.assertEqual(follow["reviewStatus"], "缺少必要参数")
        self.assertFalse(self.edit(result, [first["input"]])["rows"][0]["code"])
        changed = self.edit(result, [first["input"], dict(follow["input"], quantity=3)])
        self.assertFalse(any(r["code"] for r in changed["rows"]))
        self.assertFalse(encode(dict(actionFamily="B", quantity=3), self.defaults, self.rules)["code"])
        for raw, code in [
            ("右手转动手轮三圈（到手轮30cm，手轮直径12cm）。", "ZA2"),
            ("右手连续按下并松开按钮三次。", "ZB2"),
            ("按下按钮三次，每次单向按压，行程15毫米。", "ZA1"),
        ]:
            first, second = (await self.analyze(raw))["rows"]
            self.assertEqual((first["code"], second["code"]), ("BA2", code))

    async def test_category_edit_and_confirmation(self):
        result = await self.analyze("弯腰后起身。")
        row = result["rows"][0]
        self.assertEqual((row["standardDescription"], row["code"]), ("弯腰并起身。", "KB"))
        approved = dict(row["input"], confirmation=row["audit"]["fingerprint"])
        valid = self.edit(result, [approved])["rows"][0]
        self.assertEqual((valid["reviewStatus"], valid["finalCode"]), ("已人工确认", "KB"))
        invalid = self.edit(
            result, [dict(approved, actionFamily="B", parameters={"类型": "单一", "距离档": 2})]
        )["rows"][0]
        self.assertEqual(
            (invalid["reviewStatus"], invalid["code"], invalid["audit"]["after"]),
            ("类别冲突", "", "未执行"),
        )
        self.assertTrue(invalid["audit"]["invalidated"])
        new = self.edit(result, [approved], {**self.defaults, "频率": 0.5})["rows"][0]
        self.assertFalse(new["eligible"])
        self.assertTrue(new["audit"]["invalidated"])
        self.assertTrue(
            after(
                row["input"], row["standardDescription"], dict(row, code="KC"), self.rules, self.defaults
            )
        )
        self.assertTrue(
            after(
                row["input"], row["standardDescription"], dict(row, quantity=2), self.rules, self.defaults
            )
        )

    async def test_context_and_empty_evidence(self):
        rows = (
            await self.analyze("启动按钮被标记为红色。\n右手从料盒取出三枚卡簧，逐个放入三个定位槽。")
        )["rows"]
        self.assertFalse(any(r["code"] for r in rows))
        self.assertEqual(rows[-1]["input"]["object"], "三枚卡簧")
        rows = (await self.analyze("左手从料盘拿起密封圈，目视检查有无毛刺，再将其装入阀体。"))["rows"]
        self.assertEqual([r["actionFamily"] for r in rows], ["A", "VA", "P"])
        self.assertEqual(rows[-1]["trace"]["events"][0]["refersTo"], rows[0]["trace"]["events"][0]["id"])
        sample = await self.analyze("左手从料架取出衬套（重量0.5kg，距离20cm），将其放入夹具。")
        row = sample["rows"][0]
        self.assertEqual(row["code"], "AA1")
        changed = self.edit(sample, [dict(row["input"], parameters={"重量kg": 5, "距离cm": 20})])
        self.assertEqual(changed["rows"][0]["reviewStatus"], "规则冲突")
