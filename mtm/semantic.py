"""Conservative local interpretation of common Chinese operations, event assembly.

A clause is a lexical clue, never directly a code. The assembler tracks what is
in the operator's hand and whether a new, independent goal has interrupted it.
"""

from __future__ import annotations

import itertools
import math
import re

from .language import standardize as standardize
from .policy import contains, policy
from .semantic_facts import COUNT, NUM, apply_facts, number, put, review

WALK = "行走或符合条件的转身及台阶"
BEND = "弯腰、蹲下或跪下含直起"
SIT = "坐下和站起"
HAND = r"双手|两手|右手|左手|右脚|左脚"
ACTOR = r"操作人员|操作工|操作者|操作员|作业员|工人|员工|机器人"
PICK = r"拿取|抓取|取出|取下|拿出|拿起|捡起|捡|拣起|抓起|够取|拾取|拾起|提起|拿|(?<![选读获采收抽领争存夺截提])取(?!料后)|抓(?!取困难)"
PLACE = r"放回|放置到|放置于|放置在|放置至|放到|放入|放进|放至|放在|放上|放下|摆放到|装入|装进|装到|插入|插进|插到|套入|套上|贴到|贴上|粘上|搁在|置于|压入|移至|移到|送入|送至|送到|放置|靠放|推入|递给|交给|归位"
CHECK = r"目视检查|目检|目视确认|目视判断|查看|检查(?!位|区|台|装置|卡)|目视读取|读取|读出|观察"
BODY = r"双膝跪下|单膝跪下|弯腰|下蹲|蹲下|坐下|转身|步行|行走|走向|走到|走回|走动|走(?!动)|上台阶|上梯子"
CONTROL = r"按钮|开关|手柄|手轮|曲柄|扳机|脚踏板|踏板|操作杆|操纵杆|控制杆|启动键|确认键|按键"
PRESS = r"按下|按压|按动|按(?!钮|键|照|箱|批|层|盘|时|规定|要求|步骤|工序|惯例)|踩下|踩踏|脚踏|扳动|拨动|推动|拉动|旋转|转动|触发"
Z = r"拧紧|旋紧|锁紧|拧松|压紧|压实|松脱|手拧|旋拧|敲击|敲打|敲入|裁剪|剪断|划线|画线|书写|写下|写入|摇动|锤击|转动|旋转|按压|按下|拉动|推动"
SCAN = r"扫码(?!枪|区|器)|扫描(?!枪|区|器)|刷码|读码(?!机|器)"
WAIT = r"等待|等候|等到|机器自动|设备自动|设备运行|自动加工|自动检测|机器运行|设备加工|保压计时|等待中"
RELEASE = r"松手|松开(?:手指|双手|右手|左手)?$|放开手"
JOIN = r"(?:然后|随后|接着|再将|接下来|最后|继而|并且|同时|之后|接续|再|并|且|后)"
_START = rf"(?:{HAND}|{PICK}|{PLACE}|{BODY}|{PRESS}|{CHECK}|{SCAN}|{WAIT}|{Z}|{RELEASE}|将|把|从|用|起身|直起|站起|对准|对齐|连续|向前|打开|关闭|撕开|翻转|测量)"
_BOUNDARY = re.compile(
    rf"[，,。；;！？\n]+|(?<![随最之然接])(?={JOIN}(?:精确|准确|紧密|松弛|直接|再次)?{_START})|(?<!^)(?<![后再并时着])(?=(?:左手|右手)(?:从|拿|按|取|放|抓|持))"
)
_NEG = re.compile(
    r"未(?!知|确认|见|知晓|发现|检出|检测到|损坏|超出|超过|达标)|没有(?!缺陷|毛刺|划痕|裂纹|异常)|没(?:有)?做|无需(?!压力|施压)|并未|不(?:需要|必|用|再|去|进行|要)(?!施?压|压力)|不按|不取|不拿|不放"
)
_UNCERTAIN = re.compile(
    r"可能|疑似|似乎|好像|也许|看不清|看不到|未见|未确认|不确定|无法确认|不清楚|未知|不可辨|不明|遮挡|待核实|待确认|是否(?:执行|拿|按|扫描|扫码)|假如|假设|如果|或许"
)
_TOOL = r"扳手|扫码枪|扫描枪|电钻|螺丝刀|气枪|焊枪|镊子|钳子|卡尺|锤子|美工刀|剪刀|记号笔"
_META = re.compile(
    rf"^(?:(?:物料|工件|操作|手部|移动|最长|抓取|放置|拿取|放入)?(?:重量|重约|重为|单重|距离|最大距离|路径|路程)|放置精度|抓取难度|容易抓取|抓取容易|抓取困难|混放|精度|紧密配合|间隙|公差|误差|路程|频率|每(?:箱|批|层)|每{NUM}件|重复|共{NUM}次|DC\d+|约?{NUM}\s*(?:cm|kg|厘米|公斤|千克))",
    re.IGNORECASE,
)


