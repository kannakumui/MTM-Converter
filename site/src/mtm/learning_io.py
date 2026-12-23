"""Learning Center transport. Keep the question and answer contracts disjoint.

Only parsed question fields can reach a first prediction. The importer checks
structure and identity. Applicability of a well-formed label, including the
active rule version and code whitelist, belongs to the per-case evaluator.
"""

import csv
import hashlib
import io
import json
import re
import textwrap
from pathlib import Path
from typing import Annotated, Literal, get_args

from pydantic import AfterValidator, Field, ValidationError, model_validator

from .inputs import CLOCK, NUMBER, STATION, read_segments
from .models import Parameters, Segment
from .models_base import Completion, Family, Number, Record, Relation

QUESTIONS = "mtm-learning-questions/1"
ANSWERS = "mtm-learning-answers/1"
_ID = r"[A-Za-z0-9一-鿿][A-Za-z0-9一-鿿_.-]{0,95}"
_RESERVED = {
    "__proto__",
    "constructor",
    "prototype",
    "toString",
    "toLocaleString",
    "valueOf",
    "hasOwnProperty",
    "propertyIsEnumerable",
    "isPrototypeOf",
}


def _id(value):
    if value in _RESERVED:
        raise ValueError("请换用非保留名称作为 ID")
    return value


def _case_id(value):
    # IDs are opaque text keys, kept intact across XLSX, CSV and local storage.
    if value != value.strip() or re.search(r"[\x00-\x1f]", value):
        raise ValueError("题号不能含首尾空白、制表符或换行")
    return value


CaseId = Annotated[str, Field(min_length=1, max_length=32767), AfterValidator(_case_id)]
Identifier = Annotated[str, Field(pattern=f"^{_ID}$"), AfterValidator(_id)]
Code = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,31}$"), AfterValidator(str.upper)]
Count = Annotated[Number, Field(ge=0)]
Text = Annotated[str, Field(max_length=200)]
Status = Literal[
    "独立",
    "合并",
    "不独立计码",
    "待核实",
    "否定",
    "并行",
    "已确定",
    "默认候选",
    "条件候选",
    "已阻断",
]


def _distinct(items, field, title):
    seen = {}
    for i, item in enumerate(items, 1):
        key = getattr(item, field)
        if key in seen:
            raise ValueError(f"第 {i} 和第 {seen[key]} 项的{title} {key} 重复")
        seen[key] = i


# Guard against pasting the answer sheet as text or embedding labelled codes
# in a question. An industrial part name containing a code is still legal.
_ANSWER = re.compile(
    r'(?i)(?:mtm-learning-answers|"(?:codes|expectedUnits|reviewedByUser)"\s*:'
    r"|(?:参考答案|答案|编码|代码|参考码|codes?|answer)\s*[:：=]"
    r"|(?:^|\s|[,，:：=|→])(?:[APH][A-Z][1-3]|[BZ][A-C][1-3]|ZD|K[ABC]|VA)"
    r"(?:[\s,，/|;；、→]+[A-Z]{2}\d?)*(?:\s*[×*x]\s*\d+)?[。.\s]*$)"
)


def _missing_text(gap):
    """Ignore source headers and punctuation, never silently drop an action."""
    for literal in gap.splitlines():
        line = literal.strip(" \t，。；？！,.;?!、")
        for _ in range(4):
            header = CLOCK.match(line) or STATION.match(line) or NUMBER.match(line + " ")
            if not header:
                break
            line = line[header.end() :].strip()
        if line:
            return True
    return False


class SourceSegment(Segment):
    id: Identifier
    text: str = Field(min_length=1)
    station: Text = ""
    groupId: Text = ""
    stepId: Text = ""
    timestamp: Text = ""
    material: Text = ""
    equipment: Text = ""
    hand: Text = ""


