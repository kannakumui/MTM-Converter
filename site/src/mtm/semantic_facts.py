"""Local explicit measurements and quantities. The encoder alone supplies defaults."""

from __future__ import annotations

from . import patterns as re

NUM = r"(?:[+-]?(?:\d+(?:\.\d+)?|\.\d+)|[零一二两三四五六七八九十](?:[零一二两三四五六七八九十百]|千(?!克))*)"
JOINT_MASS = re.compile(
    rf"(?:同时|一并|一同|一起|整批|一次(?:性)?)[^，。；]{{0,8}}?(?:取|拿|提|抱|端|捧|拎|搬|拾|抓|夹|举|抬)(?:起|出|走|下|来|取)?(?:了)?({NUM})(?:件|个|只|台|盒|包|箱|块|片|支|瓶|卷|捆|套|根|张|本|盘)(?:各|每件|每个|每只)(?:净)?重(?:量)?(?:为|是|约|[:：=])?"
)
COUNT = rf"({NUM})\s*(?:次|遍|处|圈)"
_CJK = dict(zip("零一二三四五六七八九两", range(11)))
_CJK["两"] = 2


def number(token: str) -> float:
    try:
        return float(token)
    except ValueError:
        if "百" in token or "千" in token:
            total, digit = 0, None
            for c in token:
                if c in "十百千":
                    total += (digit if digit is not None else 1) * {
                        "十": 10,
                        "百": 100,
                        "千": 1000,
                    }[c]
                    digit = None
                else:
                    digit = _CJK.get(c)
            return float(total + (digit or 0))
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


# A completed batch is the denominator of the following action. Keep
# the patient's count and the number of independent strokes separate.
_BATCH_TRIGGER = re.compile(
    rf"^每(?:装|放|取|做|加工|处理|生产|完成|检验|检查|检测|清点|查|看)(?:完|满|好|过|入|了)?"
    rf"({NUM})(?:件|个|片|台|只|颗|套|张|块|副|盒|瓶|批|箱)"
    r"(?:[一-龥A-Za-z0-9]{0,10}?(?:就|便|后|，|,)|(?=[从由按读取拿贴将把]|$))"
    r"(?=从|由|按|读|拿|取|贴|将|把|用|写|记|打|检|\s*$)"
)


def batch_offset(text):
    """Keep a leading batch condition with its consequent, never across a sentence."""
    m = _BATCH_TRIGGER.match(text)
    return m.end() if m else 0


def _quantity(action: dict, text: str) -> None:
    trigger = _BATCH_TRIGGER.match(text)
    batch = (
        trigger
        if trigger and trigger.end() < len(text)
        else re.search(
            rf"每\s*({NUM})\s*(?:件|个|片|台|只|颗|套|次|箱|层|批)(?:发生|操作|执行)?(?:一|1)?次?",
            text,
        )
    )
    if batch:
        n = number(batch[1])
        if n <= 0 or (trigger and not float(n).is_integer()):
            review(action, "分摊基数必须为正数，按件计数时须为整数")
        else:
            put(action, "frequency", 1 / n)
            if trigger:
                action["assumptions"].append("按批次触发条件折算每件频率，核实分摊范围")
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
    if any(
        sep in text
        for sep in ("算", "为一", "计作", "记为", "是一次", "是1次", "是一遍", "为1")
    ):
        # An explicit cycle definition is not another total. Filter only
        # separated definitions, leaving contradictory totals for review.
        from .cycle_note import condition

        text = "，".join(
            q for q in re.split(r"[，,。；;\n]", text) if condition(q) != "unit"
        )
    for count in re.finditer(COUNT, text):
        if not text[: count.start()].endswith(("第", "每", "上")):
            put(action, "quantity", number(count[1]))


