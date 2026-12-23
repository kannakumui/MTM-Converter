"""Conservative local interpretation of common Chinese operations, event assembly.

A clause is a lexical clue, never directly a code. The assembler tracks what is
in the operator's hand and whether a new, independent goal has interrupted it.
"""

from __future__ import annotations
from functools import lru_cache

import itertools
import math
from . import patterns as re

from .language import standardize as standardize
from .policy import contains, policy
from . import bps
from .semantic_facts import COUNT, NUM, JOINT_MASS, apply_facts, number, put, review

WALK = "行走或符合条件的转身及台阶"
BEND = "弯腰、蹲下或跪下含直起"
SIT = "坐下和站起"
HAND = r"双手|两手|右手|左手|右脚|左脚"
ACTOR = r"操作人员|操作工|操作者|操作员|作业员|工人|员工|搬运员|物流员|仓管员|物料员|配料员|装配工(?!件|具|装|位|序)|检验员|检验工(?!件|具|装|位|序)|质检员|工作人员|作业人员|机器人"
PICK = r"拿起来|拿出来|取出来|取下来|抓起来|(?:捏|拾|拣|夹|抓|捡|选)取(?!难度|方式|方法|距离|条件)|(?:拿|取|拎|提|捡|夹|抱|抬|抓|抽|搬|扛|捧|端|捞|拖|拔)走|(?:拎|抱|端|捧|搬|抄|托|捏|夹|挑|攥)起|抬起(?=[一两二三四五六七八九十0-9]|放在|摆在|置于|原来|静放|存放|一台)|拿下|提下来|卸下|捧起|抽出|取来|取用|拿取|抓取|取出|取下|摘下|拿出|拿起|捡起|捡|拣起|抓起|够取|拾取|拾起|提起|拿|(?<![选读获采收抽领争存夺截提])取(?!料后|消)|抓(?!取困难)"
_TRANSFERS = tuple(
    v + suffix
    for v in ("移", "移动", "移送", "送", "推", "拉", "搬", "举", "提", "端", "捧", "抬", "托", "翻")
    for suffix in ("到", "至")
)
PLACE = (
    r"放进去|放下来|搁到|塞入|塞进|交到|送给|放于|置入|平放在|平放到|平放至|丢入|丢进|放回|放置到|放置于|放置在|放置至|放到|放入|放进|放至|放在|放上|放下|摆放到|摆在|摆上|摆到|搁上|递到|递至|扔到|丢到|落到|铺到|装入|装进|装到|插入|插进|插到|套入|套上|贴到|贴上|粘上|搁在|置于|压入|送入|放置|靠放|推入|递给|交给|传给|归位|"
    + "|".join(_TRANSFERS)
)
REPOSITION = r"调整|微调|调正|摆正|校正"
_ATTRIBUTE = re.compile(r"(位置|方向|方位|朝向|角度|姿态|对中|高低)$")
_NEW_GOAL = re.compile(r"另行|单独|独立|重新|另外|再次|另一个|换到|松手后|放手后")
CHECK = r"(?:看看|看一下|看清楚?|分辨|判定|判别|判断|辨认)(?!看板|台|机构|按钮|开关|过程|装置|标准|指令|要求|位|程序|模块|结果|区|工序|步骤|能力)(?=[^，。；？]{0,24}(?:是否|有无|有没有|是不是|能否|颜色|色差|色号|批次|批号|序列号|编号|读数|字样|标识|符号|数值|刻度|刻字|亮灭|故障码))|核对|核查|判读|(?:用眼|目视|肉眼|逐项)?(?:比对|比较)(?=[^，。；]{1,34}(?:是否|有没有|有无|是不是|一致|符合|相同|相符))|查验|检视|辨别|检验(?!凳|椅|区|台|位|板|单|架|用|员|室|装置|夹具)|目视检查|目检|目视确认|目视判断|查看|检查(?!位|区|台|装置|卡|凳|板|座|架|员|工位|工装|机|站|框|夹具|表单|单据)|目视读取|读取|读出|读(?=一次)|观察|(?:确认|判断|核实|查验|辨认|辨别)(?=[^，。；？]{1,30}(?:是否|有没有|有无|是不是))"
BODY = r"(?:返回|前往|回到|抵达)(?=[^，,。；;]{0,12}(?:工位|工作台|操作台|料架|作业区|工段|站点|区域))|后退|前行(?!走)|双膝跪下|单膝跪下|跪下|弯腰|俯身|下蹲|蹲下|坐下|转身|步行|行走|走向|走到|走回|走动|(?<![拿提带取送拖领搬夹拎抬抱推捧挑捡接抽拉扛抓赶递掏扔转运])走(?!动|线|道|向图|料|纸|刀|带|丝|轨|轴|速|针|气|向标)|上台阶|上梯子"
CONTROL = (
    r"按钮|开关|手柄|手轮|曲柄|扳机|脚踏板|踏板|操作杆|操纵杆|控制杆|拨杆|启动键|确认键|按键"
    r"|(?<=按[下动压])[\w-]{1,14}?(?<![平花轴斜楔关])键(?=$|[，。；]|\d+次)"
)
PRESS = rf"(?:松开|释放|解除)(?=[^，。]{{0,9}}(?:{CONTROL}))|按下|按压|按动|按(?!钮|键|照|顺序|顺次|次序|规范|标准|次|流程|编号|方向|数量|图|计划|箱|批|层|盘|时|规定|要求|步骤|工序|惯例)|踩下|踩踏|踏下|脚踏|扳动|拨动|推动|拉动|旋转|转动|触发|扣(?:动|下|一下|压|紧)?(?=.{{0,8}}扳机)"
Z = r"擦拭|擦洗|刷洗|拧紧|旋紧|锁紧|拧松|压紧|压实|松脱|手拧|旋拧|敲击|敲打|敲入|裁剪|剪断|划线|画线|书写|写下|写入|摇动|锤击|转动|旋转|按压|按下|拉动|推动"
SCAN = r"扫码(?!枪|区|器)|扫描(?!枪|区|器)|刷码|读码(?!机|器)"
WAIT = r"等待|等候|等到|机器自动|设备自动|设备运行|自动加工|自动检测|机器运行|设备加工|保压计时|等待中"
RELEASE = r"松手|松开(?:手指|双手|右手|左手)?$|放开手"
JOIN = r"(?:然后|随后|接着|再将|接下来|最后|继而|并且|同时|之后|其后|接续|再|并|且|后)"
_START = rf"(?:{HAND}|{PICK}|{PLACE}|{BODY}|{PRESS}|{CHECK}|{SCAN}|{WAIT}|{Z}|{RELEASE}|将|把|从|用|起身|直起|站起|对准|对齐|连续|向前|打开|关闭|撕开|翻转|测量)"
_BOUNDARY = re.compile(
    rf"[，,。；;！？\n]+|(?<![紧随最之然接其])(?={JOIN}(?:精确|准确|紧密|松弛|直接|再次)?{_START})|(?<!^)(?<![后再并时着])(?=(?:左手|右手)(?:从|拿|按|取|放|抓|持))"
)
_NEG = re.compile(
    r"未(?!知|确认|见|知晓|发现|检出|检测到|损坏|超出|超过|达标)|没有(?!缺陷|毛刺|划痕|裂纹|异常)|没(?:有)?做|无需(?!压力|施压)|并未|不(?:需要|必|用|再|去|进行|要)(?!施?压|压力)|不按|不取|不拿|不放"
)
_UNCERTAIN = re.compile(
    r"可能|疑似|似乎|好像|也许|看不清|看不到|未见|未确认|不确定|无法确认|不清楚|未知|不可辨|不明|遮挡|待核实|待确认|是否(?:执行|拿|按|扫描|扫码)|假如|假设|如果|或许"
)
_PARAMETER = r"(?:目标位置|放置位置|去向|目的地|抓取难度|重量档?|放置精度|距离档?|数量|频率)"
_MISSING_FIELD = re.compile(
    rf"{_PARAMETER}(?:为|是|[:：])?\s*(?:未知|不明|不详|不清楚|未说明|未给出|未注明|未提供|未确认|待确认|待核实|不确定)"
    rf"|(?:未|没(?:有)?)(?:说明|给出|注明|提供|标注|确认)(?:具体|实际)?{_PARAMETER}"
)
_TOOL = r"拧紧枪|清洁布|抹布|毛刷|扳手|扫码枪|扫描枪|电钻|螺丝刀|气枪|焊枪|镊子|钳子|卡尺|锤子|美工刀|剪刀|记号笔"
_META = re.compile(
    rf"^(?:(?:物料|工件|操作|手部|移动|最长|抓取|放置|拿取|放入)?(?:主要尺寸|尺寸|自由搬运|自由搬动|重量|重约|重为|单重|距离|最大距离|路径|路程)|放置精度|抓取难度|容易抓取|抓取容易|抓取困难|混放|精度|紧密配合|间隙|公差|误差|路程|数量|频率|每(?:箱|批|层)|每{NUM}件|重复|共{NUM}次|DC\d+|约?{NUM}\s*(?:cm|kg|厘米|公斤|千克))",
    re.IGNORECASE,
)


