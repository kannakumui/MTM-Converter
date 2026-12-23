"""Offline SOS ingestion, shared by the Sites worker and local batch import.

No third-party parsers, automation or external XML/network resolution. A record
here is raw evidence only. It is never a professional example or coding rule.
"""

import hashlib
import io
import json
import posixpath
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath

MAX_FILE = 128 << 20
MAX_XML = 32 << 20
MAX_EXPANDED = 1024 << 20
MAX_ROWS = 20000
MAX_FILES = 10000
DOC_NOTE = "旧版 DOC 未解析。用 Word 另存为 DOCX，或在本机用 LibreOffice 批转后再导入。"
IMAGE_NOTE = "包含图片或嵌入对象。只提取可读文字，图片中的步骤未解析。"
ZH = re.compile(r"[\u3400-\u9fff]")
HEADER = re.compile(
    r"^(?:标准作业(?:步骤|指导书|组合表)|周期性工作|步骤|序号|备注|操作描述|步骤描述|操作内容|"
    r"工序名(?:称)?|操作名称|左手(?:动作)?|右手(?:动作)?|双手(?:动作)?|"
    r"工作频率|作业频率|工作要点|操作要点|work ?instruction|step|description|step ?no\.?|"
    r"operation(?: ?description)?|left ?hand|right ?hand|no\.?|图片|图示|安全提示|频次|周期|频率|"
    r"中文|英文|english|chinese)$",
    re.IGNORECASE,
)
META = re.compile(
    r"^(?:审批|审核[人栏]?|批准[人栏]?|签名|签字|编制[人]?|起草[人]?|复核[人]?|修订|"
    r"修改记录|修改履历|版本[号]?|更改记录|变更[记履]|更新记录|发布日期|生效日期|文件(?:名|编?号|代码)|"
    r"保存期限|保密等级|打印日期|页码|第\s*\d+\s*页|编号\s*[:：]|"
    r"approved\b|reviewed\b|revision\b|signed\b|prepared\b|signature\b|document (?:id|no|number)\b|"
    r"page\s+\d+|version\b|change history|modification record|issue date)",
    re.IGNORECASE,
)
REVISION = re.compile(
    r"(?:修订|变更|修改|更改)(?:历史|记录|履历|说明|内容)|revision history|change history",
    re.IGNORECASE,
)
SECTION = re.compile(
    r"^(?:标准)?(?:周期性工作|非周期性工作|作业步骤|操作步骤|操作描述|作业内容|标准操作|作业程序|操作程序|工作步骤|工序步骤|work steps|operation steps)\s*[:：]?$",
    re.IGNORECASE,
)
TITLE = re.compile(
    r"^(?:工站|工位|工序|生产线|产线|station|process|operation)(?:名称|编号|号|名)?\s*[:：]\s*(.{1,100})$",
    re.IGNORECASE,
)
STEP = re.compile(
    r"^\s*(?:步骤\s*|step\s*)?([0-9]+(?:[.．-][0-9]+)*|[一二三四五六七八九十]+)(?:\s*[.．、)）:：]\s*|\s+)(?=\S)",
    re.IGNORECASE,
)
CONTROL = re.compile(
    r"(?:如果|若|当|如遇|如有|若有|如(?=\S{1,15}则)|仅在|假如|否则|if\s|when\s)[^，,。;；]{0,60}|[^，,。;；]{1,30}(?:时|情况下)(?=，|,)",
    re.IGNORECASE,
)
REPEAT = re.compile(
    r"(?:重复|循环|按(?:照)?步骤|再做|repeat\s)[^，,。；;]{0,50}|[0-9一二三四五六七八九十两]+\s*(?:遍|次)",
    re.IGNORECASE,
)
FREQUENCY = re.compile(
    r"每[^，,。；;\s]{1,16}?(?:次|件|班|小时|分钟|秒|批次?|周期|循环|天|日|周)(?:\d+次)?|\d+\s*次[/／]\S+|every [\w ]{1,25}",
    re.IGNORECASE,
)
HAND = re.compile(r"双手|左右手|两手|左手|右手|both hands?|left hand|right hand", re.IGNORECASE)