class Question(Record):
    caseId: CaseId
    sourceText: str = Field(min_length=1)
    sourceType: Literal["synthetic", "production"]
    scenarioGroup: Text = ""
    station: Text = ""
    segments: list[SourceSegment] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_source(self):
        if _ANSWER.search(self.scenarioGroup):
            raise ValueError("请勿在场景组填入答案")
        if not self.sourceText.strip():
            raise ValueError("缺少原始动作描述")
        if not self.segments:
            segments, _ = read_segments(self.sourceText, self.station, "text")
            self.segments = [SourceSegment.model_validate(s) for s in segments]
        _distinct(self.segments, "id", "片段 ID")
        cursor = 0
        for segment in self.segments:
            literal = segment.text.strip()
            pos = self.sourceText.find(literal, cursor)
            if not literal or pos < 0:
                raise ValueError(f"片段 {segment.id} 与原文或顺序不一致")
            if _missing_text(self.sourceText[cursor:pos]):
                raise ValueError(f"片段 {segment.id} 前还有未标注的原文")
            cursor = pos + len(literal)
            if not segment.station:
                segment.station = self.station
            if not segment.groupId:
                segment.groupId = segment.stepId.split(".")[0] if "." in segment.stepId else "1"
            for value in segment.model_dump(exclude={"id"}).values():
                if _ANSWER.search(value):
                    raise ValueError(f"片段 {segment.id} 含答案字段或代码，请仅导入题目")
        if _missing_text(self.sourceText[cursor:]):
            raise ValueError("最后一个片段后还有未标注的原文")
        if self.sourceText.strip() in get_args(Status) or any(
            _ANSWER.search(line) for line in self.sourceText.splitlines()
        ):
            raise ValueError("原文含答案字段或代码，请仅导入题目")
        return self


class Questions(Record):
    schema_id: Literal[QUESTIONS] = Field(alias="schema")
    batchId: Identifier
    cases: list[Question] = Field(min_length=1)


class Event(Record):
    verb: Text | None = None
    object: Text | None = None
    hand: Text | None = None
    tool: Text | None = None
    origin: Text | None = None
    target: Text | None = None
    quote: str | None = None
    segmentId: Identifier | None = None
    completion: Completion | None = None
    relation: Relation | None = None
    actionConcept: Text | None = None
    quantity: Count | None = None
    order: int | None = Field(default=None, ge=1)


class ExpectedUnit(Record):
    reviewIssue: str | None = None
    invalidCode: str | None = None
    unitId: Identifier
    reviewNote: str | None = None
    codes: list[Code] = Field(default_factory=list)
    acceptableAlternatives: list[Annotated[list[Code], Field(min_length=1)] | Code] = Field(
        default_factory=list
    )
    sourceEvidence: str | None = None
    segmentIds: list[Identifier] | None = None
    standardDescription: str | None = None
    actionFamily: Family | None = None
    parameters: Parameters | None = None
    quantity: Count | None = None
    frequency: Count | None = None
    parameterSources: dict[Identifier, Annotated[str, Field(max_length=32767)]] | None = None
    status: Status | None = None
    events: list[Event] | None = None

    @model_validator(mode="after")
    def alternatives(self):
        if self.acceptableAlternatives and not self.codes:
            raise ValueError("有可接受的备选序列时请同时给出主序列")
        self.acceptableAlternatives = [
            [a] if isinstance(a, str) else a for a in self.acceptableAlternatives
        ]
        return self


class Answer(Record):
    caseId: CaseId
    expectedUnits: list[ExpectedUnit]
    reviewNote: str = ""

    @model_validator(mode="after")
    def check_units(self):
        _distinct(self.expectedUnits, "unitId", "计码单元 ID")
        return self


class ShortAnswer(Record):
    caseId: CaseId
    codes: list[Code]
    reviewNote: str = ""


class Answers(Record):
    schema_id: Literal[ANSWERS] = Field(alias="schema")
    batchId: Identifier
    ruleVersion: str = Field(min_length=1, max_length=200)
    reviewedByUser: bool
    cases: list[Answer | ShortAnswer] = Field(min_length=1)


def schemas():
    return {
        kind: {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            **model.model_json_schema(by_alias=True),
        }
        for kind, model in (("questions", Questions), ("answers", Answers))
    }