def _pattern(items):
    return "|".join(map(re.escape, sorted(set(filter(None, items)), key=len, reverse=True)))


def _lexicon(rules):
    picks, puts, tools = [], [], []
    for word in rules["词汇"]["词条"]:
        expressions = word["词"] + word.get("同义候选", [])
        if "工具" in word["角色提示"]:
            tools.extend(expressions)
        elif word["id"] == "H001":
            picks.extend(x for x in expressions if len(x) > 1)
        elif word["id"] in ("H002", "H003", "H005", "H031"):
            puts.extend(x for x in expressions if len(x) > 1)
    return (
        re.compile(_pattern(picks) + "|" + PICK if picks else PICK),
        re.compile(_pattern(puts + PLACE.split("|"))),
        re.compile(_pattern(tools + _TOOL.split("|")), re.IGNORECASE),
    )


def _clauses(text: str):
    # Only split outside brackets. Keep measurements with their operation.
    # Find cuts on a same-length copy and always quote the original punctuation.
    masked = re.sub(r"[（(][^()（）]*[)）]", lambda m: "＿" * len(m[0]), text)
    bounds = [(0, 0), *(m.span() for m in _BOUNDARY.finditer(masked)), (len(text), len(text))]
    pending = ""
    for (_, start), (end, _) in itertools.pairwise(bounds):
        clause = text[start:end]
        clause = clause.strip()
        if not clause:
            continue
        if re.fullmatch(
            rf"(?:每(?:{NUM}件|箱|批|层)(?:执行|发生|操作)?(?:一|1)?次?|重复{NUM}次|(?:画面|动作|视线|手部|手臂|双手)?(?:有|被|存在)?遮挡|看不清|(?:可能|疑似))",
            clause,
        ):
            pending += clause
            continue
        yield (pending + "，" if pending else "") + clause
        pending = ""
    if pending:
        yield pending


def _clean(text: str) -> str:
    text = re.sub(
        r"[(（][^）)]*(?:kg|公斤|厘米|mm|cm|千克|频率|距离|行程|回弹|循环|单向|双向|重量|精度|抓取|间隙|DC[123])[^）)]*[)）]",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        rf"(?:每{NUM}件(?:执行|发生|操作)?(?:一|1)?次?|(?:距离|路程|重约|重量|重|约|单重|≤|不超过|为|:|：|\s)*{NUM}\s*(?:cm|厘米|千克|公斤|kg|g|克|毫米|mm)(?:的|处)?|{COUNT}|DC[123])",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"(?:混放|单独放置|容易抓取|抓取容易|抓取困难|松弛|紧密|粗略|大约|精确对位|精确定位|准确|精确|小心|连续|轻轻|直接|逐一|逐个|分别|依次|缓慢)(?:地|的)?",
        "",
        text,
    )
    return text.strip(" ，。、并再后了的将把")


def _noun(value: str) -> str:
    value = _clean(value)
    value = re.sub(
        r"(?:并|然后|随后|再)?(?:伸手|进行|送往|移向|移送|拿去|送去|移动|对准|对齐|预对准|松手|松开手|起身|直起|一同|一起|将其|把它|将它|把其)$",
        "",
        value,
    )
    return (
        ""
        if value in {"它", "之", "其", "该件", "该零件", "该物体", "此物", "其余", "该工件", "它们"}
        else value
    )