def norm(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


def hand_name(text):
    hits = {m.lower() for m in HAND.findall(text)}
    if not hits:
        return ""
    if hits <= {"左手", "left hand"}:
        return "左手"
    if hits <= {"右手", "right hand"}:
        return "右手"
    return "双手"


def find(pattern, text):
    match = pattern.search(text)
    return match[0] if match else ""


def split_lang(source):
    """Keep parallel instructions together and keep untouched cell evidence."""
    parts = [p.strip() for p in source.splitlines() if p.strip()]
    if len(parts) == 1 and ZH.search(source):
        parts = re.split(r"(?<=[\u3400-\u9fff。；])\s*[/／|]\s*(?=[a-zA-Z]{2,}\s)", source)
    chinese = [p for p in parts if ZH.search(p)]
    english = [p for p in parts if not ZH.search(p) and re.search(r"[a-zA-Z]{2,}\s+[a-zA-Z]", p)]
    if chinese and english:
        return "\n".join(p for p in parts if p not in english), "\n".join(english)
    return source.strip(), ""


def meaningful(text):
    value = norm(text)
    return bool(
        value
        and not META.search(value)
        and not HEADER.fullmatch(value)
        and not SECTION.fullmatch(value)
        and not TITLE.match(value)
        and not re.fullmatch(r"[-A-Z0-9./_ ]+\d+[-A-Z0-9./_ ]*", value)
        and (ZH.search(value) or re.search(r"[A-Za-z]+\s+[A-Za-z]+", value))
    )


def role(label):
    s = re.sub(r"\s+", "", norm(label)).lower().strip(":。")
    if not s or len(s) > 75:
        return ""
    if re.fullmatch(r"(?:步骤|工步|工序|操作|作业)(?:编号|序号)", s):
        return "step"
    if re.search(
        r"签名|审批|审核|修订|修改|变更|文件|工时|作业时间|作业要点|要点|备注|版本|编号(?!步骤)|注意事项|签字|安全|质量|keypoint",
        s,
    ):
        return "ignore"
    if re.search(r"工作频率|频率|频次|次数|frequency|周期性工作|周期时间|周期频", s):
        return "frequency"
    if re.fullmatch(r"(?:执行)?条件|适用范围|condition", s):
        return "condition"
    if re.fullmatch(
        r"(?:步骤|工步|工序|操作|作业)?(?:序号|编号|号)|序|no\.?|序号no\.?|#|(?:step|pos|nr|number)\.?|步序|步骤(?:step)?|stepno\.?|步骤号stepno\.?",
        s,
    ):
        return "step"
    if s in (
        "station",
        "工位",
        "工站",
        "工序",
        "工序名称",
        "工位号",
        "工位名称",
        "生产工序",
    ):
        return "station"
    if re.search(r"英文|english|\(en\)", s) or s == "en":
        return "translation"
    if re.match(
        r"(?:操作者)?(?:左右手|双手|两手|左手|右手|left\s*hand|right\s*hand|bothhands?)",
        s,
    ):
        # Long text beginning with a hand name can be a real instruction.
        if re.search(
            r"^(?:操作者)?(?:左手|右手|双手|左右手|两手)(?!(?:动作|操作|工作|作业|说明|描述|内容|left|right|both|[(/]|$))",
            s,
        ):
            return ""
        return hand_name(label) or (
            "左手" if s.startswith("left") else "右手" if s.startswith("right") else "双手"
        )
    if re.search(
        r"^(?:workcontents?|workdescription|operationdescription|descriptionofoperation|workelements?|operationsteps?|processdescription|stepdescription|taskdescription)",
        s,
    ):
        return "action"
    if re.search(
        r"^(?:标准)?(?:作业|工作|工序|步骤|操作|动作|工步|工艺)(?:步骤|描述|内容|程序|方法|顺序|说明|动作|过程|要素)|^(?:工作|动作|描述|中文|工序作业|操作|text|description|chinese|action|operation|instruction|workelement|workstep|operationdescription|stepdescription|processdescription|taskdescription)$",
        s,
    ):
        return "action"
    return ""


ACTIONS = {"action", "左手", "右手", "双手"}


@dataclass
class Document:
    name: str
    digest: str
    station: str = ""
    periodic: bool = False
    skip: bool = False
    notes: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    chars: int = 0

    def warn(self, msg):
        if msg not in self.notes and len(self.notes) < 100:
            self.notes.append(msg)

    def emit(self, value, container, row, column=1, **fields):
        raw = value.strip()
        text, translation = split_lang(raw)
        step = STEP.match(text)
        if step:
            text = text[step.end() :]
        if (
            not meaningful(text)
            or re.search(
                r"(?:^|作用|作业|工作|操作|task|sequence)[ /]*(?:操作描述|操作步骤|周期性工作描述)[:：]?$",
                norm(text),
                re.IGNORECASE,
            )
            or re.search(
                r"(?:sequence|description)\s*/[^。！？]{0,30}(?:步骤|描述)[:：]?$",
                norm(text),
                re.IGNORECASE,
            )
        ):
            return
        self.chars += len(raw)
        if self.chars > 6 << 20 or len(self.rows) >= MAX_ROWS:
            raise ValueError("步骤过多，请按工序拆分后再导入")
        frequency = fields.get("frequency") or find(FREQUENCY, text)
        # A bilingual mismatch is an audit finding. Neither value is silently adopted.
        nums = [re.findall(r"\d+(?:[.]\d+)?", x) for x in frequency.splitlines() if x.strip()]
        conflict = len(nums) == 2 and all(nums) and nums[0] != nums[1]
        if conflict:
            self.warn(f"{container} 行{row}的频率数值不一致，待人工核对")
        where = f"{self.name} [ {self.digest[:12]} ] · {container} · 行{row}列{column}"
        self.rows.append(
            {
                "text": text,
                "raw": raw,
                "source": where,
                "document": self.name,
                "documentId": self.digest,
                "columnRole": fields.get("columnRole", ""),
                "workSource": PurePosixPath(self.name).stem,
                "table": container,
                "row": row,
                "column": column,
                "station": fields.get("station") or self.station,
                "step": fields.get("step") or (step[1] if step else ""),
                "hand": fields.get("hand") or hand_name(text),
                "frequency": frequency,
                "frequencyConflict": conflict,
                "periodic": bool(frequency or self.periodic or "周期性工作" in text),
                "condition": fields.get("condition") or find(CONTROL, text),
                "repetition": fields.get("repetition") or find(REPEAT, text),
                "parallelText": fields.get("translation") or translation,
                "kind": "原始 SOS",
                "reviewed": False,
            }
        )

    def heading(self, val):
        s = norm(val)
        if re.fullmatch(r"(?:OP|ST)\s*\d+\s*(?:操作|步骤|作业)?", s, re.IGNORECASE):
            self.station = s
            return True
        if TITLE.match(s):
            self.station = TITLE.match(s)[1]
            return True
        if REVISION.search(s):
            self.skip = True
            return True
        if SECTION.match(s):
            self.skip = False
            self.periodic = "周期性" in s and "非周期" not in s
            return True
        return False

    def lines(self, lines, name):
        for num, line in lines:
            if self.heading(line) or self.skip:
                continue
            self.emit(line, name, num)

    def table(self, rows, title):
        headers, anchors, skip = {}, {}, self.skip
        last_count = len(self.rows)
        seen = False
        for num, cells, ranges in rows:
            vals = {k: v.strip() for k, v in cells.items() if v.strip()}
            if not vals:
                continue
            first = next(iter(vals.values()))
            if (
                len(vals) == 1
                and not (role(first) in ACTIONS and len(cells) == 1)
                and self.heading(first)
            ):
                skip = self.skip
                continue
            if REVISION.search(first):
                skip = True
                continue
            labels = {k: role(v) for k, v in vals.items()}
            if (
                not (
                    headers and any(vals.get(k, "").isdigit() for k, h in headers.items() if h == "step")
                )
                and any(h in ACTIONS for h in labels.values())
                and all(not v or h or len(v) < 30 for h, v in zip(labels.values(), vals.values()))
            ):
                # Left/right subheadings can sit beneath a spanning description heading.
                if (
                    any(x in ("左手", "右手", "双手") for x in labels.values())
                    and "step" not in labels.values()
                ):
                    headers = {k: h for k, h in headers.items() if h not in ACTIONS}
                else:
                    headers = {}
                headers.update({k: v for k, v in labels.items() if v})
                for k, v in labels.items():
                    if v in ACTIONS:
                        a, b = ranges.get(k, (k, k + 1))
                        anchors[k] = (a + b) / 2
                skip, self.skip = False, False
                self.periodic = "frequency" in headers.values() or self.periodic
                continue
            if skip or META.match(first):
                continue
            if not headers:
                # No guessed actions from unlabelled template tables.
                if len(vals) == 2 and role(first) == "station":
                    self.station = list(vals.values())[-1]
                continue
            if first in ("周期性工作", "非周期性工作"):
                self.periodic = first == "周期性工作"
            fields = {h: vals[k] for k, h in headers.items() if k in vals and h not in ACTIONS}
            actions = []
            for k, txt in vals.items():
                a, b = ranges.get(k, (k, k + 1))
                covered = [v for col, v in headers.items() if v in ACTIONS and a <= anchors[col] < b]
                if not covered:
                    continue
                if "左手" in covered and "右手" in covered:
                    # A merged cell is evidence of a common description, not of two active hands.
                    actions.append((k, "左右合列", txt))
                else:
                    actions.append((k, covered[0], txt))
            # A second description column in English is a translation, not an extra action.
            if len(actions) == 2 and actions[0][1] == actions[1][1] == "action":
                cn = [a for a in actions if ZH.search(a[2])]
                en = [a for a in actions if not ZH.search(a[2])]
                if len(cn) == len(en) == 1:
                    fields["translation"] = en[0][2]
                    actions = cn
            for col, hand, text in actions:
                seen = True
                self.emit(
                    text,
                    title,
                    num,
                    col,
                    hand=hand if hand in ("左手", "右手", "双手") else "",
                    columnRole=hand,
                    **fields,
                )
        if len(self.rows) == last_count and not seen:
            self.warn(f"{title} 无可识别的操作列或步骤，已跳过")


def xml(archive, path, budget):
    info = archive.getinfo(path)
    budget[0] += info.file_size
    if info.file_size > MAX_XML or budget[0] > MAX_FILE:
        raise ValueError("Office XML 数据过大，请拆分文档")
    data = archive.read(info)
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)", data.replace(b"\x00", b""), re.IGNORECASE):
        raise ValueError("出于安全考虑，不接受带 DTD 的 Office 文档")
    root = ET.fromstring(data)
    for tag in root.iter():
        tag.tag = tag.tag.split("}")[-1]
        if tag.attrib:
            tag.attrib = {k.split("}")[-1]: v for k, v in tag.attrib.items()}
    return root