def _json(raw):
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(f"JSON 字段 {key[:60]} 重复")
            obj[key] = value
        return obj

    def invalid(_):
        raise ValueError("JSON 数值必须有限")

    try:
        return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 第 {exc.lineno} 行第 {exc.colno} 列格式有误") from None
    except RecursionError:
        raise ValueError("JSON 嵌套层数过多") from None


def _check(model, obj, where=""):
    try:
        return model.model_validate(obj, strict=True)
    except ValidationError as exc:
        err = exc.errors(include_input=False, include_url=False)[0]
        location = ".".join(
            f"第 {x + 1} 项" if type(x) is int else x
            for x in err["loc"]
            if not isinstance(x, str)
            or (
                x not in ("Answer", "ShortAnswer", "float", "int", "str")
                and not x.startswith(("function-after[", "list["))
            )
        )
        if "ctx" in err and "error" in err["ctx"]:
            reason = str(err["ctx"]["error"])
        elif err["type"] == "missing":
            reason = "缺少必填字段"
        elif err["type"] == "extra_forbidden":
            reason = "不支持该字段，请分开导入题目和答案"
        elif err["type"] == "literal_error":
            reason = f"应为 {err['ctx']['expected']}"
        elif err["type"] == "string_pattern_mismatch" and "Id" in location:
            reason = "ID 限 1 至 96 个汉字、字母、数字、点、横线或下划线，以汉字或字母数字开头"
        else:
            reason = "数据类型、格式或长度不符合模板"
        raise ValueError(" · ".join(x for x in (where, location, reason) if x)) from None


_COLUMNS = {
    "questions": (
        "batchId",
        "caseId",
        "sourceType",
        "scenarioGroup",
        "station",
        "sourceText",
        "segmentId",
        "groupId",
        "stepId",
        "timestamp",
        "hand",
        "material",
        "equipment",
    ),
    "answers": (
        "batchId",
        "caseId",
        "unitId",
        "codes",
        "acceptableAlternatives",
        "sourceEvidence",
        "standardDescription",
        "status",
        "actionFamily",
        "quantity",
        "frequency",
        "segmentIds",
        "parameters",
        "parameterSources",
        "events",
        "reviewNote",
        "ruleVersion",
    ),
}
_NAMES = {
    "批次": "batchId",
    "批次ID": "batchId",
    "题号": "caseId",
    "编号": "caseId",
    "题目ID": "caseId",
    "测试ID": "caseId",
    "来源": "sourceType",
    "来源类型": "sourceType",
    "场景组": "scenarioGroup",
    "工站": "station",
    "原文": "sourceText",
    "动作描述": "sourceText",
    "题目": "sourceText",
    "片段ID": "segmentId",
    "组号": "groupId",
    "步骤": "stepId",
    "时间戳": "timestamp",
    "手别": "hand",
    "物料": "material",
    "设备": "equipment",
    "单元ID": "unitId",
    "代码": "codes",
    "答案": "codes",
    "参考代码": "codes",
    "code": "codes",
    "等价答案": "acceptableAlternatives",
    "证据": "sourceEvidence",
    "标准动作": "standardDescription",
    "状态": "status",
    "类别": "actionFamily",
    "数量": "quantity",
    "频率": "frequency",
    "片段列表": "segmentIds",
    "事件": "events",
    "参数": "parameters",
    "参数来源": "parameterSources",
    "审核备注": "reviewNote",
    "规则版本": "ruleVersion",
}