def _pattern(items):
    return "|".join(
        map(re.escape, sorted(set(filter(None, items)), key=len, reverse=True))
    )


def _lexicon(rules):
    picks, puts, tools = [], [], []
    placement_terms = rules["句型"]["P"].get("词条线索", ())
    for word in rules["词汇"]["词条"]:
        expressions = word["词"] + word.get("同义候选", [])
        if "工具" in word["角色提示"]:
            tools.extend(expressions)
        elif word["id"] == "H001":
            picks.extend(x for x in expressions if len(x) > 1)
        elif word["id"] in placement_terms:
            puts.extend(x for x in expressions if len(x) > 1)
    return _patterns_for(tuple(picks),tuple(puts),tuple(tools))


@lru_cache(maxsize=4)
def _patterns_for(picks, puts, tools):
    # Only cache immutable lexical values; edited terms create a different key.
    picks, puts, tools = list(picks), list(puts), list(tools)
    return (
        re.compile(r"拿起来|拿出来|取出来|取下来|抓起来|" + _pattern(picks) + "|" + PICK if picks else PICK),
        re.compile(_pattern(puts + PLACE.split("|"))),
        re.compile(_pattern(tools + list(bps.INSTRUMENTS) + _TOOL.split("|")), re.IGNORECASE),
    )


_DELAY = re.compile(
    rf"(?:再|间隔|相隔|过|隔|经过|又过|过了|等待了?|等待|停留了?|停顿了?|大约|约){{0,2}}"
    rf"(?:{NUM}|半)\s*(?:毫秒|秒(?:钟)?|分钟?|小时|刻钟|s|min)(?:钟|左右|整)?(?:之?后|以后)?",
    re.I,
)


def _clauses(text: str):
    from .control_evidence import single_operation
    from .semantic_facts import batch_offset

    from .professional import _MANUAL_REPEAT
    from .cycle_note import condition as cycle_condition
    from .actuation import combined_selection, _EACH_ONCE
    if cycle_condition(text) or single_operation(text) or _MANUAL_REPEAT.fullmatch(text) or combined_selection(text) or _EACH_ONCE.fullmatch(text):
        yield text
        return
    # Only split outside brackets. Keep measurements with their operation.
    # Find cuts on a same-length copy and always quote the original punctuation.
    from .scope import mask_labels
    masked = re.sub(r"[（(][^()（）]*[)）]", lambda m: "＿" * len(m[0]), mask_labels(text))

    # A simultaneous operation on a batch can have a single instrument.
    # Keep the instrumental phrase attached unless it already contains an action.
    def is_boundary(m):
        if masked[:m.start()].rsplit("，", 1)[-1] in ("稍后", "稍候", "片刻后") and masked.startswith(("再","又","接着"), m.start()):
            return False
        if masked.startswith("后", m.start()) and re.fullmatch(
            r"(?:操作完|工作结束|操作结束|看完|读完|检查完)", masked[:m.start()].rsplit("，",1)[-1]
        ) and re.match(r"后(?:再|随即)?(?:站起|起身|直起|站直|直腰|离座)", masked[m.start():]):
            return False
        if masked.startswith("接着",m.start()) and re.fullmatch(
            r"(?:[左右双]手|两手|手指)?(?:仍然?|一直|始终|全程|继续)",masked[:m.start()].rsplit("，",1)[-1]
        ) and re.match(r"接着(?:拿住|握住|拿着|夹住|握紧|捏住|托住|抱住)(?:不放|它|其|该件)?(?:$|[，,。；])",masked[m.start():]):
            return False
        # Elapsed time modifies the following action. Repeating a check
        # after a delay is two checks, not a third inferred action.
        if _DELAY.fullmatch(masked[:m.start()].rsplit("，",1)[-1]) and (
            masked.startswith(("后","之后","以后"),m.start()) or masked[:m.start()].endswith("后")
        ):
            return False
        # 用左手 / 换右手 are a subject marker, not a separate use of a tool.
        if re.match(HAND, masked[m.start():]) and re.search(r"(?:用|换用|改用|再用|换成|由|将|把)$",masked[max(0,m.start()-4):m.start()]):
            return False
        # A terminal force qualifier modifies the fastening. Keep its
        # tool preposition attached; a preceding operation still ends here.
        if masked.startswith("最后", m.start()) and re.fullmatch(
            r"(?:用|以|使用)(?:手中|手上|已|已经|握住|的|拿着){0,4}(?:[\w-]{0,5}扳手|套筒|螺丝刀|手指|指尖|手掌)",
            masked[:m.start()].rsplit("，", 1)[-1],
        ) and re.match(r"最后(?:用力|施力|使劲|加力|短促)", masked[m.start():]):
            return False
        if masked.startswith("后", m.start()):
            # A direction (向后推) or a time prefix (结束后) belongs
            # to the predicate, unlike a preceding action followed by 后.
            prefix = masked[:m.start()].rsplit("，", 1)[-1]
            if prefix.endswith(("往", "向", "朝")) or re.fullmatch(
                r"(?:上述过程|过程|设备|机器)?(?:从|由|用|使用|结束|完成|完毕|终止|到位|停止|停稳|读完|用完|检查完|到达|到站)", prefix
            ):
                return False
        if re.match(
            r"^(?:且|并且|并)(?:抓取|夹取|拿取|捏取|取出|握持)(?:难度)?(?:很|较|比较|非常)?(?:容易|困难|难)的[\w-]",
            masked[m.start():],
        ):
            return False
        if masked[max(0,m.start()-1):m.start()+1] in ("一并", "合并", "兼并"):
            return False
        if not masked.startswith("同时", m.start()):
            return True
        left = re.split(r"[，,。；;！？\n]", masked[: m.start()])[-1]
        if re.fullmatch(rf"(?:{ACTOR}|{HAND}|用){{1,3}}",left) and JOINT_MASS.match(masked,m.start()):
            return False
        # 同时 can modify the acquisition of a batch from one source.
        # An adverbial location is not the first of two parallel operations.
        if re.fullmatch(r"(?:[左右双]手|操作者|操作员|工人)?(?:在|由|从)[\w-]{1,14}(?:中|内|上|处|里|旁|出料口|工位)",left) and not re.search(
            r"拿起|取出|拿出|提起|拎起|拿到|装入|放到|放入|放在|走到|去拿|检查|核对|拧紧|拔出|按下|移动",left
        ) and re.match(rf"同时(?:用[左右双]手)?(?:{PICK}|抓起|捧起|抱起|端起|捞起)",masked[m.start():]):
            return False
        # 同时 inside a single transfer may modify its orientation. Keep
        # both physical facts together only for that one controlled object.
        from .handling import _IN_TRANSIT
        if left.endswith("的"):
            right=re.split(r"[，,。；;！？\n]",masked[m.start():])[0]
            if _IN_TRANSIT.fullmatch(left+right) and not re.search(HAND, right):
                return False
        return not re.fullmatch(
            r"(?:[左右双]手)?(?:使用|用|借助)[^，。；]{1,22}(?:工具|枪|扳手|设备|机|夹具|钳|钻)",
            left,
        )

    bounds = [
        (0, 0),
        *(m.span() for m in _BOUNDARY.finditer(masked) if is_boundary(m)),
        (len(text), len(text)),
    ]
    pending = ""
    for (_, start), (end, _) in itertools.pairwise(bounds):
        clause = text[start:end]
        clause = clause.strip()
        if clause and batch_offset(clause) == len(clause):
            pending += clause
            continue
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
    text = _MISSING_FIELD.sub("", text)
    text = re.sub(r"[(（][、,，和及\s]*[）)]", "", text)
    text = re.sub(
        r"[(（][^）)]*(?:kg|公斤|厘米|mm|cm|千克|克|频率|数量|距离|行程|回弹|循环|单向|双向|重量|精度|抓取|间隙|DC[123])[^）)]*[)）]",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        rf"(?:每{NUM}件(?:执行|发生|操作)?(?:一|1)?次?|(?:距离|路程|重约|重量|重|约|单重|≤|不超过|为|:|：|\s)*{NUM}\s*(?:cm|厘米|千克|公斤|kg|g|克|毫米|mm)(?:的|处)?|(?<![第每另上下一二三四五六七八九十0-9]){COUNT}|DC[123])",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"(?:混放|单独放置|容易抓取|抓取容易|抓取困难|松弛|紧密|粗略|大约|精确对位|精确定位|准确|精确|小心|连续|轻轻|直接|逐[一个件颗片根条]|分别|依次|缓慢)(?:地|的)?",
        "",
        text,
    )
    return re.sub(r"(?:共计|总共|累计|一共|共)$", "", text).strip(" ，。、并再后了的将把")


