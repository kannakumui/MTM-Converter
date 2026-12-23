"""Retain input identity and order. A source segment is not an action boundary."""

import json
import re

from .models import Segment, Worksheet

STATION = re.compile(
    # Treat an unnumbered Chinese name as a station header only when the
    # author marked it as one. Bare prose starting with 工位 also occurs.
    r"^\s*(?:[【\[]\s*)?(?:(?:工站|工位)\s*[:：]?\s*((?:ST[-_ ]?)?\d+[A-Za-z]?|"
    r"[A-Za-z][A-Za-z\d_-]*(?=[】\]\s，,、:：]|$)|"
    r"[^】\]\s，,、:：]+(?=[】\]:：])|(?<=[:：])\s*[^】\]\s，,、:：]+(?=[】\]\s，,、:：]|$))"
    r"|(ST[-_ ]?\d+[A-Za-z]?)(?![a-z0-9]))\s*[】\]]?\s*[:：,，-]?\s*",
    re.I,
)
NUMBER = re.compile(
    r"^\s*(?:第?步骤\s*)?[（(]?(\d+(?:\.\d+)*)(?:\.(?!\d)\s*|[、）):：]\s*|\s+)"
    r"(?!\s*(?:[cmk]?m|kg|g|N|Hz|V|MPa|mm²|毫米|厘米|千克|公斤|秒|米|克|度|件|个|颗|次)(?![a-z]))", re.I
)
CLOCK = re.compile(
    r"^\s*[【\[(]?\s*((?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d+)?(?:\s*(?:-->|[-~至–—])\s*(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d+)?)?|\d+(?:\.\d+)?\s*(?:-\s*\d+(?:\.\d+)?)?\s*(?:秒|s))\s*[】\])]?\s*",
    re.I,
)
HAND = re.compile(r"^(?:操作工|工人|操作员)?(?:使用|用)?(左手|右手|双手|两手)")
FIELDS = (
    "segments",
    "actions",
    "steps",
    "groups",
    "items",
    "results",
    "data",
    "动作",
    "动作列表",
    "片段",
    "步骤",
    "rows",
    "children",
)


def first(data, *names, default=""):
    for key in names:
        if key in data and data[key] is not None and data[key] != "":
            return data[key]
    return default


def string(value):
    if isinstance(value, (dict, list, bool)):
        raise ValueError("工站、时间戳、编号和描述应为文本或数字")
    return str(value).strip()


def read_segments(text, station, fmt, *, locations=None):
    if fmt != "json" and len(text) > 200000:
        raise ValueError("原始动作超过 20 万字符，请按工站分组导入")
    cursor = len(text) - len(text.lstrip("\ufeff"))
    text = text.lstrip("\ufeff")
    station = station.strip()
    segments = []

    def add(raw, sta, group="", step="", stamp="", hand="", id_="", material="", equipment=""):
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("每个输入片段都需要有效动作描述")
        match = HAND.match(raw.strip())
        segments.append(
            Segment(
                id=id_ or f"s{len(segments) + 1}",
                station=sta,
                material=material,
                equipment=equipment,
                groupId=group or (step.split(".")[0] if "." in step else "1"),
                stepId=step,
                timestamp=stamp,
                text=raw.strip(),
                hand=hand or (match[1] if match else ""),
            ).model_dump()
        )

    def walk(data, sta, group="", inherited_time="", inherited_hand="", material="", equipment=""):
        if isinstance(data, list):
            for item in data:
                walk(item, sta, group, inherited_time, inherited_hand, material, equipment)
            return
        if isinstance(data, str):
            add(
                data,
                sta,
                group,
                stamp=inherited_time,
                hand=inherited_hand,
                material=material,
                equipment=equipment,
            )
            return
        if not isinstance(data, dict):
            raise ValueError("JSON 需要动作数组，或含 actions、segments、steps 等字段的对象")
        sta = string(first(data, "station", "stationName", "工站", "ST工站", default=sta))
        group = string(first(data, "groupId", "group", "大步骤编号", "组号", default=group))
        step = string(first(data, "stepId", "step", "index", "sequence", "序号", "id"))
        stamp = first(data, "timestamp", "time", "时间戳", "时间")
        if stamp == "":
            times = [
                first(data, "start", "startTime", "start_time", "开始时间"),
                first(data, "end", "endTime", "end_time", "结束时间"),
            ]
            stamp = "–".join(string(t) for t in times if t != "") or inherited_time
        hand = string(first(data, "hand", "手别", default=inherited_hand))
        material = string(first(data, "material", "物料", "物料名称", default=material))
        equipment = string(first(data, "equipment", "设备", "设备名称", default=equipment))
        for key in FIELDS:
            if isinstance(data.get(key), (list, dict)):
                walk(data[key], sta, group or step, string(stamp), hand, material, equipment)
                return
        raw = first(
            data,
            "sourceText",
            "text",
            "description",
            "action",
            "actionText",
            "content",
            "原始动作描述",
            "动作描述",
            "步骤描述",
            "动作",
            "描述",
            "原文",
        )
        add(
            raw,
            sta,
            group,
            step,
            string(stamp),
            hand,
            string(first(data, "segmentId", "片段号", "id")),
            material,
            equipment,
        )

    if fmt == "json":
        try:
            data = json.loads(text)
        except (ValueError, RecursionError) as exc:
            raise ValueError("JSON 解析失败，请检查格式和嵌套层级") from exc
        if isinstance(data, dict) and data.get("schema") == "mtm-converter/1":
            rows = data.get("rows", [])
            if not isinstance(rows, list) or not all(
                isinstance(r, dict) and isinstance(r.get("input"), dict) for r in rows
            ):
                raise ValueError("导出文件缺少原始动作输入")
            worksheet = Worksheet.model_validate(
                {"segments": data.get("segments", []), "inputs": [r["input"] for r in rows]}
            )
            if isinstance(data.get("sourceMap"), dict):
                worksheet._source_map = data["sourceMap"]
            if data.get("analysisIncomplete") is True:
                ids = {v for key in ("failedIds", "pendingIds") if isinstance(data.get(key), list)
                       for v in data[key] if isinstance(v, str)}
                worksheet._unresolved_ids = tuple(
                    s.id for s in worksheet.segments if s.id in ids
                ) or tuple(s.id for s in worksheet.segments)
            return [], worksheet
        if len(text) > 200000:
            raise ValueError("原始动作超过 20 万字符，请按工站分组导入")
        try:
            walk(data, station)
        except RecursionError as exc:
            raise ValueError("JSON 嵌套过深，请按工站分组输入") from exc
    else:
        pending_stamp = ""
        for line_number, source in enumerate(text.splitlines(keepends=True), 1):
            cursor += len(source)
            line = source.strip()
            if not line:
                continue
            step = ""
            stamp = pending_stamp
            pending_stamp = ""
            for _ in range(4):
                if m := CLOCK.match(line):
                    stamp = m[1]
                elif m := STATION.match(line):
                    station = (m[1] or m[2]).strip()
                elif m := NUMBER.match(line):
                    step = m[1]
                else:
                    break
                line = line[m.end() :].strip()
            if line:
                add(line, station, step=step, stamp=stamp)
                if locations is not None:
                    end = cursor - len(source) + len(source.rstrip())
                    locations.append(dict(line=line_number, start=end-len(line), end=end))
            else:
                pending_stamp = stamp
    if not segments:
        raise ValueError("没有读取到动作，请输入描述或导入含动作的文件")
    if len({s["id"] for s in segments}) != len(segments):
        raise ValueError("片段号重复，请检查 segmentId")
    return segments, None
