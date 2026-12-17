"""Local explicit measurements and quantities. The encoder alone supplies defaults."""

from __future__ import annotations

import re

NUM = r"(?:[+-]?(?:\d+(?:\.\d+)?|\.\d+)|[零一二两三四五六七八九十]+)"
COUNT = rf"({NUM})\s*(?:次|遍|处|圈)"
_CJK = dict(zip("零一二三四五六七八九两", range(11)))
_CJK["两"] = 2


def number(token: str) -> float:
    try:
        return float(token)
    except ValueError:
        if token.count("十") == 1:
            tens, ones = token.split("十")
            return _CJK.get(tens, 1) * 10 + _CJK.get(ones, 0)
        return float("".join(str(_CJK[ch]) for ch in token if ch in _CJK) or 0)


def review(action: dict, message: str) -> None:
    if message not in action["issue"]:
        action["issue"] = "；".join(filter(None, [action["issue"], message]))


def put(action: dict, key: str, value) -> None:
    area = action if key in ("quantity", "frequency") else action["parameters"]
    if area.get(key) is not None and area[key] != value:
        if key == "距离cm" and min(area[key], value) >= 0:
            area[key] = max(area[key], value)
        else:
            label = {"quantity": "数量", "frequency": "频率"}.get(key, key)
            review(action, f"{label}存在冲突")
    else:
        area[key] = value


def _quantity(action: dict, text: str) -> None:
    batch = re.search(
        rf"每\s*({NUM})\s*(?:件|个|片|台|只|颗|套|次|箱|层|批)(?:发生|操作|执行)?(?:一|1)?次?", text
    )
    if batch:
        n = number(batch[1])
        if n <= 0:
            review(action, "分摊基数必须为正数")
        else:
            put(action, "frequency", 1 / n)
        text = text[: batch.start()] + text[batch.end() :]
        action["ruleHints"].append("L04")
    elif re.search(r"每(?:箱|层|批|盘)|按(?:箱|层|批|盘)", text):
        review(action, "核对每批件数及分摊频率")
    freq = re.search(rf"频率\s*[:：=]?\s*({NUM})(?:\s*/\s*({NUM}))?", text)
    if freq:
        denominator = number(freq[2]) if freq[2] else 1
        if denominator > 0:
            put(action, "frequency", number(freq[1]) / denominator)
        else:
            review(action, "频率分母必须为正数")
    match = re.search(rf"数量\s*[:：=]?\s*({NUM})", text)
    if match:
        put(action, "quantity", number(match[1]))
    for count in re.finditer(COUNT, text):
        if not text[: count.start()].endswith(("第", "每", "上")):
            put(action, "quantity", number(count[1]))


def _precision(action: dict, text: str) -> None:
    for value, pattern in [
        ("紧密", "紧密|紧配|精确对位|精密配合"),
        ("松弛", "松弛|松配|宽松配合"),
        ("大约", "粗略|大致放|大约放|推至挡板|推到挡板"),
    ]:
        if re.search(pattern, text):
            put(action, "放置", value)
    match = re.search(rf"(公差|误差|间隙)\s*[为约:：=± ]*({NUM})\s*(?:毫米|mm)", text, re.IGNORECASE)
    if not match:
        return
    value = number(match[2])
    if match[1] != "间隙":
        put(action, "放置", "紧密" if abs(value) <= 1.5 else "松弛" if abs(value) <= 6 else "大约")
        return
    free = re.search("无需压力|无压力|不需(?:要)?施?压|无明显减速", text)
    pressure = re.search("(?<!无)(?<!不)需要?施?压|(?<!无)明显减速", text)
    if value > 12 and not pressure:
        put(action, "放置", "大约")
    elif 3 <= value <= 12 and free and not pressure:
        put(action, "放置", "松弛")
    elif 0 <= value <= 3 and pressure and not free:
        put(action, "放置", "紧密")
    else:
        review(action, "请核实插入间隙、压力及减速情况")


def apply_facts(action: dict, text: str) -> None:
    family = action["actionFamily"]
    _quantity(action, text)
    if family in ("K", "VA", "PROC", ""):
        return
    for level in re.findall(
        r"(?:DC\s*|距离(?:范围|等级|档位|档)?[为:：= ]*)(\d+)(?![\d.厘米毫]|\s*(?:cm|m))",
        text,
        re.IGNORECASE,
    ):
        if int(level) in (1, 2, 3):
            put(action, "距离档", int(level))
        else:
            review(action, "距离档或单位需核实")
    for measure in re.finditer(rf"({NUM})\s*(厘米|cm|毫米|mm|米|m(?![a-z]))", text, re.IGNORECASE):
        if re.search(
            r"公差|间隙|精度|误差|尺寸|直径|规格|宽度|高度|[×*±]",
            text[max(0, measure.start() - 9) : measure.start()],
        ):
            continue
        unit = measure[2].lower()
        multiplier = 100 if unit in ("米", "m") else 0.1 if unit in ("毫米", "mm") else 1
        put(action, "距离cm", number(measure[1]) * multiplier)
    if family in ("A", "P", "H"):
        _precision(action, text)
    if family != "A":
        return
    for match in re.finditer(rf"({NUM})\s*(公斤|千克|kg|克|g)(?![a-z])", text, re.IGNORECASE):
        prefix = text[max(0, match.start() - 8) : match.start()]
        val = number(match[1]) / (1000 if match[2].lower() in ("克", "g") else 1)
        if re.search(r"(?:≤|不超过|小于等于)\s*$", prefix) and 0 <= val <= 1:
            put(action, "重量档", "轻")
        elif re.search(r"(?:[<>≤≥~至～]|大于|小于|超过|以上)\s*$", prefix) or (
            match[1].startswith("-") and prefix[-1:].isdigit()
        ):
            review(action, "重量区间需要明确档位")
        else:
            put(action, "重量kg", val)
    if re.search(
        r"(?:重量|单重|重)\s*[:：=为]?\s*\d+(?:\.\d+)?(?![.\d]|\s*(?:kg|g|克|千克|公斤))",
        text,
        re.IGNORECASE,
    ):
        review(action, "缺少有效重量单位")
    if re.search("难以搬运|难搬|难以搬动", text):
        put(action, "难搬", True)
    for value, pattern in [
        ("困难", "混放|混合放置|抓取困难|难以抓取|需选取"),
        ("容易", "单独放置|单独摆放|容易抓取|抓取容易|容易够取|易抓取|可直接取"),
        ("满手", "一把抓|满手|一把拿取"),
    ]:
        if re.search(pattern, text):
            put(action, "抓取", value)