def _xlsx(text):
    # Use the existing local Excel reader, but reject sources it would skip
    # (hidden sheets, revision history, formulas, etc.) rather than drop rows.
    import zipfile
    from base64 import b64decode
    from binascii import Error as InvalidBase64

    from . import corpus

    class Table:
        rows = None

        def warn(self, msg):
            raise ValueError("请使用单张无公式、无隐藏表或嵌入对象的工作表")

        def table(self, rows, title):
            if self.rows is not None:
                raise ValueError("请把题目和答案分成两个单工作表文件")
            self.rows = []
            for n, values, widths in rows:
                if any(b - a != 1 for a, b in widths.values()):
                    raise ValueError(f"Excel 第 {n} 行含合并单元格，请先拆分")
                filled = {k: v for k, v in values.items() if v.strip()}
                if not filled:
                    continue
                if min(filled) < 1 or max(filled) > 64:
                    raise ValueError(f"Excel 第 {n} 行超出模板列范围")
                self.rows.append((n, [values.get(k, "") for k in range(1, max(filled) + 1)]))

    if text.startswith("data:"):
        text = text.partition(",")[2]
    try:
        raw = b64decode(text, validate=True)
        sheet = Table()
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            corpus.excel(sheet, archive, [0])
    except (
        InvalidBase64,
        zipfile.BadZipFile,
        corpus.ET.ParseError,
        RuntimeError,
        TypeError,
        UnicodeError,
        LookupError,
        OSError,
    ):
        raise ValueError("无法读取 Excel 文件，请使用无加密的 XLSX 工作表") from None
    return sheet.rows or []


def _records(text, fmt):
    if fmt == "xlsx":
        yield from _xlsx(text)
        return
    delimiter = "\t" if fmt == "tsv" else ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        for row in reader:
            if row and any(v.strip() for v in row):
                yield reader.line_num, row
    except csv.Error:
        raise ValueError(f"第 {reader.line_num} 行分隔符或引号不完整") from None


def _sequence(raw):
    if raw.startswith("["):
        return _json(raw)
    return re.split(r"(?:\s*(?:[,，、;；→]|->)\s*|\s+)", raw) if raw else []


def _unit(row):
    codes = row.get("codes", "").strip()
    if codes in get_args(Status):
        if row.get("status", codes) != codes:
            raise ValueError("状态与代码列填写的状态不同")
        row["status"], codes = codes, ""
    if "|" in codes:
        if "acceptableAlternatives" in row:
            raise ValueError("等价答案请仅填写一次")
        codes, row["acceptableAlternatives"] = [t.strip() for t in codes.split("|", 1)]
        if not row["acceptableAlternatives"]:
            raise ValueError("分隔符后缺少等价答案")
    if m := re.fullmatch(r"([A-Za-z][A-Za-z0-9_-]{1,31})\s*[×*xX]\s*(\d+)", codes):
        if "quantity" in row:
            raise ValueError("数量请仅填写一次")
        codes, row["quantity"] = m.groups()
    unit = {"unitId": row.get("unitId", "U01"), "codes": _sequence(codes)}
    if alt := row.get("acceptableAlternatives"):
        unit["acceptableAlternatives"] = (
            _json(alt) if alt.startswith("[") else [_sequence(s.strip()) for s in alt.split("|")]
        )
    for key in ("status", "standardDescription", "actionFamily", "sourceEvidence"):
        if key in row:
            unit[key] = row[key]
    for key in ("parameters", "parameterSources", "events", "quantity", "frequency"):
        if key in row:
            unit[key] = _json(row[key])
    if row.get("unitId") and row.get("reviewNote"):
        unit["reviewNote"] = row["reviewNote"]
    if ids := row.get("segmentIds"):
        unit["segmentIds"] = _json(ids) if ids.startswith("[") else ids.split("|")
    return unit


def _digest(obj):
    data = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()[:10].upper()


def _question(row, source_type):
    raw = row.get("sourceText", "")
    case = {
        "caseId": row.get("caseId") or "Q" + _digest(raw),
        "sourceType": row.get("sourceType", source_type),
        "sourceText": raw,
        "scenarioGroup": row.get("scenarioGroup", ""),
        "station": row.get("station", ""),
    }
    fields = {k: row[k] for k in _COLUMNS["questions"][6:] if k in row}
    if fields:
        case["segments"] = [
            dict(
                id=fields.pop("segmentId", "s1"),
                text=raw,
                station=case["station"],
                **fields,
            )
        ]
    return case


