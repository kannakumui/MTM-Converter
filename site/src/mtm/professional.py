"""Apply the exception library to observed events. No generated codes here."""

import math
import re
from copy import deepcopy

from .policy import contains, policy
from .semantic_facts import NUM, number, put, review


def evidence_text(action):
    return (
        "，".join(x for _, x in action["fragments"])
        or action.get("quote")
        or action["sourceText"]
    )


_CONTROL_REACH = re.compile(
    r"(?:操作员|工人|操作者|作业员)?(?:将|把|然后|随后|再|接着|又|让|用|再将|先){0,3}(?:[左右]手)?(?:手指|食指|拇指|中指|脚尖|指尖|手|脚|左手|右手)"
    r"(?:从[^，。；]{1,10}(?:移开|离开|抬起)后?)?(?:伸到|伸向|伸至|移到|移动到|挪到|够到|转移到|触到|放在|移至|接近)([^，。；]{1,14})"
)
_CONTROL_NOUN = r"(?:按钮|按键|开关|键|踏板|机构|拨杆|扳机|压钮|脚踏板|按钮开关)"
_RETURN_START = r"(?:(?:每一?次|每一下)?(?:按下|按完|踩下|压下|触动|松开|松力|释放|放开|撤力|卸力|手松开|脚松开)(?:了)?(?:之|以)?后)"
AUTO_RETURN = re.compile(
    rf"(?:{_RETURN_START}|每一?次|每一下)?"
    rf"(?:弹簧(?:让|带动|使)|由弹簧(?:带动|使)?)?(?:{_CONTROL_NOUN}|弹簧)?"
    rf"(?:{_RETURN_START}|每一?次|每一下|按完)?(?:均|都会|都|会|可|能|立即|靠弹簧|由弹簧){{0,3}}"
    r"(?:自动|自行|靠弹簧|由弹簧|(?<=弹簧)负责|(?<=弹簧)带动|(?<=弹簧))"
    r"(?:弹回|复位|回位|回弹|返回|弹起|回到)(?:原位|原来位置|起始位置|初始位置|起点)?"
)


# An explicitly described *operator* push and lift is one return
# sequence per repeat. A device spring returning on its own remains a
# different fact. Share these observations with segmentation and B01.
_MEMBER = r"(?:(?:[左右]手)?(?:手指|指尖|大拇指|拇指|食指|中指|手腕|脚尖|脚掌|脚跟|脚趾|手掌|手|脚)|[左右][手脚])"
_PERIOD = r"(?:每一?(?:回|次|下|个循环|个周期|个行程)|后续(?:每一?次)?|各次)"
_MANUAL_REPEAT = re.compile(
    rf"{_PERIOD}(?:操作|操纵|按压|踩踏|触动)?(?:时|中)?(?:都|均|先|须|需要|必须|还要|要|主动|手动|重新){{0,5}}(?:抬脚|抬手|抬起{_MEMBER}|提起{_MEMBER}|将{_MEMBER}抬起)(?:后|再|并|重新|然后){{1,3}}(?:踩下|按下|踏下|下踩|按压|下压)|"
    rf"(?:(?:用|由|以)?{_MEMBER}(?:在)?{_PERIOD}|{_PERIOD}(?:操作|操纵|按压|踩踏|触动)?(?:时|中)?(?:用|由|以)?(?:{_MEMBER})?)"
    r"(?:必须|需要|都|均|须|需|要|先|主动|亲自|自己|自行|再|向下|往下|手动|用力|明显|完全|只){0,6}"
    r"(?:按下|踏下|压下|下压|点按|扣下|踩下|下踩|向下按|按|压|踏|踩|落下|下按|拨下)(?:去|一次|一下)?"
    r"(?:再|又|并且|随后|并|后|然后|还要|和|与|接着|还需|到位后|都|马上|立即|随即|要|得|仍需|主动|自行|向上|往上|重新|必须|需要|手动|松开|而后|紧接着){1,5}"
    rf"(?:(?:把|将)?{_MEMBER})?(?:抬起|抬回|提起|提回|松开|抬脚|提脚|抬手|回提|抬高|移回|返回|上抬|回到|抬离|复位)(?:来|去|到)?(?:{_MEMBER}|原位|初始位置|原高度|起始位置|起始高度|起点|原处|原来的位置)?"
)
_RETURN_CONDITION = re.compile(
    r"(?:此|该|这只|这个|同一个)?(?:机械|点动|启动|复位|控制|脚踏)?(?:按钮|按键|开关|键|踏板|扳机|拨杆|旋钮|手柄)(?:本身|自身|内|里面|内部)?"
    r"(?:不会(?:自动|自行)(?:回位|回弹|复位|返回)|(?:没有|无|未装|不带|未设置|不设|不具备|没有安装|不含|不自带)(?:自动|回弹|复位|自复位|回位|返回|回程)?(?:弹簧|功能|机构|装置))"
)