def word_table(table):
    grid = [0]
    for g in table.iterfind("tblGrid/gridCol"):
        grid.append(grid[-1] + max(1, int(g.get("w", "1"))))
    for rn, row in enumerate(table.findall("tr"), 1):
        vals = {}
        spans = {}
        col = 1
        for cell in row.findall("tc"):
            paragraphs = ["".join(t.text or "" for t in p.iter("t")) for p in cell.findall("p")]
            vals[col] = "\n".join(paragraphs)
            span = cell.find("tcPr/gridSpan")
            spans[col] = int(span.get("val", "1")) if span is not None else 1
            col += spans[col]
        ranges = (
            {k: (grid[k - 1], grid[k + w - 1]) for k, w in spans.items()}
            if len(grid) == col
            else {k: (k, k + w) for k, w in spans.items()}
        )
        yield rn, vals, ranges


def word(doc, archive, budget):
    tree = xml(archive, "word/document.xml", budget)
    if any(n.tag in {"pict", "drawing", "object", "txbxContent"} for n in tree.iter()):
        doc.warn(IMAGE_NOTE)
    body = tree.find("body")
    if body is None:
        raise ValueError("DOCX 缺少正文")
    para = table = 0
    has_tables = body.find("tbl") is not None
    in_steps = not has_tables
    for part in body:
        if part.tag == "p":
            if next(part.iter("txbxContent"), None) is not None:
                continue
            para += 1
            value = "".join(t.text or "" for t in part.iter("t"))
            if doc.heading(value):
                if SECTION.fullmatch(norm(value)):
                    in_steps = True
            elif re.search(
                r"(?:description|sequence)\s*/[^。！？]{0,30}(?:步骤|描述)[:：]?$",
                norm(value),
                re.IGNORECASE,
            ):
                doc.periodic = "周期性" in value
            elif not doc.skip and (
                in_steps
                or (
                    STEP.match(value)
                    and not re.search(
                        r"(?:type|description|sequence)(?:_|\b|[\u3400-\u9fff])",
                        value,
                        re.IGNORECASE,
                    )
                )
            ):
                doc.emit(value, "段落", para)
        elif part.tag == "tbl":
            old = doc.station
            for nested in part.iter("tbl"):
                table += 1
                doc.table(word_table(nested), f"表{table}")
            doc.periodic = False
            if re.fullmatch(r"(?:OP|ST)\s*\d+\s*(?:操作|步骤|作业)?", doc.station, re.IGNORECASE):
                doc.station = old
            in_steps = False