def _rows(kind, text, fmt):
    """Both spreadsheet and text inputs share validation and duplicate handling."""
    if fmt == "txt":
        yield from _lines(text, kind)
        return
    records = iter(_records(text, fmt))
    _, header = next(records, (0, []))
    names = [_NAMES.get(k.strip(), k.strip()) for k in header]
    extras = set(names) - set(_COLUMNS[kind])
    if extras:
        raise ValueError(f"表头含未知列 {min(extras)[:60] or '（空）'}，请核对导入类型")
    if len(names) != len(set(names)):
        raise ValueError("表头重复，检查题号和代码列")
    if kind == "questions" and "sourceText" not in names:
        raise ValueError("题目表头缺少 sourceText（动作描述）")
    if kind == "answers" and "caseId" not in names:
        raise ValueError("答案表头缺少 caseId（题号）")
    for n, values in records:
        if len(values) > len(names) or (fmt != "xlsx" and len(values) < len(names)):
            raise ValueError(f"第 {n} 行与表头列数不一致，含英文逗号的内容请用双引号包住")
        row = {k: v if k == "sourceText" else v.strip() for k, v in zip(names, values) if v.strip()}
        if "caseId" in names and "caseId" not in row:
            raise ValueError(f"第 {n} 行缺少题号 caseId")
        if row.get("sourceType") in ("合成测试", "实际生产"):
            row["sourceType"] = "synthetic" if row["sourceType"] == "合成测试" else "production"
        yield n, row


def _lines(text, kind):
    current = None
    for n, line in enumerate(textwrap.dedent(text).splitlines(), 1):
        if not line.strip():
            continue
        if kind == "questions" and line.startswith("  ") and current:
            current[1]["sourceText"] += "\n" + line.strip()
            continue
        line = line.strip()
        row = {}
        if kind == "questions":
            # A timestamp, step number, station or grammatical subject must
            # remain intact for the existing source parser.
            match = re.fullmatch(rf"({_ID})(?:\t+|\s*[:：|]\s*|\s+)(.+)", line)
            if match and not (CLOCK.match(line) or STATION.match(line)):
                head = match[1]
                if (
                    "\t" in line
                    or re.fullmatch(r"[A-Za-z]+[._-]?\d[\w.-]*", head)
                    or (line[len(head)] in ":：|" and (head.isascii() or re.search(r"\d", head)))
                ):
                    row["caseId"], line = head, match[2]
            # Video transcripts may put a time or station on its own line.
            # Preserve the header as evidence without consuming another case ID.
            if current and "caseId" not in row:
                previous = current[1]["sourceText"].rsplit("\n", 1)[-1]
                if CLOCK.fullmatch(previous) or STATION.fullmatch(previous):
                    current[1]["sourceText"] += "\n" + line
                    continue
            row["sourceText"] = line
        else:
            match = re.fullmatch(rf"({_ID})(?:\s*[:：|,，]\s*|\s+)(.*)", line)
            if not match or re.match(r"[A-Za-z]{2}[1-3]?(?:\s+|[,，|])", line):
                raise ValueError(f"第 {n} 行缺少明确题号，请填写 Q1: AA2")
            row = {"caseId": match[1], "codes": match[2].strip()}
        if current:
            yield current
        current = n, row
    if current:
        yield current


