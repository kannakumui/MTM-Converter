import csv
import io
import json
from pathlib import Path
from unittest import IsolatedAsyncioTestCase

from pydantic import ValidationError

from mtm.export import serialize
from mtm.llm import Unit
from mtm.models import ConvertRequest, Provider, Worksheet
from mtm.pipeline import convert, recode


class RoundTrip(IsolatedAsyncioTestCase):
    def setUp(self):
        self.rules = json.loads(
            (Path(__file__).resolve().parents[1] / "rules" / "mtm-uas.json").read_text("utf-8")
        )
        self.defaults = self.rules["参数"]["默认值"]

    async def test_trace_and_reimport(self):
        raw = {
            "station": "ST29",
            "groups": [
                {
                    "groupId": "4",
                    "actions": [
                        {"id": "a", "stepId": "4.3", "timestamp": 0, "text": "左手从料架取出密封圈。"},
                        {"id": "b", "stepId": "4.4", "timestamp": "00:03", "text": "将其放入夹具。"},
                    ],
                }
            ],
        }
        r = await convert(
            ConvertRequest(text=json.dumps(raw), format="json"), self.rules, self.defaults, None, ""
        )
        (a,) = r["rows"]
        self.assertEqual(
            (a["code"], a["groupId"], a["stepId"], a["timestamp"]), ("AA2", "4", "4.3", "0 / 00:03")
        )
        events = a["trace"]["events"]
        self.assertEqual(events[-1]["refersTo"], events[0]["id"])
        for seg, event in zip(r["segments"], events):
            self.assertEqual(seg["text"][event["start"] : event["end"]], event["quote"])
        a["code"] = "FAKE"
        encoded = serialize(r, "json", self.defaults)
        back = await convert(
            ConvertRequest(text=encoded.decode(), format="json"),
            self.rules,
            {**self.defaults, "距离档": 1},
            None,
            "",
        )
        self.assertEqual(back["rows"][0]["code"], "AA1")
        self.assertNotIn("距离档", back["rows"][0]["input"]["parameters"])
        sheet = Worksheet(
            segments=r["segments"],
            inputs=[dict(a["input"], standardDescription="按下绿按钮。", reparse=True)],
        )
        result = recode(sheet, self.rules, self.defaults)
        self.assertEqual(result["rows"][0]["code"], "")
        self.assertEqual(result["rows"][0]["reviewStatus"], "类别冲突")
        result["rows"][0]["station"] = "=123"
        exported = list(csv.DictReader(io.StringIO(serialize(result, "csv", {}).decode("utf-8-sig"))))
        self.assertEqual(exported[0]["工站"], "'=123")

    async def test_unknown_and_provider_boundary(self):
        with self.assertRaisesRegex(ValueError, "启用"):
            await convert(
                ConvertRequest(text="按下按钮。", mode="ai"), self.rules, self.defaults, Provider(), ""
            )
        self.assertNotIn("code", Unit.model_json_schema()["properties"])
        with self.assertRaises(ValidationError):
            Worksheet.model_validate(dict(inputs=[dict(code="AA2")]))
        result = await convert(
            ConvertRequest(text="手部被遮挡，疑似取出成品。\n等待设备运行。"),
            self.rules,
            self.defaults,
            None,
            "",
        )
        self.assertEqual(
            [(a["code"], a["status"]) for a in result["rows"]], [("", "需核实"), ("", "确认")]
        )