def _new(seg, text, hand):
    actor = re.search(ACTOR, text) or re.match(ACTOR, seg["text"])
    return {
        "segmentIds": [seg["id"]],
        "sourceText": seg["text"],
        "fragments": [(seg["id"], text)],
        "actionFamily": "",
        "actor": actor[0] if actor else "",
        "hand": hand,
        "verb": "",
        "object": "",
        "origin": "",
        "target": "",
        "tool": "",
        "method": "",
        "parallelGroup": "",
        "evidence": "explicit",
        "issue": "",
        "ruleHints": [],
        "quantity": None,
        "frequency": None,
        "parameters": {},
    }


def _set(action, family, verb, hint, subtype=None, **fields):
    action.update(actionFamily=family, verb=verb, **fields)
    action["ruleHints"].append(hint)
    if subtype:
        action["parameters"]["类型"] = subtype
    return action


def _body(action, text, verb):
    if verb in ("弯腰", "下蹲", "蹲下", "单膝跪下", "双膝跪下", "坐下"):
        if verb == "双膝跪下":
            action["quantity"] = 2
        if verb == "坐下" and "坐站两用" in text:
            action["quantity"] = 2
        return _set(action, "K", verb, "K02", SIT if verb == "坐下" else BEND)
    _set(action, "K", verb, "K01", WALK)
    if verb == "转身":
        angle = re.search(rf"({NUM})\s*(度|°)", text)
        if not angle or number(angle[1]) <= 90:
            review(action, "核实是否独立转身超过90度并影响时间")
        else:
            action["quantity"] = 1
            action["method"] = angle[0]
    elif verb in ("上台阶", "上梯子"):
        steps = re.search(rf"({NUM})\s*(?:级|步|阶)", text)
        if steps:
            action["quantity"] = number(steps[1])
        else:
            review(action, "核实台阶步数")
    else:
        distance = re.search(rf"({NUM})\s*(米|m(?![a-z])|厘米|cm)", text, re.IGNORECASE)
        action["verb"] = "行走"
        if direction := re.search(r"(?:往|向|朝)(?:左|右|前|后|内|外)(?:侧|方)?", text):
            action["method"] = direction[0]
        if distance:
            action["quantity"] = number(distance[1]) / (
                100 if distance[2].lower() in ("cm", "厘米") else 1
            )
        else:
            review(action, "需要实际行走米数")
        dest = re.search(r"(?:走向|走到|走回|至|前往|到)(.+)", text)
        if dest:
            action["target"] = dest[1]
    return action