def _noun(value: str) -> str:
    from .roles import patient, CLASSIFIER

    # The initial 把 in this noun is lexical, not the disposal marker.
    if re.fullmatch(r"(?:一[只件个]|该|这个|那个)?把手",value):
        return "把手"
    value = patient(CLASSIFIER.sub("", _clean(value)))
    value = re.sub(
        r"(?:并|然后|随后|再)?(?:伸手|进行|送往|移向|移送|拿去|送去|移动|对准|对齐|预对准|松手|松开手|起身|直起|一同|一起|将其|把它|将它|把其)$",
        "",
        value,
    )
    return (
        ""
        if value
        in {
            "它",
            "之",
            "其",
            "该件",
            "该零件",
            "该物体",
            "此物",
            "其余",
            "该工件",
            "它们",
        }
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
        "assumptions": [],
        "suggestions": [],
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


def _object_before(prefix, held=None):
    """Recover the patient of a disposal construction without actor/hand markers."""
    value = prefix[held.end() :] if held else re.sub(r"^.*[把将]", "", prefix)
    return _noun(re.sub(rf"^(?:(?:{ACTOR})|(?:{HAND})|被|用手|以手|将|把)+", "", value))


def _positioning(action, clean, text, adjust, held, config):
    """Resolve a spatial goal separately from the means used to attain it.

    A technical set point or an adjustment noun alone does not evidence placement.
    A compound with two independently counted operations needs explicit review.
    """
    prefix, suffix = clean[: adjust.start()], clean[adjust.end() :]
    before = _object_before(prefix, held)
    attr = _ATTRIBUTE.search(suffix)
    force = re.search(PRESS, before)
    if not (attr or force) or re.search(CONTROL, clean):
        return None
    if force:
        before = _object_before(before[: force.start()]) or _noun(before[force.end() :])
    before = _noun(_NEW_GOAL.sub("", before))
    after = _noun(suffix[: attr.start()] if attr else suffix)
    if before and attr and re.fullmatch(PLACE, after):
        after = ""
    if before and after and before != after:
        return None
    obj = after or before
    if force and not obj and not attr:
        return None
    _set(
        action,
        "P",
        adjust[0],
        "P01",
        object=obj,
        method=(force[0] if force else "") + (attr[0] if attr else ""),
    )
    if held:
        action["method"] += "已持有"
    if force:
        action["ruleHints"].extend(["N02", "Z01"])
        if re.search(COUNT, text) or any(
            contains(text, words) for words in config["Z01"].values()
        ):
            review(action, "同时出现执行条件与定位目标，请核实是否须拆出独立动作周期")
        else:
            action["assumptions"].append(
                "暂把施力视为定位方式，若施力具有独立目的，请核对动作边界"
            )
            action["suggestions"].append(
                dict(
                    family="Z",
                    condition="仅在实际为一个独立单向动作、调整不另构成放置时选用",
                    parameters={"类型": "一个动作"},
                )
            )
    return action


_WALK_END = re.compile(
    rf"(?:步行|行走|前行|后退|走)(?:了|约|大约|共计|共|向[前后左右])*\s*"
    rf"{NUM}\s*(?:米|m|厘米|cm)(?:后)?\s*$", re.I
)
_ARRIVAL = re.compile(r"\s*(?:并|随后|然后)?(?:到达|抵达)了?\s*(.{1,48}?)\s*$")


def walk_endpoint(lead, tail):
    """A measured walk may have an adjacent destination complement."""
    match = _ARRIVAL.fullmatch(tail)
    if not match or not _WALK_END.search(lead):
        return ""
    from . import lexicon
    from .roles import predicates
    from .scope import state

    target = match[1]
    if (
        state(tail) != "完成"
        or re.search(rf"{HAND}|{COUNT}|{NUM}\s*(?:米|cm|m\b)|并|随后|再|接着|以便|为了|后将|开始", target)
        or not re.search(r"[\u3400-\u9fffA-Za-z]", target)
    ):
        return ""
    # A station name may contain an activity. An actual predicate, a second
    # displacement or a new goal must remain available to ordinary parsing.
    hits = [h for h in lexicon.match(tail) if h["primary"]]
    if any(i >= match.start(1) for i, _, _ in predicates(tail, hits)):
        return ""
    return target


def _body(action, text, verb):
    # A reciprocating hand stroke changes the working state. Classify it
    # before the assembler can link a later placement across the work.
    if verb in ("往返", "来回", "往复", "反复") and not re.search(BODY, text):
        from .strokes import _EDGE, _direction
        if (edge := _EDGE.search(text)) and (stroke := _direction(text)):
            return _set(action, "Z", edge[0], "Z01", stroke)
    if verb == "俯身":
        verb = "弯腰"
    if verb in ("弯腰", "下蹲", "蹲下", "跪下", "单膝跪下", "双膝跪下", "坐下"):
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
        if verb == "后退":
            action["method"] = "向后"
        if direction := re.search(r"(?:往|向|朝)(?:左|右|前|后|内|外)(?:侧|方)?", text):
            action["method"] = direction[0]
        if distance:
            action["quantity"] = number(distance[1]) / (
                100 if distance[2].lower() in ("cm", "厘米") else 1
            )
        else:
            review(action, "需要实际行走米数")
        dest = re.search(r"(?:走向|走到|走回|至|前往|返回|回到|抵达|到达|到)(.+)", text)
        if dest:
            action["target"] = dest[1]
    return action


# With an explicit fronted patient, 拿 + 到/至 governs a destination.
# A locative complement alone is also sufficient for a move, but only
# the prior custody state may then supply the omitted patient.
CARRY = re.compile(
    r"(?:(?:将|把)[^从由，,。；;！？\n]{1,32}?|"
    r"(?=拿[到至](?:[眼胸面身腹]前|头顶|身侧)(?:$|[，,。；;！？\n])))"
    r"(?P<verb>拿[到至])(?=[^的了，,。；;！？\n])"
)


def _classify(action, text, lex, config):
    from .physical import infer
    from .control_evidence import location_only, refine_control

    from .semantic_facts import batch_offset
    text = text[batch_offset(text):]
    stroke = re.sub(r"按(?:一次|1次)(?=.{1,16}(?:键|按钮|开关)$)", "按下", text)
    if refine_control(action, stroke):
        return action
    pick_re, place_re, tool_re = lex
    # Normalize only the parser view. Evidence and the ledger keep the actual verb.
    carry = CARRY.search(text)
    if carry:
        i = carry.start("verb")
        clean = _clean(text[:i] + "移" + text[i + 1:])
    else:
        clean = _clean(text)
    # A bare 至/到 can introduce a destination after a complete pick.
    if pick_re.search(clean) and not place_re.search(clean):
        clean = re.sub(
            r"(?<=[零件盘环箱子物栓壳体套盖板器圈])(?:至|到)(?=检查位|检查台|目视范围|检测区|检查区|工作台|夹具|工装)",
            "移至",
            clean,
        )
    if text.startswith(("读一次", "读1次")) and clean.startswith("读"):
        clean = "读取"+clean[1:]
    clean = re.sub(r"^(?:已(?:经)?持有的?)", "手持", clean)
    if re.search("定位|停在|停到|停放在|停靠在|暂放|暂搁|摆正|放稳|落稳|放好|摆好",clean):
        from .custody import positioned
        clean=positioned(clean,pick_re.search(clean))
    tool = tool_re.search(clean)
    from .roles import first_predicate, fronted_patient

    pick, place = first_predicate(pick_re, clean), first_predicate(place_re, clean)
    check = first_predicate(CHECK, clean)
    held = re.search(
        r"(?:已(?:经)?|手中|手里|手上|手|^(?=握住|持有|握着))(?:正)?(?:拿着|抓着|握有|拿好|持有|持|握着|拿到|握住|拿在手中)(?:的)?",
        clean,
    )
    if re.search(WAIT, clean):
        return _set(action, "PROC", text, "L05")
    if (pick and held and pick.end() <= held.start()
            and held[0]=="手持" and not clean[held.end():].startswith("的")
            and re.match(r"^(?:式)?[\w-]{0,8}(?:器|仪|枪|扳手|工具|夹钳|笔|表|机|刀|钻|灯)", clean[held.end():])):
        # In an instrument name, 手持式 describes the tool, not its custody.
        held=None
    if pick and not held and (not place or pick.start() < place.start()):
        origin = re.search(
            r"(?:从|由|在)(.+?)(?:里|内|上|中)?(?:伸手|伸出手)?$", clean[: pick.start()]
        )
        picked = clean[pick.end() : place.start() if place else None]
        if pick[0] == "拿" and picked.startswith("到"):
            picked = picked[1:]
        obj = _noun(picked)
        if not obj and (
            patient := re.search(r"(?:将|把)(.+)$", text[: text.find(pick[0])])
        ):
            # A fronted patient and its source can precede the same
            # pickup. Keep the source out of the name carried into later steps.
            front = patient[1]
            if origin and (split := re.fullmatch(r"([\w-]{1,18}?)(?:从|由)([\w-]{1,18})",front)):
                front = split[1]
            obj = _noun(front)
        if not obj:
            obj = fronted_patient(clean[:pick.start()])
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
        from .scope import inspection_parts

        inspected, attribute = inspection_parts(clean[check.end():])
        _set(
            action,
            "VA",
            "读取" if "读" in check[0] else "目视检查",
            "V01",
            "独立视力控制",
            object=_noun(inspected),
            method=attribute,
        )
        if check[0] == "确认":
            review(action, "需核实判断方法及是否有独立视觉目标")
        if "读" in check[0]:
            chars = re.search(r"[a-zA-Z0-9]{1,}", action["object"])
            if chars:
                action["quantity"] = math.ceil(len(chars[0]) / 3)
        return action
    if place:
        before = clean[: place.start()]
        obj = _object_before(before, held)
        if origin := re.fullmatch(r"(.+?)(?:从|由)(.+)", obj):
            obj, action["origin"] = _noun(origin[1]), _noun(origin[2])
        verb, target = place[0], _noun(clean[place.end() :])
        if not obj and not before.endswith(("把", "将")):
            # In verb-first clauses the direct object precedes 到/至/于.
            complement = re.match(r"(.+?)(到|至|于|在)(.+)", target)
            if complement and place[0] in ("放置", "摆放", "靠放"):
                obj, target = _noun(complement[1]), _noun(complement[3])
                verb += complement[2]
        _set(action, "P", verb, "P01", object=obj, target=target)
        if not held and re.match(r"^(?:预?对准|对齐|对正|瞄准)", obj):
            action.update(method=obj, object="")
        if held:
            action["method"] = "已持有"
        if tool:
            action["tool"] = tool[0]
        return action
    if adjust := re.search(REPOSITION, clean):
        movement = _positioning(action, clean, text, adjust, held, config)
        if movement:
            return movement
    physical = infer(text, allow_reference=True)
    if held and not physical:
        from .strokes import independent, _EDGE, _direction
        trailing=clean[held.end():]
        if independent(text):
            # The first edge can be part of a tool name, e.g. 刷 in a
            # brush followed later by the working predicate itself.
            edge = next((m for m in reversed(list(_EDGE.finditer(trailing)))
                         if not re.match("工具|台|机|枪|器|盘|刷|锤|手|刀|头|夹具",trailing[m.end():])),None)
            if edge:
                obj=_noun(trailing[edge.end():]).strip(" ，")
                obj="" if re.fullmatch("了|过|着|完|一下|一次",obj) else obj
                return _set(action,"Z",edge[0],"Z01",_direction(text),tool=tool[0] if tool else "",
                            object=obj)
        return _set(action, "", "已持有", "P01", object=_noun(trailing))
    pressure = re.search(PRESS, clean)
    if pressure and re.search(CONTROL, clean) and not location_only(clean, CONTROL):
        if re.search(
            r"标记为|标识为|可按|能按|应当|应该|要求按|按下前|按下之前|按下时才|指示.*亮|提示.*按下",
            text,
        ):
            review(action, "只有说明或条件，无法确认实际启动")
            return _set(action, "", text, "N01")
        control_object = re.sub(
            r"^(?:并|再|后|和)?(?:松开|释放)", "", _noun(clean[pressure.end() :])
        )
        control_object = re.sub(r"(?:并|再|后|和)?(?:松开|释放)$", "", control_object)
        composite = contains(text, config["B01"]["组合信号"])
        subtype = (
            "组合"
            if composite
            else "单一"
            if contains(text, config["B01"]["直接信号"])
            else None
        )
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
        if re.search(
            r"固定(?:式)?(?:扫码器|读码器|扫描仪|扫码设备).{0,6}(?:自动|完成|扫描|扫码)",
            text,
        ):
            return _set(action, "PROC", text, "L05")
        if re.search(SCAN, clean):
            return _set(action, "", text, "L01")
    from .roles import nominal_context

    # A word ending in 手 may be part of the instrument and overlap 手拧.
    tool_end = (
        tool.end() if tool and re.search("使用|用|借助", clean[: tool.start()]) else 0
    )
    execute = next(
        (
            m
            for m in re.compile(Z).finditer(clean, tool_end)
            if not nominal_context(clean, *m.span())
        ),
        None,
    )
    if physical and not execute:
        family = physical["family"]
        action["assumptions"].append(physical["reason"])
        _set(
            action,
            family,
            physical["verb"],
            family + "01",
            object=physical["object"],
            origin=physical["origin"],
            target=physical["target"],
        )
        if family == "P":
            action["method"] = "" if action["target"] else action["verb"]
            if held:
                action["method"] += "已持有"
        if family != "Z":
            return action
        if contains(text, config["检索"].get("L02", [])):
            action["ruleHints"].append("L02")
        if "并" in action["verb"]:
            action["ruleHints"].append("N02")
            action["assumptions"].append(
                "多个动词指向同一对象，暂按同一目的，请核实是否需拆分"
            )
    if execute or physical:
        # Number of occurrences alone does not determine a newly inferred cycle.
        single = r"单向|单次|一个动作|单一动作|单转|一下|锤击|敲击|敲打"
        if execute:
            single += r"|一次|(?<![0-9])1次"
        subtype = "一个动作" if re.search(single, text) else None
        types = [name for name, words in config["Z01"].items() if contains(text, words)]
        if len(types) > 1:
            review(action, "Z01 多个执行类型冲突，请拆分并核实移回、固定和循环")
            subtype = None
        elif types:
            subtype = types[0]
        if execute:
            _set(
                action,
                "Z",
                execute[0],
                "Z01",
                subtype,
                object=_noun(clean[execute.end() :]),
            )
        elif subtype:
            action["parameters"]["类型"] = subtype
        action["tool"] = tool[0] if tool and tool[0] not in action["object"] else ""
        if execute and re.search("书写|写下|写入", text):
            chars = re.search(r"[A-Za-z0-9]+", clean[execute.end() :])
            action["ruleHints"].append("Z02")
            action["parameters"]["类型"] = "动作次序"
            stated = re.fullmatch(rf"({NUM})(?:个|位)?(?:字符|字母|数字|汉字)", clean[execute.end():])
            if stated:
                length = number(stated[1])
                if length > 0 and int(length) == length:
                    action.update(quantity=length, frequency=2)
                else:
                    review(action, "字符数量必须为正整数")
            elif chars:
                action.update(quantity=len(chars[0]), frequency=2)
            else:
                review(action, "请确认逐字书写的字符数")
        return action
    # Bind lexical hints to real argument spans before proposing any family.
    # ZEN still determines the admissible codes. Never turn a modifier into
    # physical evidence, or an inferred operation into a confirmed fact.
    if candidate := _dictionary_action(action, text):
        return candidate
    if re.search("撑开|整理.*袋|扶持|拆袋|剥离", clean):
        # A soft L02 ambiguity. Defer the family decision until coordinated
        # roles are known. Without an independent purpose it remains blocked.
        action["assumptions"].append("核实是否独立拆袋或辅助扶持，不能依帧数确定次数")
        return _set(action, "", text, "L02")
    return _set(action, "", text, "L03")


def _dictionary_action(action, text):
    from .roles import parse_clause

    hits = {h["start"]: h for h in bps.scan(text) if h["primary"] and h["kind"] == "verb"}
    if not hits:
        return None
    for event in parse_clause(text, action["hand"]):
        h = hits.get(event["position"])
        if not h or not event["originalVerb"]:
            continue
        concept = event["actionConcept"]
        if concept in ("hold", "release", "transfer", "repeat", "process"):
            continue
        choice = h["preferred"]
        if choice not in ("A", "B", "P", "Z", "K", "VA", "H"):
            continue
        verb, obj = event["originalVerb"], event["object"]
        if not h["supplied"]:
            if concept in ("force", "deform", "tool"):
                # A single observed use does not establish a whole tool cycle.
                choice = "Z"
            elif concept == "control" and re.search(CONTROL, text):
                choice = "B"
            elif concept == "inspect":
                choice = "VA"
        if choice == "H":
            continue
        if choice == "K":
            return _body(action, text, verb)
        action["assumptions"].append(
            f"「{h['word']}」{h['source']}，按{choice}候选，核实对象和操作目的"
        )
        return _set(action, choice, verb, "V01" if choice == "VA" else choice + "01",
                    "独立视力控制" if choice == "VA" else None, object=obj,
                    origin=event["sourceLocation"], target=event["targetLocation"],
                    tool=event["tool"])
    return None


def _with_evidence(action, text):
    from .scope import execution_scope, state

    evidence_text = execution_scope(_MISSING_FIELD.sub("", text))
    if _NEG.search(evidence_text):
        action["evidence"] = "negated"
        review(action, "原文否定该动作")
    elif _UNCERTAIN.search(evidence_text) or state(evidence_text)=="不确定":
        action["evidence"] = "uncertain"
        review(action, "动作或必要条件存在不确定描述")
    if action["evidence"] != "explicit":
        action["ruleHints"].append("N01")
    if action["actionFamily"] == "B":
        text = re.sub(
            r"(?:每次|后续|按键|按压|按钮)?(?:实际)?行程(?:为|约)?[\d.]+(?:厘米|毫米|cm|mm)",
            "",
            text,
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
    a["assumptions"] = list(dict.fromkeys([*a["assumptions"], *b["assumptions"]]))
    a["hand"] = a["hand"] or b["hand"]


def _compatible(a, b):
    if (
        a["actor"]
        and b["actor"]
        and ("机器人" in (a["actor"], b["actor"]))
        and a["actor"] != b["actor"]
    ):
        return False
    return (
        not a["hand"]
        or not b["hand"]
        or a["hand"] == b["hand"]
        or "双手" in (a["hand"], b["hand"])
    )


def _same_object(held, action):
    """Only resolve an abbreviated reference toward a specific antecedent."""
    prior, current = held["object"], action["object"]
    if not _compatible(held, action):
        return False
    from .sequence import refers

    if refers(current) and prior:
        action["assumptions"].append("按连续控制及手别暂将指代理解为" + prior)
        action["object"] = prior
        return True
    if not current or current == prior:
        return True
    head = re.sub(r"^(?:这个|那个|同一|该|此)", "", current)
    if (
        len(head) >= 2
        and prior.endswith(head)
        and (not held["target"] or held["hand"] == action["hand"] or current != head)
    ):
        action["assumptions"].append(
            f"按连续操作将「{current}」理解为前文的「{prior}」，请确认同一对象"
        )
        return True
    return False


_REORIENT = re.compile(
    r"翻转|翻面|调头|掉头|翻过来|翻回|翻开|转过|旋转|转动|调整(?:方向|姿态|角度)|重新定位"
)


def _independent(action):
    return any(_NEW_GOAL.search(fragment) or _REORIENT.search(fragment)
               for _, fragment in action["fragments"])


def _alignment(held, action):
    """A01 includes final alignment only if it still serves the same goal."""
    if (
        held["actionFamily"] not in ("A", "P")
        or not held["object"]
        or action["quantity"] is not None
        or action["frequency"] is not None
        or _independent(action)
        or action["issue"]
        or action["suggestions"]
    ):
        return False
    if not held["target"]:
        # An immediate fine adjustment of the same orientation can complete
        # an existing alignment even when no new destination was specified.
        if (
            held["actionFamily"] != "P"
            or not re.fullmatch(REPOSITION, action["verb"])
            or action["target"]
            or action["tool"]
            or held["tool"]
            or held["issue"]
            or held["object"] != action["object"]
            or held["hand"] != action["hand"]
            or held["verb"] != held["method"]
            or held["quantity"] is not None
            or held["frequency"] is not None
            or _independent(held)
        ):
            return False
        from .roles import parse_clause

        senses = list(parse_clause(held["verb"]))
        if not all(s["actionConcept"] == "orient" for s in senses):
            return False
        _merge(held, action)
        held["ruleHints"].append("N02")
        combined = (
            held["verb"]
            + "并"
            + action["verb"]
            + action["method"].replace("已持有", "")
        )
        held.update(verb=combined, method=combined)
        held["assumptions"].append(
            "同手同件且未见新目标，暂将连续调姿计为一次，请核实是否另有独立目的"
        )
        return True
    if not re.fullmatch(REPOSITION, action["verb"]):
        if (
            held["verb"] not in _TRANSFERS
            or action["verb"] in _TRANSFERS
            or action["target"] != held["target"]
            or "已持有" in action["method"]
        ):
            return False
        _merge(held, action)
        held["ruleHints"].append("N02")
        held.update(verb=action["verb"], method=action["method"] or held["method"])
        held["assumptions"].append("将移送和同一目标的最终放置合并，请确认途中没有松手")
        return True
    _merge(held, action)
    held["ruleHints"].append("N02")
    attr = action["method"].replace("已持有", "")
    method = action["verb"] + ("" if attr == action["verb"] else attr)
    held["method"] = "、".join(filter(None, (held["method"], method)))
    held["assumptions"].append(
        "暂将同一对象的连续调整计入原放置，若有独立定位目的请拆分"
    )
    return True


class _Sequence:
    """One station and step group; object continuity never crosses a group boundary."""

    def __init__(self, lex, config):
        self.config = config
        self.lex = lex
        self.rows = []
        self.held = None
        self.grips = {}
        self.tool = None
        self.use_point = ""
        self.posture = None
        self.interrupted = False
        self.simultaneous = False

    def release(self, hand):
        """A release can end control even when omitted from chargeable rows."""

        def applies(active):
            return not hand or not active or hand == active or "双手" in (active, hand)

        if self.held and applies(self.held["hand"]):
            self.held = None
            self.interrupted = True
        if self.tool and applies(self.tool["hand"]):
            self.tool = None
        self.grips = {h: obj for h, obj in self.grips.items() if not applies(h)}

    def _add(self, action):
        if self.rows and self.simultaneous:
            prev = self.rows[-1]
            group = prev["parallelGroup"] or f"{prev['segmentIds'][0]}-{len(self.rows)}"
            prev["parallelGroup"] = action["parallelGroup"] = group
            for row in (prev, action):
                row["assumptions"].append("并行控制待确认，暂不累计工时")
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
        # The observed outcome belongs to the immediately preceding visual
        # decision. Separate measurements, counts and new targets stay separate.
        if (
            self.rows
            and self.rows[-1]["actionFamily"] == "VA"
            and self.rows[-1]["evidence"] == "explicit"
            and _compatible(self.rows[-1], action)
            and not self.simultaneous
            and family in ("", "VA")
            and re.fullmatch(
                r"(?:确认|判定|判断|核实)(?:其|该)?(?:[一-龥]{0,6})?(?:结果|状态|结论)(?:为|是|符合|已)?.*",
                verb,
            )
            and not re.search(COUNT + "|另外|再次|另行|重新", verb)
        ):
            prior = self.rows[-1]
            prior["method"] = verb
            _merge(prior, action, False)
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
        # A return is not evidence of tool use. Defer H01 until work
        # strokes, objects, hands and use points are known for the whole span.
        if (family == "P" and verb in ("放回", "归位") and self.tool
                and _compatible(self.tool, action)):
            if self.interrupted or self.tool.get("method") == "扫码" or self.tool.get("target"):
                self._add(action)
                self.tool = self.held = None
                return
            self.tool = None
        if self.tool and _compatible(self.tool, action) and family!="B" and (
            "L01" in action["ruleHints"]
            or (family == "" and re.search("对准|对齐|定位", verb))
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
                self.use_point = self.use_point or action["object"]
                action["assumptions"].append(
                    "根据连续持有推断使用前述工具，核实工具与实际加工点"
                )
        if family == "Z" and held and not held["target"] and _compatible(held, action):
            from .sequence import refers

            if not action["object"] and not self.grips:
                action["object"] = held["object"]
            elif refers(action["object"]) and not self.grips and not held["tool"]:
                if _same_object(held, action):
                    action["hand"] = action["hand"] or held["hand"]
                    action["linkBasis"] = "根据同手连续持有承接操作对象"
        if family == "A" and "A01" in action["ruleHints"]:
            self.grips.pop(action["hand"], None)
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
            self.use_point = ""
            self.tool = (
                action
                if action["tool"] and action["tool"] in action["object"]
                else None
            )
            if not action["object"]:
                review(action, "取物对象不明确")
            if (
                action["verb"] in ("放下", "放回")
                and action["tool"]
                and not action["target"]
            ):
                review(action, "工具的使用和放回过程需要核实")
        elif verb == "已持有":
            # Holding is a state. Do not treat the other hand's next operation
            # as a pair of separately charged high-control actions.
            self.simultaneous = False
            if (
                held
                and held["actionFamily"] == "A"
                and _same_object(held, action)
                and not held["target"]
            ):
                _merge(held, action)
                return
            self.grips[action["hand"]] = dict(action,priorRowCount=len(self.rows))
            if held and _compatible(held, action):
                self.held = None
                self.interrupted = True
            return
        elif family == "P":
            grip = self.grips.get(action["hand"])
            if not grip and len(self.grips) == 1:
                grip = next(iter(self.grips.values()))
            # A direct pickup + omitted-patient destination within one
            # sentence binds to that pickup. An unrelated hand still holding
            # an earlier part is not evidence for a change of patient.
            direct = (held and self.rows and self.rows[-1] is held
                      and held["actionFamily"]=="A" and held["object"] and not held["target"]
                      and not held["issue"] and not action["object"] and action["target"]
                      and not action["origin"] and not action["tool"]
                      and not self.interrupted and not self.simultaneous
                      and held["segmentIds"][-1]==action["segmentIds"][0]
                      and not _independent(action) and _compatible(held,action))
            if direct:
                grip = None
            elif (
                not action["hand"]
                and not action["object"]
                and len(self.grips) + int(held is not None) > 1
            ):
                review(action, "多件持物同时存在，请明确指代对象和手别")
                grip = held = None
            if grip and _same_object(grip, action):
                held = self.grips.pop(grip["hand"])
                self.interrupted = True
            if held and _same_object(held, action):
                if held["hand"] and action["hand"] and held["hand"] != action["hand"]:
                    # A hand joins or withdraws while the same object is under control.
                    # Keep the observation for review, never infer a second independent placement.
                    if not action["object"] and not re.search(
                        "将其|把它|该件", action["sourceText"]
                    ):
                        review(action, "手别改变且对象指代不明，请核实是否换手或另取")
                        self.interrupted = True
                if (
                    self.rows
                    and self.rows[-1] is held
                    and not self.simultaneous
                    and _alignment(held, action)
                ):
                    return
                if (
                    not self.interrupted
                    and not held["target"]
                    and "已持有" not in action["method"]
                    and not self.simultaneous
                    and not _independent(action)
                    and not _independent(held)
                    and not action["suggestions"]
                    and (not action["origin"] or action["origin"] == held["origin"])
                ):
                    from .distribution import distribute

                    if not distribute(held, action):
                        self.interrupted = True
                        self._add(action)
                        return
                    if re.fullmatch(REPOSITION, verb):
                        held["method"] = verb + (
                            "" if action["method"] == verb else action["method"]
                        )
                        held["assumptions"].append(
                            "调整暂列取物后的随行动作，请确认目标和独立目的"
                        )
                    else:
                        held.update(
                            verb=verb,
                            target=action["target"],
                            method=action["method"] or held["method"],
                        )
                    _merge(held, action)
                    return
                action["object"] = held["object"] or action["object"]
                action["hand"] = action["hand"] or held["hand"]
                if held["verb"] == "交接":
                    action["method"] = "、".join(
                        filter(None, ("已持有", action["method"]))
                    )
                    action["linkBasis"] = "原文明确交接至" + held["hand"]
                    action["assumptions"].append("依据交接承接对象，核实是否为独立放置")
                elif held["verb"] == "已持有":
                    action["method"] = "、".join(
                        filter(None, ("已持有", action["method"]))
                    )
                    # Keep the move at its own time if the grip predates
                    # another activity. Its earlier evidence stays in the ledger.
                    if held.get("priorRowCount", 0)==len(self.rows):
                        _merge(held, action, False)
                        action.update(
                            segmentIds=held["segmentIds"],
                            sourceText=held["sourceText"],
                            fragments=held["fragments"],
                        )
                    else:
                        action["heldConfirmed"]=True
                        action["linkBasis"]="此前持物经独立动作后继续移放，按实际移放顺序列出"
                        action["assumptions"].append("依据前序同手持物，核实期间没有释放或换件")
                elif held["target"] and "已持有" not in action["method"]:
                    action["assumptions"].append(
                        "P01 假设上次放置后仍控制该对象，请核实是否已松手或重新取物"
                    )
            elif "已持有" not in action["method"]:
                if action["object"] or action["tool"]:
                    action["assumptions"].append(
                        "P01 假设操作前已持有对象，请确认是否应与前序拿取合并"
                    )
            from .sequence import refers

            if refers(action["object"]):
                review(action, "指代对象未能核实")
            self.held = action
            self.interrupted = True
        elif family == "VA":
            if held and held["actionFamily"] == "A":
                held["ruleHints"].append("P01")
            self.interrupted = True
            if held and not action["object"] and not self.grips and _compatible(held, action):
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
                and re.search(
                    r"对准|对正|对齐|预对准|目视引导|扶住|移动到|移动至|移向|伸手|移离",
                    verb,
                )
                and (
                    not re.search(r"将|把", verb)
                    or held["object"] in verb
                    or re.search("将其|把它", verb)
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

    def parse(self, segment, window):
        from .cycle_note import condition as cycle_condition
        hand = segment.get("hand", "")
        # A whole segment includes future clauses. A later 一边 must
        # never retroactively mark an earlier pickup as simultaneous.
        pending_side = bool(self.rows and self.rows[-1]["fragments"][-1][0] != segment["id"]
                            and "一边" in self.rows[-1]["sourceText"])
        for clause in _clauses(window):
            prior_side = pending_side
            pending_side = clause.startswith("一边") and not prior_side and clause.count("一边") == 1
            if self.rows and cycle_condition(clause) and self.rows[-1]["actionFamily"] != "B":
                # Leave the constraint addressable until tool/use separation.
                self._add(_new(segment, clause, hand))
                continue
            if self.rows and _ARRIVAL.fullmatch(clause):
                lead = self.rows[-1]
                sid, part = lead["fragments"][-1]
                if (
                    sid == segment["id"]
                    and lead["actionFamily"] == "K"
                    and lead["verb"] == "行走"
                    and lead["evidence"] == "explicit"
                    and not lead["target"]
                    and not lead["parallelGroup"]
                    and re.search(re.escape(part) + r"\s*[,，]\s*" + re.escape(clause), window)
                    and (target := walk_endpoint(part, clause))
                ):
                    lead["target"] = target
                    _merge(lead, _new(segment, clause, ""), False)
                    continue
            if (
                self.rows
                and self.rows[-1]["actionFamily"] == "B"
                and not re.search(r"检查|观察|确认是否|核对|起身|独立|另[一外]|取出|拿起|更换|换手|重新拿|放[到入]|走到|目检|目视|每次[都需]*(?:右|左)手操作",clause)
                and re.match(
                    "^(?:每次(?:仅|只|均|都)?|后续(?:每次)?|按键行程|实际行程|行程)",
                    clause,
                )
            ):
                _merge(self.rows[-1], _new(segment, clause, hand), False)
                continue
            from .actuation import simultaneous_selection
            if (
                clause.startswith(("一边", "另一边", "同时"))
                and not JOINT_MASS.match(clause)
                and self.rows
                and not simultaneous_selection(self.rows[-1]["fragments"][-1][1], clause)
                and (
                    not clause.startswith("一边")
                    or prior_side
                )
            ) or (
                self.rows
                and self.rows[-1]["fragments"][-1][0] == segment["id"]
                and len(self.rows[-1]["fragments"]) == 1
                and re.search(
                    r"(?:右手|左手)(?:持|握|扶)", self.rows[-1]["fragments"][-1][1]
                )
                and re.search(HAND, clause)
            ):
                self.simultaneous = True
            text = re.sub(
                r"^(?:一边|另一边|然后|之后|紧接着|接着|最后|随后|同时|同步|再(?!次)|并且|并|后(?!退|续|来|面|方|侧|端|部|段|门|排|轴|板|盖|轮)|接下来|先(?!前)|其后|而是|但是?|却|继而|随即)+",
                "",
                clause,
            ).strip()
            if JOINT_MASS.match(clause):
                text = clause
            if not text:
                continue
            if self.rows and _MISSING_FIELD.fullmatch(text):
                _merge(self.rows[-1], _new(segment, text, hand), False)
                continue
            from .composition import handover, refine
            from .distribution import amend_quantity

            if amend_quantity(self, segment, text, hand):
                continue
            if handover(self, segment, text):
                hand = re.search(HAND, text)[0]
                continue
            hand_match = re.search(HAND, text)
            if hand_match:
                hand = hand_match[0].replace("两手", "双手")
            if self.held and re.fullmatch(
                r"(?:仍然?|一直|始终|保持|继续)?(?:拿在|握在|持在|捏在|提在|留在|夹在)(?:[左右双]?手)(?:中|里|上)(?:不放|不动|的状态)?", text
            ) and not self.interrupted and not self.simultaneous and _compatible(self.held, _new(segment,text,hand)):
                _merge(self.held,_new(segment,text,hand),False)
                self.held["linkBasis"]="原文补充持有状态，不产生新的拿取动作"
                continue
            if re.fullmatch(rf"(?:{ACTOR}|{HAND}|同时|伸手|继续)+", text):
                if hand_match and self.rows and "同时" in clause:
                    self.simultaneous = True
                continue
            if (
                self.rows
                and _META.match(text)
                and not re.search(
                    r"按下|拿取|取出|行走|装入|插入|放入|检查|扫码|转动|旋转|踩下", text
                )
            ):
                apply_facts(self.rows[-1], text)
                _merge(self.rows[-1], _new(segment, text, hand), False)
                continue
            from .posture import consume_posture
            text = consume_posture(self, segment, text)
            if not text:
                continue
            if re.fullmatch(r"(?:伸手|伸出手|移动|抬手|伸出左手|伸出右手)", text):
                continue
            if re.fullmatch(rf"(?:{HAND})?(?:{RELEASE})", text):
                if self.held:
                    _merge(self.held, _new(segment, text, hand), False)
                self.release(hand)
                continue
            from .intent import intent, apply_intent

            if parsed := intent(text):
                action = _new(segment, text, hand)
                if parsed[0] == "body":
                    if "count" in parsed[1].groupdict():
                        _set(action, "K", parsed[1]["verb"], "K01", WALK)
                        count = number(parsed[1]["count"])
                        action.update(
                            verb=parsed[1]["verb"],
                            method=parsed[1]["count"] + "级台阶",
                            quantity=count,
                        )
                        if count <= 0 or int(count) != count:
                            review(action, "请核实实际台阶级数")
                    else:
                        _body(action, text, parsed[1]["verb"])
                        action["target"] = parsed[1]["site"]
                else:
                    apply_intent(action, parsed)
                self._accept(_with_evidence(action, text))
                continue
            from .scope import mask_labels
            observed = mask_labels(text)
            body = re.search(BODY, observed)
            if body and not re.search(WAIT, observed):
                following = re.search(
                    rf"(?:{PICK}|{PLACE}|{CHECK}|{PRESS}|{SCAN}|{Z}|{WAIT}|{BODY})",
                    text[body.end() :],
                )
                if not following:
                    from .roles import parse_clause

                    extra = next(
                        (
                            r
                            for r in parse_clause(text)
                            if r["position"] >= body.end()
                            and r["originalVerb"]
                            and r["actionConcept"] not in ("unknown", "process")
                        ),
                        None,
                    )
                    if extra:
                        following = re.search(
                            re.escape(extra["originalVerb"]), text[body.end() :]
                        )
                stop = body.end() + following.start() if following else len(text)
                prefix = text[:stop]
                if following and body[0] in (
                    "弯腰",
                    "下蹲",
                    "蹲下",
                    "双膝跪下",
                    "单膝跪下",
                ):
                    stop = body.end()
                    prefix = text[:stop]
                if not re.search(
                    rf"{PICK}|{PLACE}|{CHECK}|{PRESS}", text[: body.start()]
                ):
                    self._accept(
                        _with_evidence(
                            _body(_new(segment, prefix, ""), prefix, body[0]), prefix
                        )
                    )
                    text = text[stop:]
                    if not text:
                        continue
            # Within a single phrase an independent check or operation can
            # interrupt a transfer even in the absence of punctuation.
            for part in _subgoals(text):
                action = _new(segment, part, hand)
                self._accept(
                    _with_evidence(
                        refine(_classify(action, part, self.lex, self.config), part),
                        part,
                    )
                )

    def finish(self):
        linked = {sid for row in self.rows for sid in row["segmentIds"]}
        for grip in self.grips.values():
            grip.pop("priorRowCount",None)
            if linked.isdisjoint(grip["segmentIds"]):
                review(grip, "请确认已持物的后续动作")
                self._add(grip)
        for action in self.rows:
            if (
                action["actionFamily"] == "A"
                and action["tool"]
                and action["tool"] in action["object"]
                and (not action["target"] or action["verb"] == "拿取")
            ):
                action["assumptions"].append("暂按单独取工具，核实有无连续使用和归还")
            if (
                action["actionFamily"] == "P"
                and not action["object"]
                and not action["tool"]
            ):
                review(action, "请确认所放置的对象")
            if not action["actionFamily"] and action["evidence"] == "explicit":
                action["evidence"] = "uncertain"
            action["ruleHints"] = list(dict.fromkeys(action["ruleHints"]))
            action["assumptions"] = list(dict.fromkeys(action["assumptions"]))
        return self.rows


def _subgoals(text):
    from .roles import first_predicate, nominal_context

    from .semantic_facts import batch_offset

    offset = batch_offset(text)
    if offset and offset < len(text):
        for index, part in enumerate(_subgoals(text[offset:])):
            yield (text[:offset] if not index else "") + part
        return
    pickup = first_predicate(PICK, text)
    check = first_predicate(CHECK, text)
    placement = first_predicate(PLACE, text)
    cuts = {0, len(text)}
    if placement or pickup:
        for onset in re.finditer(rf"(?:{JOIN})(?=(?:{REPOSITION}))", text):
            if onset.start() >= (placement or pickup).end():
                cuts.add(onset.end())
    if pickup and check and pickup.end() < check.start():
        cuts.add(check.start())
    if check and placement and check.end() < placement.start():
        cuts.add(placement.start())
    if pickup:
        for onward in re.finditer(
            rf"(?:{SCAN}|对准|按下|拧紧|旋紧|手拧|敲击|扳动|等待)", text
        ):
            if onward.start() > pickup.end() and not nominal_context(
                text, *onward.span()
            ):
                cuts.add(onward.start())
    parts = sorted(cuts)
    for start, end in itertools.pairwise(parts):
        if text[start:end].strip():
            yield text[start:end].strip()


def parse_local(
    segments: list[dict], rules: dict, *, original=None, excluded=()
) -> list[dict]:
    lex = _lexicon(rules)
    rows = []
    current = None
    sequence = None
    visible = {seg["id"]: seg for seg in segments}
    releases = {}
    for e in excluded:
        if e["completion"] == "伴随" and re.search(RELEASE, e["quote"]):
            releases.setdefault(e["segmentId"], []).append(e)
    for raw in original if original is not None else segments:
        key = (raw.get("station", ""), raw.get("groupId", ""))
        if key != current:
            if sequence:
                rows.extend(sequence.finish())
            current = key
            sequence = _Sequence(lex, policy(rules))
        # scope() masks excluded words at their exact original offsets. Replay
        # control boundaries without reviving those words as actions.
        seg = visible.get(raw["id"])
        start = 0
        for event in releases.get(raw["id"], ()):
            if seg and start < event["start"]:
                sequence.parse(seg, seg["text"][start : event["start"]])
            hand = re.search(HAND, event["quote"])
            sequence.release(hand[0] if hand else raw.get("hand", ""))
            start = event["end"]
        if seg:
            sequence.parse(seg, seg["text"][start:])
    if sequence:
        rows.extend(sequence.finish())
    return rows