def letters(cell):
    num = 0
    for l in cell:
        if not "A" <= l <= "Z":
            break
        num = num * 26 + ord(l) - 64
    return num


def excel_rows(sheet, strings):
    spans = {}
    for merged in sheet.iterfind("mergeCells/mergeCell"):
        start, _, end = merged.get("ref", "").partition(":")
        if end:
            spans[start] = letters(end) - letters(start) + 1
    for i, row in enumerate(sheet.iterfind("sheetData/row"), 1):
        vals, widths = {}, {}
        for j, c in enumerate(row.findall("c"), 1):
            if c.find("f") is not None:
                continue
            t = c.get("t", "n")
            value = c.findtext("v", "")
            if t == "s" and value:
                value = strings[int(value)]
            elif t == "inlineStr":
                value = "".join(x.text or "" for x in c.iter("t"))
            col = letters(c.get("r", "")) or j
            vals[col] = value
            widths[col] = spans.get(c.get("r", ""), 1)
        yield int(row.get("r", i)), vals, {k: (k, k + w) for k, w in widths.items()}


def excel(doc, archive, budget):
    book = xml(archive, "xl/workbook.xml", budget)
    rels = xml(archive, "xl/_rels/workbook.xml.rels", budget)
    paths = {
        r.get("Id"): posixpath.normpath(posixpath.join("/xl", r.get("Target", ""))).lstrip("/")
        for r in rels
        if r.get("TargetMode") != "External"
    }
    strings = []
    if "xl/sharedStrings.xml" in archive.namelist():
        shared = xml(archive, "xl/sharedStrings.xml", budget)
        strings = ["".join(t.text or "" for t in n.iter("t")) for n in shared.findall("si")]
    for s in book.iterfind("sheets/sheet"):
        name = s.get("name", "工作表")
        if s.get("state", "visible") != "visible" or REVISION.search(name):
            doc.warn(f"{name} 为隐藏表或修改记录，已跳过")
            continue
        doc.skip = doc.periodic = False
        sheet = xml(archive, paths[s.get("id")], budget)
        if sheet.find("drawing") is not None:
            doc.warn(IMAGE_NOTE)
        if next(sheet.iter("f"), None) is not None:
            doc.warn("表中公式不执行，公式单元格未解析")
        doc.table(excel_rows(sheet, strings), name)


def decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeError:
        return data.decode("gb18030")


def structured(doc, content):
    items = json.loads(content)
    if isinstance(items, dict):
        items = next(
            (
                items[k]
                for k in ("steps", "segments", "rows", "actions", "步骤")
                if isinstance(items.get(k), list)
            ),
            [items],
        )
    if not isinstance(items, list):
        raise TypeError("JSON 应包含步骤数组或 steps、rows、segments")
    for n, item in enumerate(items, 1):
        if isinstance(item, str):
            doc.lines([(n, item)], "JSON")
        elif isinstance(item, dict):

            def pick(*names, item=item):
                return next(
                    (
                        str(item[k])
                        for k in names
                        if isinstance(item.get(k), (str, int, float)) and str(item[k]).strip()
                    ),
                    "",
                )

            attrs = {
                "step": pick("step", "stepId", "步骤", "序号"),
                "station": pick("station", "工站", "工序"),
                "frequency": pick("frequency", "工作频率", "频率"),
                "translation": pick("parallelText", "英文"),
                "repetition": pick("repetition", "重复"),
                "condition": pick("condition", "条件"),
            }
            left = pick("left", "leftHand", "左手", "左手动作")
            right = pick("right", "rightHand", "右手", "右手动作")
            if left or right:
                for hand, val in (("左手", left), ("右手", right)):
                    if val:
                        doc.emit(
                            val,
                            "JSON",
                            n,
                            1 if hand == "左手" else 2,
                            hand=hand,
                            **attrs,
                        )
            else:
                val = pick(
                    "text",
                    "sourceText",
                    "description",
                    "action",
                    "operation",
                    "操作描述",
                    "动作",
                    "双手动作",
                )
                if val:
                    doc.emit(
                        val,
                        "JSON",
                        n,
                        hand=hand_name(pick("hand", "手别")) or ("双手" if "双手动作" in item else ""),
                        **attrs,
                    )
                else:
                    doc.warn(f"JSON 行 {n} 无操作描述")
        else:
            doc.warn(f"JSON 行 {n} 格式无法识别")