def _classify(action, text, lex, config):
    pick_re, place_re, tool_re = lex
    clean = _clean(text)
    # A bare 至/到 can introduce a destination after a complete pick.
    clean = re.sub(
        r"(?<=[零件盘环箱子物栓壳体套盖板器圈])(?:至|到)(?=检查位|检查台|目视范围|检测区|检查区|工作台|夹具|工装)",
        "移至",
        clean,
    )
    clean = re.sub(r"^(?:已(?:经)?持有的?)", "手持", clean)
    tool = tool_re.search(clean)
    pick, place = pick_re.search(clean), place_re.search(clean)
    check = re.search(CHECK, clean)
    held = re.search(
        r"(?:已(?:经)?|手中|手里|手上|手)(?:正)?(?:拿着|抓着|握有|拿好|持有|持|握着|拿到|握住|拿在手中)(?:的)?",
        clean,
    )
    if re.search(WAIT, clean):
        return _set(action, "PROC", text, "L05")
    if pick and not held and (not place or pick.start() < place.start()):
        origin = re.search(r"(?:从|由|在)(.+?)(?:里|内|上|中)?(?:伸手|伸出手)?$", clean[: pick.start()])
        obj = _noun(clean[pick.end() : place.start() if place else None])
        if origin and origin[1]:
            action["origin"] = origin[1].rstrip("里内上中")
        if tool and tool[0] in obj:
            action["tool"] = tool[0]
        _set(action, "A", place[0] if place else "拿取", "A01", object=obj)
        if place:
            action["target"] = _noun(clean[place.end() :])
        return action
    if check and not (place and place.start() < check.start()):
        if "目视引导" in text or re.search("目视对准|目视对齐", text):
            return _set(action, "", text, "V01")
        _set(
            action,
            "VA",
            "读取" if "读" in check[0] else "目视检查",
            "V01",
            "独立视力控制",
            object=_noun(clean[check.end() :]),
        )
        if "读" in check[0]:
            chars = re.search(r"[a-zA-Z0-9]{1,}", action["object"])
            if chars:
                action["quantity"] = math.ceil(len(chars[0]) / 3)
        return action
    if place:
        before = clean[: place.start()]
        obj = _noun(before[held.end() :] if held else re.sub(r"^.*[把将]", "", before))
        obj = re.sub(r"^(?:右手|左手|双手|被|用手|操作员)+", "", obj)
        _set(action, "P", place[0], "P01", object=obj, target=_noun(clean[place.end() :]))
        if not held and re.match(r"^(?:预?对准|对齐|对正|瞄准)", obj):
            action.update(method=obj, object="")
        if held:
            action["method"] = "已持有"
        if tool:
            action["tool"] = tool[0]
        return action
    if held:
        return _set(action, "", "已持有", "P01", object=_noun(clean[held.end() :]))
    pressure = re.search(PRESS, clean)
    if pressure and re.search(CONTROL, clean):
        if re.search(
            r"标记为|标识为|可按|能按|应当|应该|要求按|按下前|按下之前|按下时才|指示.*亮|提示.*按下", text
        ):
            review(action, "只有说明或条件，无法确认实际启动")
            return _set(action, "", text, "N01")
        control_object = re.sub(r"^(?:并|再|后|和)?(?:松开|释放)", "", _noun(clean[pressure.end() :]))
        control_object = re.sub(r"(?:并|再|后|和)?(?:松开|释放)$", "", control_object)
        composite = contains(text, config["B01"]["组合信号"])
        subtype = "组合" if composite else "单一" if contains(text, config["B01"]["直接信号"]) else None
        return _set(
            action,
            "B",
            pressure[0],
            "B01",
            subtype,
            object=control_object,
            tool=tool[0] if tool else "",
        )
    if re.search(SCAN, clean) or (tool and re.search("使用|操作|用", text)):
        action["tool"] = tool[0] if tool else ""
        if re.search(r"固定(?:式)?(?:扫码器|读码器|扫描仪|扫码设备).{0,6}(?:自动|完成|扫描|扫码)", text):
            return _set(action, "PROC", text, "L05")
        if re.search(SCAN, clean):
            return _set(action, "", text, "L01")
    if re.search(r"(?:打开|关闭|合上|拉开|掀开|盖上).*(?:盖|门|抽屉)", clean):
        motion = re.search("打开|关闭|合上|拉开|掀开|盖上", clean)
        review(action, "核实是否直接操控把手或需抓握、调整和放置，不能按整门重量推定")
        return _set(action, "", motion[0], "A02", object=_noun(clean[motion.end() :]))
    if re.search("撑开|整理.*袋|扶持", clean):
        review(action, "核实是否独立拆袋或辅助扶持，不能依帧数确定次数")
        return _set(action, "", text, "L02")
    if re.search(r"撕开|剥离|拆袋|扯开|拆开.*袋|剥去", clean):
        if tool:
            return _set(action, "", text, "L02", tool=tool[0])
        return _set(action, "A", text, "L02")
    execute = re.search(Z, clean)
    if execute:
        if re.search(r"(?:按压|按下).*(?:调整|定位|装配)|(?:调整|定位|装配).*按压", text):
            review(action, "按压与调整的目的和先后不明，请核实是否为放置的一部分或独立执行")
            return _set(action, "", text, "L03")
        subtype = "一个动作"
        types = [name for name, words in config["Z01"].items() if contains(text, words)]
        if len(types) > 1:
            review(action, "Z01 多个执行类型冲突，请拆分并核实移回、固定和循环")
            subtype = None
        elif types:
            subtype = types[0]
        _set(
            action,
            "Z",
            execute[0],
            "Z01",
            subtype,
            object=_noun(clean[execute.end() :]),
            tool=tool[0] if tool else "",
        )
        if re.search("书写|写下|写入", text):
            chars = re.search(r"[A-Za-z0-9]+", clean[execute.end() :])
            action["ruleHints"].append("Z02")
            action["parameters"]["类型"] = "动作次序"
            if chars:
                action.update(quantity=len(chars[0]), frequency=2)
            else:
                review(action, "请确认逐字书写的字符数")
        return action
    return _set(action, "", text, "L03")