def _tabular(kind, text, fmt, source_type, batch_id, rule_version, preview):
    grouped, starts, metadata = {}, {}, {}
    question = kind == "questions"
    for n, row in _rows(kind, text, fmt):
        for key in ("batchId", "ruleVersion"):
            if key in row and metadata.setdefault(key, row[key]) != row[key]:
                raise ValueError(f"第 {n} 行的 {key} 与前面不一致，请分批导入")
        if question:
            case = _question(row, source_type)
        else:
            try:
                unit = _unit(row)
            except ValueError as exc:
                raise ValueError(f"第 {n} 行格式错误 · {exc}") from None
            case = {
                "caseId": row["caseId"],
                "expectedUnits": [unit],
                "reviewNote": "" if row.get("unitId") else row.get("reviewNote", ""),
            }
        key = case["caseId"]
        model = Question if question else Answer
        validated = _check(model, case, f"第 {n} 行").model_dump(exclude_none=True)
        marker = "segmentId" if question else "unitId"
        previous = grouped.get(key)
        if previous is None:
            grouped[key] = validated
            starts[key] = n, marker in row
            continue
        first_line, explicit = starts[key]
        if not explicit or marker not in row:
            if preview:
                # Preserve all rows so duplicate IDs can be edited before submission.
                grouped[key, n] = validated
                continue
            raise ValueError(
                f"第 {n} 行题号 {key} 与第 {first_line} 行重复。多行同题请提供不同 {marker}"
            )
        if question:
            if any(previous[k] != case[k] for k in ("station", "sourceType", "scenarioGroup")):
                raise ValueError(f"第 {n} 行题号 {key} 的来源、工站或场景与前面不一致")
            previous["segments"].extend(validated["segments"])
            previous["sourceText"] += "\n" + case["sourceText"]
        else:
            if case["reviewNote"] and previous["reviewNote"] not in (
                "",
                case["reviewNote"],
            ):
                raise ValueError(f"第 {n} 行题号 {key} 审核备注不一致")
            previous["reviewNote"] = case["reviewNote"] or previous["reviewNote"]
            previous["expectedUnits"].extend(validated["expectedUnits"])
    if not grouped:
        raise ValueError("未读到数据行")
    cases = list(grouped.values())
    batch = metadata.get("batchId") or batch_id or ("B" + _digest(cases) if question else "")
    if question:
        return {"schema": QUESTIONS, "batchId": batch, "cases": cases}
    return {
        "schema": ANSWERS,
        "batchId": batch,
        "cases": cases,
        "ruleVersion": metadata.get("ruleVersion") or rule_version,
        "reviewedByUser": False,
    }


def _format(text, fmt):
    text = text.lstrip()
    if fmt not in ("auto", "txt", "csv"):
        return fmt
    if text.startswith("{") or re.match(r'^\[\s*(?:\{|"|\])', text):
        return "json"
    header = text.split("\n", 1)[0].rstrip("\r")
    column = header.strip('" ')
    if _NAMES.get(column, column) in ("sourceText", "codes"):
        return "csv" if fmt == "csv" else "tsv"
    for sep, name in (("\t", "tsv"), (",", "csv")):
        if sep in header and any(
            col.strip('" ') in _NAMES or any(col.strip('" ') in cols for cols in _COLUMNS.values())
            for col in header.split(sep)
        ):
            return name
    return "csv" if fmt == "csv" else "txt"


def _read(kind, text, batch_id, rule_version, source_type, format, *, preview):
    if kind not in ("questions", "answers") or format not in (
        "auto",
        "txt",
        "json",
        "csv",
        "tsv",
        "xlsx",
    ):
        raise ValueError("不支持的导入类型")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("请粘贴内容或选择文件")
    if len(text) > 16_000_000:
        raise ValueError("文件过大，请分批导入")
    if "\x00" in text:
        raise ValueError("请另存为 UTF-8 文本或使用 XLSX 文件")
    # A TSV file can end in intentional empty columns. Never strip final tabs.
    text = text.lstrip("\ufeff").strip("\r\n")
    if text.lstrip().startswith("```"):
        fence = re.fullmatch(
            r"```(?:json|txt|csv|tsv)?\s*\n(.*)\n```",
            text.strip(),
            re.IGNORECASE | re.DOTALL,
        )
        if not fence:
            raise ValueError("请仅粘贴一个完整的数据块")
        text = fence[1].strip("\r\n")
    fmt = _format(text, format)
    data = (
        _json(text)
        if fmt == "json"
        else _tabular(kind, text, fmt, source_type, batch_id, rule_version, preview)
    )
    expected = QUESTIONS if kind == "questions" else ANSWERS
    if isinstance(data, dict) and data.get("schema") != expected:
        raise ValueError(f"本步只接收 {expected}，请核对 schema 和导入类型")
    model = _check(Questions if kind == "questions" else Answers, data)
    if not preview:
        if batch_id and model.batchId != batch_id:
            raise ValueError(f"文件批次 {model.batchId} 与当前批次 {batch_id} 不匹配")
        _distinct(model.cases, "caseId", "题号")
    if kind == "answers":
        model.reviewedByUser = not preview
        model.cases = [
            Answer(
                caseId=c.caseId,
                reviewNote=c.reviewNote,
                expectedUnits=[ExpectedUnit(unitId="U01", codes=c.codes)],
            )
            if isinstance(c, ShortAnswer)
            else c
            for c in model.cases
        ]
    return model.model_dump(by_alias=True, exclude_none=True)