def repetition_kind(text, policy_b):
    text = re.sub(r"(?<=按下)[，,](?=(?:并|再|后|和)?松开)", "", text)
    text = re.sub(r"(?<=每次)[，,](?=只按)", "", text)
    parts = text.split("，")
    self_return = any(AUTO_RETURN.fullmatch(q) for q in parts)
    if self_return:
        text = "，".join(q for q in parts if not AUTO_RETURN.fullmatch(q))
    manual_return = any(_MANUAL_REPEAT.fullmatch(q) for q in text.split("，"))
    found = {
        entry["类型"] for entry in policy_b["后续"] if contains(text, entry["触发"])
    }
    if re.search("手轮|曲柄", text) and not re.search("圈|周|转一整转", text):
        found.discard("一个动作")
    if re.search(
        r"(?:[指手]|按下|落下|踩下|压下|松开).{0,18}(?:返回|回到|回至)(?:原位|起点|起始|原高度|初始)",
        text,
    ):
        found.add("动作次序")
    if re.search(
        r"(?:手指|指尖|拇指|食指|手腕|脚尖|右脚|左脚)(?:向下|往下)?(?:按下|踏下|压下|落下|踩下)(?:后|再|又|并|都|就|立即|自行|自然){0,4}(?:弹回|抬起|返回|移回)",
        text,
    ):
        found.add("动作次序")
    if re.search(
        r"(?:手指|指尖|拇指|食指|中指|手腕|脚尖|脚掌|脚)(?:都|要|须|需|必须|主动|需要|又|先|向下|往下){0,5}(?:踩|踏|按|压|下压|下踩)(?:下|一下)?(?:再|并|后|接着)(?:抬|提|松开)",
        text,
    ):
        found.add("动作次序")
    if re.search(
        r"(?:每次|每一下)(?:手指|拇指|手腕|脚尖|脚掌|脚跟|脚)(?:都|要|需|又|再|重新|向上){0,3}(?:抬|提|移|回)(?:起|回|高|至|到)",
        text.replace("，", ""),
    ):
        found.add("动作次序")
    if re.search(
        r"(?:按钮|按键|开关|机构|踏板).{0,8}(?:自动|自行|靠弹簧|由弹簧)(?:回弹|弹回|弹起|复位|回到原位)",
        text,
    ):
        found.add("一个动作")
    if re.search(
        r"(?:每次|后续|每一下)(?:都|要|需|先|必须|主动){0,4}(?:下踩|下压|踩下|按下|压下)(?:再|后|并|然后|接着)(?:主动)?(?:提脚|提起脚|抬脚|抬起|提手|抬手|抬回|移回)",
        text,
    ):
        found.add("动作次序")
    if manual_return:
        found.add("动作次序")
    elif self_return and not found:
        found.add("一个动作")
    return found


# Alternative count notation in work instructions. Only interpret a final
# multiplier on a control operation, never dimensions such as 12×3 mm.
_CONTROL_COUNT = re.compile(
    rf"(?:(?<![每第零一二两三四五六七八九十\d.])({NUM})\s*(?:下|回)|(?<![\d.])×\s*({NUM}))\s*(?=$|[。；;，,（(])"
)


def repeated_control(a, text):
    if a["quantity"] is not None:
        return a["quantity"] > 1
    return any(number(m[1] or m[2]) > 1 for m in _CONTROL_COUNT.finditer(text))


DIRECTION = re.compile(
    r"(?:后续|其余|每次|每一下)?(?:均为|都是|均是|都为|是|全部为|仅为)(?:单向|双向|往复|往返)(?:动作|循环|行程|按压)?"
)