def _with_evidence(action, text):
    if _NEG.search(text):
        action["evidence"] = "negated"
        review(action, "原文否定该动作")
    elif _UNCERTAIN.search(text):
        action["evidence"] = "uncertain"
        review(action, "动作或必要条件存在不确定描述")
    if action["evidence"] != "explicit":
        action["ruleHints"].append("N01")
    if action["actionFamily"] == "B":
        text = re.sub(
            r"(?:每次|后续|按键|按压|按钮)?(?:实际)?行程(?:为|约)?[\d.]+(?:厘米|毫米|cm|mm)", "", text
        )
    apply_facts(action, text)
    return action


def _merge(a, b, include_facts=True):
    a["fragments"].extend(b["fragments"])
    for sid in b["segmentIds"]:
        if sid not in a["segmentIds"]:
            a["segmentIds"].append(sid)
            a["sourceText"] += "\n" + b["sourceText"]
    if not include_facts:
        return
    for key, val in b["parameters"].items():
        put(a, key, val)
    for key in ("quantity", "frequency"):
        if b[key] is not None:
            put(a, key, b[key])
    if b["evidence"] != "explicit":
        a["evidence"] = b["evidence"]
    if b["issue"]:
        review(a, b["issue"])
    a["hand"] = a["hand"] or b["hand"]


def _compatible(a, b):
    return not a["hand"] or not b["hand"] or a["hand"] == b["hand"] or "双手" in (a["hand"], b["hand"])