def report(name, reason):
    return {"name": name, "rows": [], "status": "未解析", "notes": [reason]}


def parse(name, data, known):
    ext = PurePosixPath(name).suffix.lower()
    if ext == ".doc" and data[:2] != b"PK":
        return report(name, DOC_NOTE)
    if ext == ".doc":
        ext = ".docx"
    if ext not in (".docx", ".xlsx", ".txt", ".json"):
        return report(name, "格式不支持，未进行 OCR 或执行宏")
    if len(data) > MAX_FILE:
        return report(name, "单份文档超过 128 MiB，请先拆分")
    digest = hashlib.sha256(data).hexdigest()
    if digest in known:
        return {
            "name": name,
            "rows": [],
            "status": "重复",
            "notes": ["内容 SHA-256 相同，未重复导入"],
            "id": digest,
        }
    if ext == ".docx" and data.startswith(b"\xd0\xcf\x11\xe0"):
        return report(name, "此文件实际是旧版 DOC 或加密文档。" + DOC_NOTE)
    doc = Document(name, digest)
    if ext in (".docx", ".xlsx"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            (word if ext == ".docx" else excel)(doc, archive, [0])
    elif ext == ".txt":
        raw = decode(data)
        if "\x00" in raw:
            raise ValueError("不是可读的 TXT 文本")
        doc.lines(enumerate(raw.splitlines(), 1), "文本")
    elif ext == ".json":
        structured(doc, decode(data))
    if not doc.rows:
        return report(name, "；".join(doc.notes) or "未提取到操作文字，请核对模板、步骤列或图片")
    known.add(digest)
    return {
        "name": name,
        "id": digest,
        "rows": doc.rows,
        "notes": doc.notes,
        "status": "部分提取" if doc.notes else "已提取",
    }


def problem(name, exc):
    message = (
        "压缩包或文档损坏、加密或格式不匹配"
        if isinstance(exc, zipfile.BadZipFile)
        else str(exc)[:220] or type(exc).__name__
    )
    return report(name, message)


def entries(stream, name, known):
    """One result per member. Continue on damaged members and reject nested archives."""
    if not name.lower().endswith(".zip"):
        try:
            yield parse(name, stream.read(MAX_FILE + 1), known)
        except Exception as exc:  # noqa: BLE001 - isolate one malformed document
            yield problem(name, exc)
        return
    with zipfile.ZipFile(stream) as archive:
        members = archive.infolist()
        if not members or len(members) > MAX_FILES:
            raise ValueError("空 ZIP 或超过 10,000 个成员，请分批处理")
        total, count = 0, 0
        for position, info in enumerate(members, 1):
            if info.is_dir():
                continue
            path = info.filename.replace("\\", "/")
            if not info.flag_bits & 0x800:
                try:
                    path = path.encode("cp437").decode("gb18030")
                except UnicodeError:
                    pass
            p = PurePosixPath(path)
            if p.name.startswith(("~$", "._", ".DS_Store")) or "__MACOSX" in p.parts:
                continue
            count += 1
            label = name + "/" + path
            try:
                if p.is_absolute() or ".." in p.parts or "\x00" in path:
                    raise ValueError("ZIP 路径不安全")
                if info.flag_bits & 1:
                    raise ValueError("ZIP 成员已加密")
                if p.suffix.lower() == ".zip":
                    raise ValueError("不处理嵌套 ZIP，请分别导入")
                if info.file_size > MAX_FILE:
                    raise ValueError("单份文档超过 128 MiB")
                if p.suffix.lower() not in (".doc", ".docx", ".xlsx", ".txt", ".json"):
                    yield parse(label, b"", known)
                    continue
                total += info.file_size
                if total > MAX_EXPANDED:
                    raise ValueError("ZIP 解压后文档总量超过 1 GiB，请分批导入")
                record = parse(label, archive.read(info), known)
                record["progressFraction"] = position / len(members)
                yield record
            except Exception as exc:  # noqa: BLE001 - isolate one malformed document
                yield problem(label, exc)
        if not count:
            yield report(name, "压缩包中没有可导入的文档")


def read_file(path, name, known):
    try:
        with open(path, "rb") as stream:
            for record in entries(stream, name, known):
                yield json.dumps(record, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001 - isolate one malformed document
        yield json.dumps(problem(name, exc), ensure_ascii=False)