def additional_count(text):
    # "First once, then N repetitions of the same control" supplies
    # two disjoint quantities. Do not treat N as a total or add it twice.
    if "，" in text:
        text = "，".join(
            q
            for q in text.split("，")
            if not DIRECTION.fullmatch(q) and not AUTO_RETURN.fullmatch(q)
        )
    repeated = re.fullmatch(
        rf"(?P<first>[^，。；]{{1,42}}?(?:一次|一下|1次|1下)(?:[\w-]{{0,9}}?(?:按钮|开关|按键|踏板|键|扳机))?)，(?:后续|之后|然后|接下来)?"
        rf"(?:仍|继续|在原位|原地|单向|直接|又|连续){{0,4}}(?:重复|连续)(?:按下|按压|按动|按|踩下|踩|触动|点按|扣动|拨动)"
        rf"(?:这个|该|同一只?|同一个|同一枚)(?P<control>按键|键|按钮|踏板|脚踏板|开关|扳机|控制件)(?P<count>{NUM})(?:次|下)",
        text,
    )
    if repeated and (
        repeated["control"] != "控制件"
        and repeated["control"] not in repeated["first"]
        or re.search(
            r"另|不同|依次|各按|分别|松手|移开|换手|检查|抬起|又按|再按|共计|累计|总计",
            repeated["first"],
        )
    ):
        repeated = None
    return repeated


def split_control(a, config):
    text = evidence_text(a)
    for m in _CONTROL_COUNT.finditer(text):
        if re.search(
            r"(?:每次|每回|每一下|每个循环)(?:，|只|按|踩|仅|下|只需|都|需|用|要|手指|脚|拇指|脚尖|做|为){0,8}$",
            text[: m.start()],
        ):
            continue
        put(a, "quantity", number(m[1] or m[2]))
        if a["object"].endswith(m[0].strip()):
            a["object"] = a["object"].removesuffix(m[0].strip()).strip()
    if re.search("手轮|曲柄", text) and (
        turns := re.search(rf"({NUM})\s*整(?:圈|周|转)", text)
    ):
        put(a, "quantity", number(turns[1]))
    n = a["quantity"]
    repeated = additional_count(text)
    if repeated and n in (None, 1) and not a.get("manualFields") and not a.get("issue"):
        count = number(repeated["count"])
        if count >= 1 and count == int(count):
            n = count + 1
            a["linkBasis"] = "先操作一次，后文明确在同一控制件追加重复次数"
    rule = config["B01"]
    # A repeated noun inside a feedback clause is not a second control.
    # Retain that evidence when choosing the kind of subsequent motion.
    commands = "，".join(
        part
        for part in text.split("，")
        if not (
            AUTO_RETURN.fullmatch(part)
            or _RETURN_CONDITION.fullmatch(part)
            or _CONTROL_REACH.fullmatch(part)
        )
    )
    if repeated:
        commands = repeated["first"]
    if re.search(
        r"(?:分别|依次|不同|各按|各[一二三四\d]+次)|(?:按钮|开关).+(?:按钮|开关)",
        commands,
    ):
        review(a, "控制件或操作条件可能变化，须逐个核实，不能套用同一控制件重复规则")
        return [a]
    if n is None or n == 1:
        if re.search("反复|连续(?!向|朝|往|操作|移动|选位)|多次|重复|数次", text):
            review(a, "B01 缺少明确的总执行次数")
        return [a]
    if n < 1 or n != int(n) or re.search("另(?:外)?再|又按|再按|再重复|，重复", text):
        review(a, "B01 需明确正整数总次数，不能混用追加次数和总次数")
        return [a]
    a.update(quantity=rule["首次数量"], repeatRole="first")
    follow = deepcopy(a)
    follow.update(
        actionFamily="Z",
        repeatRole="following",
        quantity=n - a["quantity"],
        parameters={},
        ruleHints=[*a["ruleHints"], "Z01"],
    )
    kinds = repetition_kind(text, rule)
    if len(kinds) == 1:
        follow["parameters"]["类型"] = next(iter(kinds))
    elif len(kinds) > 1:
        review(follow, "B01 与 Z01 的执行类型证据冲突")
    # Reach and subsequent cycle are separate paths. Z2 uses the hand's actual arc.
    diameter = re.search(rf"直径(?:为|约)?\s*({NUM})\s*(cm|厘米|毫米|mm)", text, re.I)
    if diameter and re.search("手轮|曲柄", text) and re.search("圈|周", text):
        unit = 0.1 if diameter[2].lower() in ("mm", "毫米") else 1
        follow["parameters"]["距离cm"] = math.pi * number(diameter[1]) * unit
    if stroke := re.search(
        rf"(?:每次|后续|按键|按压|按钮)?(?:实际)?行程(?:为|约)?\s*({NUM})\s*(cm|厘米|mm|毫米)",
        text,
        re.I,
    ):
        travel = number(stroke[1]) * (0.1 if stroke[2].lower() in ("mm", "毫米") else 1)
        if "距离cm" in follow["parameters"] and not math.isclose(
            travel, follow["parameters"]["距离cm"]
        ):
            review(follow, "手轮整转距离与给定行程冲突")
        else:
            follow["parameters"]["距离cm"] = travel
    if re.search("按下[，,]?(?:并|后|再|和)?松开", text):
        follow["verb"] = "按下并松开"
    return [a, follow]