class _Sequence:
    """One station and step group; object continuity never crosses a group boundary."""

    def __init__(self, lex, config):
        self.config = config
        self.lex = lex
        self.rows = []
        self.held = None
        self.tool = None
        self.posture = None
        self.interrupted = False
        self.simultaneous = False

    def _add(self, action):
        if self.rows and self.simultaneous:
            prev = self.rows[-1]
            group = prev["parallelGroup"] or f"{prev['segmentIds'][0]}-{len(self.rows)}"
            prev["parallelGroup"] = action["parallelGroup"] = group
            if not prev["hand"] or not action["hand"] or prev["hand"] == action["hand"]:
                for row in (prev, action):
                    review(row, "核实并行关系及独立控制，避免按先后重复计数")
            else:
                for row in (prev, action):
                    row["ruleHints"].append("A03")
                    review(row, "双手同时处理不同对象，核实第二手控制要求，避免重复计数")
        self.simultaneous = False
        self.rows.append(action)

    def _accept(self, action):
        family = action["actionFamily"]
        verb = action["verb"]
        held = self.held
        if action["evidence"] in ("negated", "uncertain"):
            self._add(action)
            self.interrupted = True
            return
        if family == "K":
            if (
                verb == "行走"
                and self.rows
                and self.rows[-1]["verb"] == "转身"
                and self.rows[-1]["evidence"] == "explicit"
            ):
                prev = self.rows.pop()
                _merge(prev, action, False)
                action.update(
                    segmentIds=prev["segmentIds"],
                    sourceText=prev["sourceText"],
                    fragments=prev["fragments"],
                )
            elif verb in ("弯腰", "蹲下", "下蹲", "单膝跪下", "双膝跪下", "坐下"):
                self.posture = action
            self._add(action)
            return
        if family == "P" and verb in ("放回", "归位") and self.tool and _compatible(self.tool, action):
            tool = self.tool
            if (
                action["tool"]
                and tool["tool"] != action["tool"]
                and {tool["tool"], action["tool"]} != {"扫描枪", "扫码枪"}
            ):
                review(action, "归还的工具与前文不一致")
            else:
                _merge(tool, action)
                if (
                    action["target"]
                    and action["target"] != tool["tool"]
                    and not re.fullmatch("扫描枪|扫码枪", action["target"])
                ):
                    tool["verb"] = "放回" + action["target"]
                else:
                    tool["verb"] = "放回"
                tool.update(actionFamily="H", object="", method=tool["method"] or "定位")
                tool["ruleHints"] = ["H01"]
                if not tool["target"] and tool["method"] == "定位":
                    review(tool, "请确认工具的使用位置与实际用途")
                self.held = self.tool = None
                return
        if self.tool and (
            "L01" in action["ruleHints"] or (family == "" and re.search("对准|对齐|定位", verb))
        ):
            tool = self.tool
            _merge(tool, action)
            if "L01" in action["ruleHints"]:
                tool["method"] = "扫码"
                if not tool["target"]:
                    tool["target"] = re.sub(r"^.*?(?:扫码|扫描|刷码)", "", verb)
            else:
                tool["target"] = re.sub("^.*?(?:对准|对齐|定位)", "", verb)
            return
        if family == "Z" and self.tool and _compatible(self.tool, action):
            if not action["tool"]:
                action["tool"] = self.tool["tool"]
            if action["tool"] == self.tool["tool"] and action["object"]:
                self.tool["target"] = self.tool["target"] or action["object"]
        if family == "Z" and not action["object"] and held and _compatible(held, action):
            action["object"] = held["object"]
        if family == "A" and "A01" in action["ruleHints"]:
            if (
                held
                and held["actionFamily"] == "A"
                and not held["target"]
                and held["object"] == action["object"]
                and not self.interrupted
            ):
                review(held, "相邻片段重复取同一对象，请核实是否重复观察")
                review(action, "相邻片段重复取同一对象，请核实是否重复观察")
            self.held = action
            self.interrupted = False
            self.tool = action if action["tool"] else None
            if not action["object"]:
                review(action, "取物对象不明确")
            if action["verb"] in ("放下", "放回") and action["tool"] and not action["target"]:
                review(action, "工具的使用和放回过程需要核实")
        elif verb == "已持有":
            if (
                held
                and held["actionFamily"] == "A"
                and held["object"] == action["object"]
                and not held["target"]
                and _compatible(held, action)
            ):
                _merge(held, action, False)
                return
            self.held = action
            self.interrupted = True
            return
        elif family == "P":
            if (
                held
                and _compatible(held, action)
                and (not action["object"] or not held["object"] or action["object"] == held["object"])
            ):
                if held["hand"] and action["hand"] and held["hand"] != action["hand"]:
                    # A hand joins or withdraws while the same object is under control.
                    # Keep the observation for review, never infer a second independent placement.
                    if not action["object"] and not re.search("将其|把它|该件", action["sourceText"]):
                        review(action, "手别改变且对象指代不明，请核实是否换手或另取")
                        self.interrupted = True
                if (
                    not self.interrupted
                    and not held["target"]
                    and action["method"] != "已持有"
                    and not self.simultaneous
                ):
                    if any(re.search("逐个|分别|逐一|依次", q) for _, q in action["fragments"]):
                        review(held, "多件取出并逐件分配，核实抓取批次及独立放置次数")
                        review(action, "逐件分配不能按一次连续取放合并，请核实件数和抓取方式")
                        action["object"] = action["object"] or held["object"]
                        self.interrupted = True
                        self._add(action)
                        return
                    held.update(
                        verb=verb, target=action["target"], method=action["method"] or held["method"]
                    )
                    _merge(held, action)
                    return
                action["object"] = action["object"] or held["object"]
                action["hand"] = action["hand"] or held["hand"]
                if held["verb"] == "已持有":
                    _merge(held, action, False)
                    action.update(
                        segmentIds=held["segmentIds"],
                        sourceText=held["sourceText"],
                        fragments=held["fragments"],
                    )
            elif not action["method"]:
                review(action, "请确认此前是否已持有对象，或应与拿取合并")
                if held and held["verb"] == "已持有":
                    review(held, "持物与另一动作可能并行，核实手别和控制要求")
                    self._add(held)
                    self.simultaneous = True
            self.held = action
            self.interrupted = True
        elif family == "VA":
            if held and held["actionFamily"] == "A":
                held["ruleHints"].append("P01")
            self.interrupted = True
            if held and not action["object"]:
                action["object"] = held["object"]
        elif (
            family == "B"
            and self.rows
            and self.rows[-1]["actionFamily"] == "B"
            and self.rows[-1]["object"] == action["object"]
            and _compatible(self.rows[-1], action)
        ):
            review(self.rows[-1], "B01 同一控制件连续出现，核实是否重复或重新够取")
            review(action, "B01 同一控制件连续出现，核实是否重复或重新够取")
            self.interrupted = True
        elif family == "B" and self.tool and re.search("扳机", action["object"]):
            action["tool"] = self.tool["tool"]
            if re.search(SCAN, action["object"]):
                self.tool["method"] = "扫码"
                action["object"] = "扳机"
            self.interrupted = True
        elif "L01" in action["ruleHints"]:
            review(action, "核实手持或固定扫码方式、取放及独立触发动作")
        elif not family:
            if (
                held
                and _compatible(held, action)
                and not self.simultaneous
                and not held["target"]
                and not self.interrupted
                and re.search(r"对准|对正|对齐|预对准|目视引导|扶住|移动到|移动至|移向|伸手|移离", verb)
                and (
                    not re.search(r"将|把", verb) or held["object"] in verb or re.search("将其|把它", verb)
                )
            ):
                _merge(held, action)
                if re.search(r"对准|对正|对齐", verb):
                    held["method"] = verb
                return
            review(action, "请确认动作类别与独立操作目的")
            if not self.simultaneous:
                self.interrupted = True
        else:
            self.interrupted = True
        self._add(action)

    def parse(self, segment):
        hand = segment.get("hand", "")
        for clause in _clauses(segment["text"]):
            if (
                self.rows
                and self.rows[-1]["actionFamily"] == "B"
                and re.match("^(?:每次(?:仅|只|均|都)?|后续(?:每次)?|按键行程|实际行程|行程)", clause)
            ):
                _merge(self.rows[-1], _new(segment, clause, hand), False)
                continue
            if (
                clause.startswith(("一边", "另一边", "同时"))
                and self.rows
                and (not clause.startswith("一边") or "一边" in self.rows[-1]["sourceText"])
            ) or (
                self.rows
                and self.rows[-1]["fragments"][-1][0] == segment["id"]
                and re.search(r"(?:右手|左手)(?:持|握|扶)", self.rows[-1]["fragments"][-1][1])
                and re.search(HAND, clause)
            ):
                self.simultaneous = True
            text = re.sub(
                r"^(?:一边|另一边|然后|之后|接着|最后|随后|同时|再|并且|并|后|接下来|先)+", "", clause
            ).strip()
            if not text:
                continue
            hand_match = re.search(HAND, text)
            if hand_match:
                hand = hand_match[0].replace("两手", "双手")
            if re.fullmatch(rf"(?:{ACTOR}|{HAND}|同时|伸手|继续)+", text):
                if hand_match and self.rows and "同时" in clause:
                    self.simultaneous = True
                continue
            if (
                self.rows
                and _META.match(text)
                and not re.search(r"按下|拿取|取出|行走|装入|插入|放入|检查|扫码|转动|旋转|踩下", text)
            ):
                apply_facts(self.rows[-1], text)
                _merge(self.rows[-1], _new(segment, text, hand), False)
                continue
            posture_end = re.search(r"(?:起身|直起|站起身?|直腰)(?=$|放|将|把|走)", text)
            if posture_end and self.posture and not _NEG.search(text):
                self.posture["verb"] += "并" + posture_end[0]
                _merge(self.posture, _new(segment, text, hand), False)
                self.posture = None
                text = text[: posture_end.start()].rstrip("并再后") + text[posture_end.end() :]
                if not text:
                    continue
            if re.fullmatch(r"(?:伸手|伸出手|移动|抬手|伸出左手|伸出右手)", text):
                continue
            if self.held and re.fullmatch(rf"(?:{HAND})?(?:{RELEASE})", text):
                _merge(self.held, _new(segment, text, hand), False)
                self.held = self.tool = None
                continue
            body = re.search(BODY, text)
            if body and not re.search(WAIT, text):
                following = re.search(
                    rf"(?:{PICK}|{PLACE}|{CHECK}|{PRESS}|{SCAN}|{Z}|{WAIT}|{BODY})", text[body.end() :]
                )
                stop = body.end() + following.start() if following else len(text)
                prefix = text[:stop]
                if following and body[0] in ("弯腰", "下蹲", "蹲下", "双膝跪下", "单膝跪下"):
                    stop = body.end()
                    prefix = text[:stop]
                if not re.search(rf"{PICK}|{PLACE}|{CHECK}|{PRESS}", text[: body.start()]):
                    self._accept(_with_evidence(_body(_new(segment, prefix, ""), prefix, body[0]), prefix))
                    text = text[stop:]
                    if not text:
                        continue
            # Within a single phrase an independent check or operation can
            # interrupt a transfer even in the absence of punctuation.
            for part in _subgoals(text):
                action = _new(segment, part, hand)
                self._accept(_with_evidence(_classify(action, part, self.lex, self.config), part))

    def finish(self):
        if self.held and self.held["verb"] == "已持有":
            review(self.held, "请确认已持物的后续动作")
            self._add(self.held)
        for action in self.rows:
            if (
                action["actionFamily"] == "A"
                and action["tool"]
                and (not action["target"] or action["verb"] == "拿取")
            ):
                review(action, "请确认取用工具的目的和是否归还")
            if "L02" in action["ruleHints"] and not action["quantity"]:
                review(action, "请核实拆袋方式与动作次数")
            if action["actionFamily"] == "P" and not action["object"] and not action["tool"]:
                review(action, "请确认所放置的对象")
            if (
                action["actionFamily"] == "A"
                and "A01" in action["ruleHints"]
                and not action["target"]
                and not action["tool"]
                and "P01" not in action["ruleHints"]
            ):
                review(action, "取物后的目标位置或独立目的需核实")
            if not action["actionFamily"] and action["evidence"] == "explicit":
                action["evidence"] = "uncertain"
            action["ruleHints"] = list(dict.fromkeys(action["ruleHints"]))
        return self.rows


def _subgoals(text):
    pickup = re.search(PICK, text)
    check = re.search(CHECK, text)
    placement = re.search(PLACE, text)
    cuts = {0, len(text)}
    if pickup and check and pickup.end() < check.start():
        cuts.add(check.start())
    if check and placement and check.end() < placement.start():
        cuts.add(placement.start())
    if pickup:
        for onward in re.finditer(rf"(?:{SCAN}|对准|按下|拧紧|旋紧|手拧|敲击|扳动|等待)", text):
            if onward.start() > pickup.end() and not re.match("拧紧枪", text[onward.start() :]):
                cuts.add(onward.start())
    parts = sorted(cuts)
    for start, end in itertools.pairwise(parts):
        if text[start:end].strip():
            yield text[start:end].strip()


def parse_local(segments: list[dict], rules: dict) -> list[dict]:
    lex = _lexicon(rules)
    rows = []
    current = None
    sequence = None
    for seg in segments:
        key = (seg.get("station", ""), seg.get("groupId", ""))
        if key != current:
            if sequence:
                rows.extend(sequence.finish())
            current = key
            sequence = _Sequence(lex, policy(rules))
        sequence.parse(seg)
    if sequence:
        rows.extend(sequence.finish())
    return rows