def preview_import(
    kind,
    text,
    *,
    batch_id="",
    rule_version="",
    reviewed=False,
    source_type="synthetic",
    format="auto",
):
    """No admission. Retain mismatched or duplicate IDs for explicit editing."""
    return _read(kind, text, batch_id, rule_version, source_type, format, preview=True)


def parse_import(
    kind,
    text,
    *,
    batch_id="",
    rule_version="",
    reviewed=False,
    source_type="synthetic",
    format="auto",
):
    if kind == "answers" and reviewed is not True:
        raise ValueError("请先确认这些参考答案已经人工审核")
    return _read(kind, text, batch_id, rule_version, source_type, format, preview=False)


def template(kind, *, batch_id="", rule_version="", case_ids=(), format="json"):
    """Examples are synthetic. For an existing test, fill only its exact IDs."""
    if kind not in ("questions", "answers") or format not in (
        "json",
        "txt",
        "csv",
        "tsv",
    ):
        raise ValueError("不支持的模板格式")
    batch = batch_id or "B001"
    question = kind == "questions"
    if question:
        cases = [
            {
                "caseId": "Q1",
                "sourceType": "synthetic",
                "scenarioGroup": "inspection",
                "sourceText": "观察设备显示屏，确认检测结果为合格。",
                "station": "",
                "segments": [],
            },
            {
                "caseId": "Q2",
                "sourceType": "synthetic",
                "scenarioGroup": "movement",
                "sourceText": "返回装配工位。",
                "station": "",
                "segments": [],
            },
        ]
        data = {"schema": QUESTIONS, "batchId": batch, "cases": cases}
    else:
        if not rule_version:
            card = Path(__file__).resolve().parents[1] / "rules" / "mtm-uas.json"
            rule_version = json.loads(card.read_text("utf-8"))["版本"]
        examples = {} if case_ids else {"Q1": ["VA"], "Q2": ["KA"]}
        cases = [
            {
                "caseId": key,
                "expectedUnits": [
                    {
                        "unitId": "U01",
                        "codes": examples.get(key, []),
                        "acceptableAlternatives": [],
                    }
                ],
                "reviewNote": "",
            }
            for key in (case_ids or examples)
        ]
        data = {
            "schema": ANSWERS,
            "batchId": batch,
            "reviewedByUser": False,
            "ruleVersion": rule_version,
            "cases": cases,
        }
    _check(Questions if question else Answers, data)
    if format == "json":
        return json.dumps(data, ensure_ascii=False, indent=2)
    if format == "txt":
        return "\n".join(
            c["caseId"]
            + ": "
            + (c["sourceText"] if question else " ".join(c["expectedUnits"][0]["codes"]))
            for c in cases
        )
    from .export import cell

    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter="\t" if format == "tsv" else ",")
    fields = _COLUMNS[kind]
    writer.writerow(fields)
    for case in cases:
        row = {**case, "batchId": batch}
        if not question:
            unit = case["expectedUnits"][0]
            row.update(
                unitId=unit["unitId"],
                codes=" ".join(unit["codes"]),
                ruleVersion=rule_version,
            )
        writer.writerow([cell(row.get(k, "")) for k in fields])
    return output.getvalue()