def _precision(action: dict, text: str) -> None:
    for value, pattern in [
        (
            "紧密",
            "紧密|紧配|精确对(?:位|齐|正|准)|精确定位|精密配合|精确(?:卡|嵌|插|套)(?:入|到|在|上|进)",
        ),
        ("松弛", "松弛|松配|松挂|宽松(?:配合|限位|的?挡)"),
        (
            "大约",
            "放置精度[为:：= ]*大约|粗略|大致放|随手放|随意放|大约放|推至挡板|推到挡板",
        ),
    ]:
        if re.search(pattern, text):
            put(action, "放置", value)
    match = re.search(
        rf"(公差|误差|间隙)\s*[为约:：=± ]*({NUM})\s*(?:毫米|mm)", text, re.IGNORECASE
    )
    if not match:
        return
    value = number(match[2])
    if match[1] != "间隙":
        put(
            action,
            "放置",
            "紧密" if abs(value) <= 1.5 else "松弛" if abs(value) <= 6 else "大约",
        )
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
    for measure in re.finditer(
        rf"({NUM})\s*(厘米|cm|毫米|mm|米|m(?![a-z]))", text, re.IGNORECASE
    ):
        if re.search(
            r"公差|间隙|精度|误差|尺寸|直径|规格|主尺寸|[长宽高]度?\s*(?:为|约|[:：=])?\s*$|[×*±]|(?<=\d)x$",
            text[max(0, measure.start() - 9) : measure.start()],
        ):
            continue
        unit = measure[2].lower()
        multiplier = (
            100 if unit in ("米", "m") else 0.1 if unit in ("毫米", "mm") else 1
        )
        put(action, "距离cm", number(measure[1]) * multiplier)
    if family in ("A", "P", "H"):
        _precision(action, text)
    if family != "A":
        return
    if re.search(r"(?<![一两二三四五六七八九十0-9])半(?:公斤|千克|kg)", text, re.I):
        if re.search("不到半|低于半|不满半|不足半|不超过半|小于半|少于半|≤半", text):
            put(action, "重量档", "轻")
        else:
            put(action, "重量kg", 0.5)
    for band in re.findall(r"重量档(?:位)?[为:：= ]*([轻中重])", text):
        put(action, "重量档", band)
    for match in re.finditer(
        rf"({NUM})\s*(公斤|千克|kg|克|g)(?![a-z])(半)?", text, re.IGNORECASE
    ):
        prefix = text[max(0, match.start() - 8) : match.start()]
        val = (number(match[1]) + (0.5 if match[3] else 0)) / (
            1000 if match[2].lower() in ("克", "g") else 1
        )
        if (
            re.search(r"(?:≤|不超过|小于等于|不到|不足|少于)\s*$", prefix)
            and 0 <= val <= 1
        ):
            put(action, "重量档", "轻")
        elif re.search(
            r"(?:[<>≤≥~至～]|大于|小于|超过|以上|不到|不足|少于)\s*$", prefix
        ) or (match[1].startswith("-") and prefix[-1:].isdigit()):
            review(action, "重量区间需要明确档位")
        else:
            # Combine per-piece mass only for an explicitly joint lift.
            # Two hands working in parallel, separate cycles, or an already
            # stated gross weight are not evidence for multiplication.
            batch = JOINT_MASS.search(text[: match.start()].rstrip())
            if (
                batch
                and batch.end() == len(text[: match.start()].rstrip())
                and not re.search(
                    r"分别|逐|依次|先后|轮流|左右手|各手|各自|总重|合重|共重|分开|每次|各取|各拿",
                    text,
                )
                and (pieces := number(batch[1])) >= 2
                and float(pieces).is_integer()
            ):
                val = round(val * pieces, 9)
                basis = f"同批一次搬运{pieces:g}件，按合重{val:g}公斤判断，核实是否分手或分次"
                if basis not in action.get("assumptions", ()):
                    action.setdefault("assumptions", []).append(basis)
            put(action, "重量kg", val)
    if re.search(
        r"(?:重量|单重|重)\s*[:：=为]?\s*\d+(?:\.\d+)?(?![.\d]|\s*(?:kg|g|克|千克|公斤))",
        text,
        re.IGNORECASE,
    ):
        review(action, "缺少有效重量单位")
    # A02 principal dimensions are not a measurement of the hand path.
    dimensions = []
    for m in re.finditer(
        rf"(?:主要尺寸|主尺寸|尺寸|长度?|宽度?|高度?)\s*(?:约|为|[:：=])?\s*((?:{NUM}\s*[×x*]\s*){{0,2}}{NUM})\s*(厘米|cm|毫米|mm|米|m(?![a-z]))",
        text,
        re.I,
    ):
        unit = m[2].lower()
        dimensions.extend(
            number(x.strip())
            * (100 if unit in ("米", "m") else 0.1 if unit in ("mm", "毫米") else 1)
            for x in re.split("[×x*]", m[1])
        )
    if dimensions and (max(dimensions) > 80 or sum(x > 30 for x in dimensions) >= 2):
        if re.search("自由搬(?:动|运|到|至)|自由移动", text) and not re.search(
            "不能|无法|不可|铰接|铰链|受限", text
        ):
            put(action, "难搬", True)
            action["ruleHints"].append("A02")
        elif not re.search("铰接|铰链|受限", text):
            action.setdefault("assumptions", []).append(
                "尺寸达到 A02 条件，请核实是否自由搬动及难搬上调"
            )
    if re.search("难以搬运|难搬|难以搬动", text) and not re.search(
        "不难搬|非难搬", text
    ):
        put(action, "难搬", True)
    for value, pattern in [
        (
            "困难",
            "抓取难度[为:：= ]*困难|混放|混合放置|抓取困难|难以抓取|需选取|(?:不好|难|不易)(?:抓|拿|捏)|散乱堆叠|不便捏取|难以捏|(?:艰难|困难|费劲|吃力|费力|费事|很难|难以)(?:地|才)?(?:捏|取|拿|抓|挑|拣|夹|抽|抠|选|分离)|(?:相互|互相|彼此)(?:纠缠|缠绕|缠住|勾连|钩连|钩在一起)|粘在一起的",
        ),
        (
            "容易",
            "抓取难度[为:：= ]*容易|单独放置|单独摆放|容易抓取|抓取容易|容易够取|(?<!不)(?:易于|便于)(?:取出|拿取|抓取|夹取|拣取|提起|抓起)|易抓取|(?<!不)易抓(?=的)|可直接取|(?:轻松|轻易|毫不费力)(?:地)?(?:捏|抓|拿|取|拾|捡|提|夹)|(?:容易|(?<!不)好)(?:抓|拿|捏)(?:取|的|[)）]|$)",
        ),
        (
            "满手",
            "一把抓|满手|(?:抓|捞|舀|捧|攥)满(?:了)?一把|满把(?=抓|捏|捞|拿|舀|取|捧)|一把拿取|一把捞|[捞抓舀]了?一[大整满]?把|[捞抓舀]出一[大整]把|[捞抓舀]出一把(?=[^，。；]{0,8}(?:颗|粒|圈|散件))",
        ),
    ]:
        if re.search(pattern, text):
            put(action, "抓取", value)