def apply_rules(actions, rules):
    config = policy(rules)
    result = []
    for a in actions:
        t = evidence_text(a)
        family = a["actionFamily"]
        if (
            family == "B"
            and re.fullmatch(r"(?:[左右双]手|用手)?按住[^，；。]{1,20}", t)
            and not re.search(
                "启动|开关|按键|按钮|接通|切换|触发|操作|控制|使|松开|秒|次|用力", t
            )
        ):
            review(a, "仅见持续按住，需核实是否实际启动控制件或仅辅助稳定")
        if family == "B":
            result.extend(split_control(a, config))
            continue
        if family == "Z" and not a["object"] and not a["tool"]:
            review(a, "独立执行对象或工具不明，请核实实际操作")
        if family == "Z" and a["parameters"].get("类型") == "固定或松开":
            # For individual fasteners, infer *points* only. No multiplier for
            # material transfers, simultaneous fixtures or explicit cycle counts.
            points = re.search(
                rf"({NUM})\s*(?:颗|枚|个|条|只)\s*(?:[A-Za-z0-9.-]+)?(?:螺钉|螺栓|螺丝|螺母|紧固件|螺帽)",
                t,
            )
            if points and not re.search(
                "同时|同步|一起|成组|多轴|一次性|每批|每组|一并|整组", t
            ):
                n = number(points[1])
                if n > 0 and int(n) == n and a["quantity"] is None:
                    a["quantity"] = int(n)
                    if not re.search("逐个|逐一|分别|依次|每颗|每枚|每个", t):
                        a["assumptions"].append(
                            "按紧固点逐个执行估计次数，需确认是否多轴同步、分次或重复拧紧"
                        )
                    a["assumptions"].append(
                        "按紧固点计算，核实是否需单列后续点间的工具移放"
                    )
                elif n <= 0 or n != int(n):
                    review(a, "紧固点数必须为正整数")
            a["parameters"].pop("距离档", None)
            a["parameters"].pop("距离cm", None)
        if family == "K" and re.search(
            "台阶|梯子|楼梯|铁梯|踏步|木梯|阶梯|直梯|石阶", t
        ):
            heavy = re.search(rf"({NUM})\s*(?:kg|公斤|千克)", t, re.I)
            if (
                re.search("并脚|脚(?:跟上|跟进)?并[齐拢]", t)
                and heavy
                and number(heavy[1]) > 8
                and re.search("难搬|难以搬动|笨重", t)
                and a["quantity"]
            ):
                a["quantity"] *= 2
            elif re.search("并脚|脚(?:跟上|跟进)?并[齐拢]|难搬|难以搬动|笨重", t):
                review(a, "K01 请核实负荷、难搬及逐阶并脚条件")
        if family == "VA":
            # Counts describe independent decisions only when the text
            # explicitly distributes an observation over individual targets.
            distributed = re.search(
                r"(?:逐[个件项张片只一]|依次|先后)(?:目视)?(?:检查|观察|查看|核对|确认)",
                t,
            )
            counts = re.findall(
                rf"(?<![第零一二两三四五六七八九十0-9])({NUM})(?:个|件|张|片|只|副|条|处)",
                a["object"],
            )
            count = number(counts[0]) if len(counts) == 1 else 0
            if re.search("分析|推断|计算|多处", t):
                review(a, "V01 请核实独立视线范围与实际判断次数")
            elif distributed and count > 0 and float(count).is_integer():
                put(a, "quantity", count)
                a["assumptions"].append(
                    "按逐件检查分别判断，核实有无共同视野及重复观察"
                )
            elif distributed:
                review(a, "V01 请核实逐项检查的实际判断次数")
        if family == "A" and re.search("伸手.{0,5}(?:想|试图|尝试)", t):
            review(a, "尚未证实取得对象")
        if (
            family == "A"
            and a["target"]
            and a["verb"] in ("放入", "放至", "装入", "移至")
            and not a["object"]
        ):
            review(a, "A01 缺少明确取物对象")
        result.append(a)
    from .control_evidence import apply_body_distance

    apply_body_distance(result)
    return result
