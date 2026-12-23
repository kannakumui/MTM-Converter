"""Separate unexecuted or ancillary evidence before assembling any coding units."""

from . import patterns as re
from functools import lru_cache

from .process_scope import (
    _NEXT,
    _MACHINE_FOLLOW,
    mechanism_result,
    mechanical,
    passive_wait,
    non_work_context,
)
from .semantic import (
    _MISSING_FIELD,
    _NEG,
    _UNCERTAIN,
    HAND,
    PICK,
    PLACE,
    PRESS,
    CHECK,
    SCAN,
    Z,
)

CONDITION = re.compile(
    r"如果|假如|若(?!干)(?:是|有|要|需)?|一旦|只要|仅当|否则|假设|除非|倘若|当.+(?:时|后)(?:才|再)"
)
PLAN = re.compile(
    r"准备(?!好)|打算|本想|原想|本来要|原本要|原来要|本打算|将要|(?<!按)(?<!照)(?<!根据)计划(?!员|表|单|号|书|卡|科|部|处|看板|组)|(?<!随)即将|意图|拟(?:将|按|取|放)|想要|试图|尝试|预定|差点|正要|欲(?=按|取|放)|待(?=按|取|放)"
)
ONGOING = re.compile(
    r"正在|仍在|尚在|进行中|尚未完成|还没完成|还未完成|未完成|未能完成|做到一半|中途停止"
)
REACH = re.compile(
    r"(?:伸(?:出)?(?:左手|右手|双手|手)|抬手|手伸出|伸向).{0,12}?(?=去按|按(?!钮|键)|去?取|去?拿|去?抓|去?拉|去?触碰|准备|想要|试图|$)"
)
INTENT = re.compile(
    r"(?:伸.{0,5}手|抬手|手伸出|手指).{0,6}(?:去|要|想|试图|欲|准备)(?=按|取|拿|抓|拉|触碰|开)"
)
NEG = re.compile(
    r"(?:^|也|仍|并|均|都|批)不(?:测|读|回移|移回|归还|放回|送回|退回|交还)|未能|未遂|未按|失败|未成功|不成功|没能|没完成|无法完成|没有完成|未执行|禁止(?:操作|执行|将|把)|请勿|没(?:有)?(?:按|碰|拿|抓|取|放|装|走|执行|接触|做|踩|动|操作)|放弃|取消(?:了)?(?:按(?!钮|键)|拿|取|踩|操作)|(?:^|但|却|已|后来|随后|最终|最后|实际|结果)取消(?:了)?(?=$|[。，,；;])|并无(?:按|取)|不曾|未触发|没成功"
)
ANCILLARY = re.compile(
    r"^(?:随后|然后|之后|接着|再)?(?:将|把)?(?:左手|右手|双手|手指|手)?(?:松手|放开手|扶住|扶着|扶握|离开|移开|收回|松开手|伸入|伸向|伸出手|伸手|抬手|保持握持|保持不动)"
)
BOUNDARY = re.compile(
    r"[。！？；;\n]|[，,](?![^（(）)]*[）)])|(?=但(?:是)?|却|随后|然后|同时(?=[左右]手)|并未|并没有|再将|接着)"
)

REASONS = {
    "条件": "条件尚未证实，不能当作实际动作",
    "计划": "只说明意图，未证实完成",
    "否定": "原文否定执行或说明未成功",
    "进行中": "未观察到完整动作，需结合后续片段判断",
    "已观察": "保留已观察到的伸手，无独立操作目的或可用工序依据",
    "伴随": "保留扶持、伸手或离手证据，未证实独立目的，不另计工序",
}


_INSPECTION = re.compile(
    rf"{CHECK}|(?:确认|判断|核实)(?=[^，。；]{{1,15}}?(?:没有|未见|未出现|未发现|未突出|不合格|无缺陷|无异常|无划痕|无毛刺))|目测|看(?:一眼|一下|看)|(?:看|确认|判断|分辨|核实|判定|辨别)(?=[^，；。]{{0,32}}(?:有没有|是不是|是否|有无|能否|对不对|(?P<property>[一-龥])(?:没|不)(?P=property)))|目视(?:核对|观察)?|核对|核验|查验|检视|检验|复查"
)
_DISPUTED = re.compile(r"(?:是否|有无|有没有|能否|未|没|不|无法|失败|异常|合格)")
_QUESTION = re.compile(r"(?:是否|有没有|能否|可否|[吗么]\s*[?？]?$|[?？]\s*$)")
_ATTRIBUTE = re.compile(
    r"(?:还没(?:有)?|还未|尚未|没有|未|没|不)(?:经过?|被)?"
    r"(?:[一-龥]{1,10}?的(?=[一-龥A-Za-z0-9])|(?:加工|检验|检查|安装|装配|使用|处理|完成|启用|包装|涂装|清洗|合格|达标)(?=[一-龥A-Za-z0-9]))"
)
_PROPERTY_SLOT = re.compile(
    rf"(?:{PICK}|{PLACE}|{CHECK}|从|把|将|对|个|件|颗|只|片|枚|块|套|选择|选出|挑出|挑选|捞出|捡起|夹出|取走|使用|用|取出|拿起|打开|取下|撕开|拆开|拆下|摘下|移送|拔下|卸下|卸出|拉出|抱起|移交|转移|搬运|搬起|递上|拿掉|拎下|握住|识别|选用|的是)$"
)
_NEGATED_VERB = re.compile(
    rf"(?:不(?:曾|再|会|能|得)?|未曾|没(?:有)?(?:能)?|无法|禁止|取消(?:了)?)(?:再|进行|去|实际|执行|继续)?"
    rf"(?:{CHECK}|{PICK}|{PLACE}|{PRESS}|{SCAN}|{Z}|安装|检测|取放|操作|执行|加工|做|装|放|检验|拧|走|放置|测量|松手|使用|亮|启动|运行|响应|反应|熄灭)"
)


# Quoted labels qualify the workpiece/control. Quoted instructions
# without a label context still describe actions and must remain visible.
_QUOTED = re.compile(
    r'“[^”]{1,60}”|「[^」]{1,60}」|‘[^’]{1,60}’|"[^"\n]{1,60}"|《[^》]{1,60}》'
)
_INSCRIPTION = re.compile(
    r"(?:印有|印着|印上|标为|写着|写有|写上|标识为|标明|标着|标有|注明|贴着|字样为|内容为|标签是|显示|文字是|显示为|刻着|名为|标记为|字样是|带有|带着|内容是|符号为|标注为|上写的是|上写的|读出|字是|印刷|刻有|写的是|提示|标示|要求|规定|注明为|说明为|为)[：:]?$"
)
_LABELED = re.compile(
    r"^(?:等)?(?:的)?(?:标志|字样|文字|标签|标识|标牌|铭牌|吊牌|标记|字牌|指示|字母|卡片|信号|信息|图标|符号|按键|键|按钮|开关|图案|菜单|选项|指令|几个字|警示牌|纸卡|字|钮|标签纸)"
)


@lru_cache(maxsize=128)
def label_spans(text):
    return tuple(
        m.span()
        for m in _QUOTED.finditer(text)
        if _INSCRIPTION.search(
            text[max(0, m.start() - 10) : m.start()].removesuffix("的")
        )
        or re.search(
            r"(?:读|读出|查看|核对|辨认|观察|看清|识别)[^。，；]{0,10}?(?:窗|屏|显示器|铭牌|标签|卡片|看板|纸|标牌|手册|工单)(?:中|里|上|内|所写|显示){0,2}的?$",
            text[max(0, m.start() - 22) : m.start()],
        )
        or re.search(
            r"(?:触控屏|触摸屏|显示屏|控制屏|操作屏|屏幕|人机界面|操作面板)(?:上|[左右]?[上下]角|中间|下方|侧边)?的?$",
            text[max(0, m.start() - 12) : m.start()],
        )
        or _LABELED.match(text[m.end() : m.end() + 10])
    )


def mask_labels(text):
    spans = label_spans(text)
    if not spans:
        return text
    chars = list(text)
    for start, end in spans:
        chars[start:end] = "＿" * (end - start)
    return "".join(chars)


def attribute_spans(text):
    """未加工的物料 modifies the object. 未拿起灰色的物料 negates the pickup."""
    # Attribute before a patient, including a sentence-initial topic. Limit
    # this to production conditions followed by a distinct asserted predicate.
    initial = re.match(
        r"^(?:尚未|未|没有|未经|没)(?:经|经过)?(?:加工|处理|清洗|装配|开封|涂装|检验|检测|包装|组装|使用|打标|贴标|封口|启用|安装|使用过)(?:过|好|完)?的?",
        text,
    )
    if initial and re.match(
        r".{1,18}?(?:要|需|应|先|再|应当|可以|放[至在进到入]|送到|摆在|装[进入]|拿[起出]|取[出下]|移[到至]|搬到|置于|贴到)",
        text[initial.end() :],
    ):
        yield 0, initial.end()
    for m in _ATTRIBUTE.finditer(text):
        lead = text[max(0, m.start() - 24) : m.start()]
        if (
            _PROPERTY_SLOT.search(lead)
            and not re.search(r"(?:把|将).+$", lead)
            and not re.match(
                r"(?:未|尚未|还未|没|没有)(?:能|曾|实际|去)?(?:取出|拿起|抓起|放到|放入|递给|送到|移至|交给)",
                m[0],
            )
        ):
            yield m.span()


def inspected_predicate(text, start, end):
    """A subordinate property is not another execution or a control change."""
    prefix = text[max(0, start - 48) : start]
    # Before the question marker the observed state can contain action
    # verbs (printed on, attached to, machine delivery). Keep a following
    # command or an intervention by another actor outside this scope.
    local = prefix + text[start : start + 48]
    seen = _INSPECTION.search(local)
    if seen and seen.end() <= len(prefix):
        before = prefix[seen.end() :]
        rest = text[end : end + 36]
        subordinate = (
            re.match(r"^(?:好|上|着|完成|过|了)?的[\w-]", rest)
            or re.search(
                r"(?:自动|自动将|自动把|自行|自行将|自行把)[\w-]{0,12}$", before
            )
            and re.search(r"是否|有无|能否|是不是|有没有|到位|正常", rest)
            or text[start:end] in ("盖上", "套上", "板上", "罩上", "夹上")
            and re.match(
                r"^(?:面|边|贴|刻|印|打|标|写|粘|是否|能否|有没有|有无|的|外侧)", rest
            )
        )
        if subordinate and not re.search(
            r"[，,。；;]|再|然后|先后|随后|接着|但是|另外|接下来|并[把将]|[左右双]手|工人|操作员|另行",
            before,
        ):
            return True
    seen = _INSPECTION.search(prefix)
    if not seen:
        return False
    query = prefix[seen.end() :]
    if re.search(r"[，,。；;\n]|随后|接着|然后|但|却|另外|并将|[左右双]手", query):
        return False
    # A lexicon may match a placement complement starting inside a compound
    # verb (安装到位 -> 装到). Check the complete verb in the question.
    if query and re.match(
        r"(?:安装|组装|预装|拼装|封装|压装|包装|装配|拼接|插接|连接|卡接|收纳|堆放|摆放|放置|安置|装入|移入|插入|固定|对准|对齐)",
        query[-1] + text[start : end + 3],
    ):
        query = query[:-1]
    if re.search(
        r"(?:是否|有无|能否|有没有|可否|是不是)(?:已(?:经)?|都|全部|完全|尚未|未|没有|没|能|被|正常|正确|牢固|按要求|成功)*$",
        query,
    ):
        return True
    return bool(
        re.search(r"(?:未|没|没有|已|已经|无法)$", query)
        and re.match(
            r"(?:到位|到底|成功|完成|好|了|过)?(?:$|[，。；]|[左右双]手|然后|再|随后|并未|没有)",
            text[end:],
        )
    )


def inspection_parts(value):
    """Keep the inspected item separate from its queried or observed property."""
    m = re.search(
        r"是否|有没有|有无|能否|是不是|未发现|没(?:有)?发现|未见|未检出|未检测到|未(?!知)|没有|不合格",
        value,
    )
    if not m or (
        m.start() == 0
        and "的" in value
        and not value.startswith(("是否", "有无", "能否"))
    ):
        return value, ""
    target, attribute = value[: m.start()].rstrip(), value[m.start() :]
    if target.endswith(("（", "(")):
        # Standard sentences may enclose the question in parentheses.
        # Preserve parentheses inside the object, such as part model numbers.
        bracket = "）" if target[-1] == "（" else ")"
        bare = attribute.rstrip("。；，,.!?！？ ")
        if bare.endswith(bracket):
            target, attribute = target[:-1].rstrip(), bare[:-1]
    return target.rstrip("的"), attribute


def implied_continuation(left, right, status):
    """An unasserted pickup's dependent destination shares its modality."""
    return bool(
        status in ("计划", "进行中", "否定")
        and re.search(PICK, left)
        and not re.search(HAND, right)
        and re.match(
            rf"^(?:并且|并|再|然后)?(?:把它|将其|将它|把其)?(?:{PLACE})", right
        )
    )


def execution_scope(text):
    """Separate the operator's assertion from the property being inspected."""
    text = mask_labels(text)
    # The denial applies to release, not to a subsequent, positive operation.
    text = re.sub(
        r"^(?:不|未|没有)(?:放手|松手|放开手|松开手)(?=(?:接着|随后|继续|顺势|再|就|直接|仍)?(?:[旋扳拨转拉推移](?:到|至|入|向)|转动|移至|移动|放到|送到|插入|送入|装入))",
        "",
        text,
    )
    text = re.sub(
        r"(?<=[握抓][稳紧住])不放手?(?=(?:继续|顺势|并|同时|连贯地|直接|向[左右前后]){0,2}(?:旋转|转动|拨动|[旋扳拨转拉推移](?:到|至|入|向)))",
        "",
        text,
    )
    # An ongoing grip can qualify the patient of a completed placement.
    # Do not mask an actual incomplete operation or a stand-alone grip.
    text = re.sub(
        r"(?:正在|尚在|仍在)(?=(?:(?:[左右双]?手[里中上]|掌心|指间)|(?:[左右双]?手[里中上]?)?(?:紧紧|牢牢)?(?:握|拿|抓|捏|抱|托|捧|提|夹|举|端|攥)(?:住|着|持))的[^，。；]{1,20}(?:放|插|移|摆|搁|挂|送|递|装|铺|扔|丢|套|贴|压|按|松开|交给|带到|搬))",
        "已",
        text,
    )
    for start, end in reversed(list(attribute_spans(text))):
        text = text[:start] + "＿" * (end - start) + text[end:]
    seen = _INSPECTION.search(text)
    if not seen:
        return text
    prefix, rest = text[: seen.start()], text[seen.end() :]
    # In a yes/no inspection, the negative is a property of the item.
    if re.search(r"([^，,。；;])(?:没|不)\1", rest) and not re.search(
        "然后|随后|再去|接着|并未", rest
    ):
        return text[: seen.end()]
    if _QUESTION.search(prefix) or re.search(r"(?:了)?[吗么]\s*[?？]?\s*$", rest):
        return text
    # Keep negatives before the predicate. Never swallow another operation.
    if not re.search(
        r"[，,。；;\n]|随后|然后|并(?:未|将|再)|但|接着", rest.rstrip("。；;\n")
    ):
        test = _DISPUTED.search(rest)
        if test and not re.match(
            r"^(?:失败|未完成|没完成|未能进行|未执行|未实施|没有执行|未进行|未成功)",
            rest,
        ):
            return text[: seen.end()] + rest[: test.start()]
    return text


@lru_cache(maxsize=384)
def state(text):
    # Separate "the check was not performed" from "checked that the
    # component does not protrude". Only the former negates the observer.
    if re.fullmatch(
        r"(?:此次|本次|本轮|本项|现场|这项|本工位)?(?:检查|确认|检测|核对|读数|检验|目检|观察|操作|查验|判断|测试)(?:工作|步骤|动作|过程|任务|环节)?(?:仍然|实际|还|也|仍|尚|并)?(?:未|没有|没|未能|还未|尚未)(?:被|实际)?(?:开始|执行|进行|实施|发生|开展|完成|启动|做|做完|作出)(?:过|了)?",
        text.strip(),
    ):
        return "否定"
    text = execution_scope(_MISSING_FIELD.sub("", text))
    if re.search(r"(?:松手|放开|放手|松开|脱手|离手|撒手|释放)$", text) and re.search(
        r"(?:停|摆|搁|移|放|装|塞|送|插|靠|贴|套|举|按|抬|搬)(?:到|入|在|至|于|住|上|进)|定位|抓起|取出|拿起|提起",
        text,
    ):
        from .custody import _RETAIN_END

        head = _RETAIN_END.sub("", text)
        if head and head != text:
            text = head
    if re.search(r"不|无|未|没", text):
        from .qualifiers import kind

        if kind(text) in ("fit", "continuity"):
            return "完成"
    if re.match(
        r"^(?:操作员|操作工|员工|工人|本次|此次|本批|这次|也|均|仍然|实际|全程|并|都|既|再|还|请|[左右双]手)*(?:不再|不必|不要|不需|不|没|未|无须|禁止|严禁|切勿|无需|并未)(?:再|去|将|把|操作|进行)?(?:确认|核对|辨认|核实|判断|观察|查验|读取|识别|读|目检|目视|测试|检查|触|动|碰|接通|断电|通电|开机|关机|拆|装|搬|揭|切|套|烘|刮|擦|执行|做|涂|折|敲|贴|转|走动|剥|撕|拉|推|压|插|点|擦拭|踩|换|夹|捏|伸手|扳|举|挪|抬|搁|用手|加|抱|提|握|看|放|检|测|拿|取|按|移|拨|碰|扫|拧|旋|刷|盖|计时|试机|运行|加工|监视|干预|参与|观察|在场)",
        text,
    ):
        return "否定"
    if re.match(
        r"^(?:工人|操作人员|操作员|操作者|本次|本工位|并|尚|仍|还|再|也|都|均|并非)*(?:未|不|没有?|尚未|无需|无须|不必|不得|不需要|未能)(?:再|实际|进行|单独|独立|再次|继续|作)*(?:确认|核对|校验|辨认|核实|判断|观察|查验|读取|识别|读|目检|目视|检查|做|操作|检验|使用|扫码|接触|启用|拧|启动|测试|执行|走路|离开|分配|扳动|施力)",
        text,
    ):
        return "否定"
    # With a named subject, negated return does not imply a transfer.
    if re.fullmatch(
        r"[\w-]{1,12}(?:不再?|没有|并未|未)(?:交还|放回|归还|送回|退回|送还|退还|拿回)(?:原位|原处|库中|架上|箱中)?",
        text,
    ):
        return "否定"
    if CONDITION.search(text):
        return "条件"
    if ONGOING.search(text):
        return "进行中"
    if (
        NEG.search(text)
        or _NEG.search(text)
        or _NEGATED_VERB.search(text)
        or re.search(
            r"(?:^|[，,。；]|操作员|操作工|左手|右手|双手|本次|实际|最终|仍然|并|还|也|既)没(?!有|问题|异常|缺陷|毛刺|划痕|裂纹)",
            text,
        )
    ):
        return "否定"
    if PLAN.search(text) or INTENT.search(text):
        return "计划"
    if _UNCERTAIN.search(text) or _QUESTION.search(text):
        return "不确定"
    return "完成"


# Bind an elliptical negative result only to the preceding pending goal.  A
# different hand, new object or machine outcome cannot undo a completed action.
_CONTRAST = re.compile(
    r"^(?:[，,\s]|但是?|却|最终|实际上?|结果|并|仍然?|还是|最后|反而)+"
)
_ATTEMPT = re.compile(r"(?:去|要|试)(?=" + PRESS + "|" + PICK + "|" + PLACE + ")")
_FAILURE = re.compile(
    r"(?:(?:没(?:有)?|未)(?:能)?(?:成功|完成|执行|做到|做成)?|取消(?:了)?|放弃(?:了)?|失败|无法(?:完成|执行))"
)
_DENIED = re.compile(r"^(?:没(?:有)?|未)(?:能|成功)?(.+)$")


def retracted(part, tail):
    if not part or not tail or tail[0] in "。；;！？\n":
        return False
    outcome = _CONTRAST.sub("", tail).strip()
    if not outcome or re.search(HAND, outcome):
        return False
    attempt = REACH.search(part) or _ATTEMPT.search(part)
    if attempt and _FAILURE.fullmatch(outcome):
        return True
    denied = _DENIED.match(outcome)
    for pattern in (PRESS, PICK, PLACE):
        if not re.search(pattern, part):
            continue
        # An immediately negated operation without another object describes
        # the same failed attempt. A failed machine start is a separate event.
        if denied:
            negative = denied[1]
            if re.fullmatch(rf"(?:{pattern})(?:到位|到底|成功|完成|成)?", negative):
                return True
            if re.match(pattern, negative) and negative in part:
                return True
        if attempt and re.fullmatch(rf"(?:{pattern})(?:失败|未成功|没成功)", outcome):
            return True
    return False


# Scope a clause before searching for incidental verbs inside names and
# descriptions of the initial condition. Never infer an operation from them.
_BACKGROUND = re.compile(
    r"(?:本次|当前|这次|此|原)?(?:操作|动作|工序|步骤|任务|指令|计划)(?:已|被|已经|已经被|就此|临时|最终|中途)?(?:作废|取消|撤销|中止|放弃)(?:了)?|"
    r"(?:(?:站着|坐着|蹲着|弯着腰|半蹲着|弯腰|坐在.{1,5}上|跪着)的)?(?:操作员|工人|操作者|人员|作业员|双手|左手|右手)?(?:一直|仍然|仍|全程|始终|持续|原地)?(?:站着不动|保持站姿|站立不动|站在原地|保持坐姿|保持握持|保持控制|保持夹持|保持原姿势|维持原姿势)|"
    r"(?:此处|本步骤|这里|本次|全程|期间)(?:并)?(?:不|未|没有)(?:动|操作|触碰|碰|挪动|移动|接触|松开)[^，。；]{1,12}|"
    r"[^，。；]{1,12}(?:已经|原先已|已|早已|本来就)(?:固定|装好|装牢|锁住|放好|固定好|夹好|夹牢|夹紧|固定住|上好|焊好|切好|打好|清洗完毕|安装完毕)(?:了|的)?|"
    r"(?:由)?(?:另一位?|另一个|其他|隔壁|其余|下工位|上一工位|对面)(?:的)?(?:工人|人员|作业员|同事|员工|操作员|操作工|师傅)[^，。；]{1,16}(?:后|之后|期间|时)|"
    r"(?:虎钳|工装|夹具|卡盘|治具|台钳|夹头)(?:已|仍然|还|已经)?(?:夹着|夹持着|压着|固定着|已夹好|夹牢了)[^，。；]{1,12}|"
    r"(?:原地)?(?:等待?|等到).{0,24}(?:完成|结束|停止|停稳|到位|完毕)|"
    r"(?:期间|此时)?(?:人员|操作员|工人)(?:可|可以|允许)(?:离开|离岗|离开工位)|"
    r"(?:手|手指|[左右]手)(?:早就|已|已经|原本)(?:搭在|放在|停在|在).{0,24}(?:上|上面|处)|"
    r"[^，。；]{1,14}(?:已|已经)(?:套好|装好|咬住|夹住|就位|固定好)[^，。；]{0,14}|"
    r"[^，。；]{1,12}是(?:待[^，。；]{1,6}的)?(?:产品|零件|产品零件|工件|控制件|工具)|"
    r"[^，。；]{1,16}(?:挡住|遮住|遮挡)(?:了)?(?:双手|两只手|[左右]手|视线|镜头)|"
    r"(?:画面中)?(?:看不清|未看清|没看清|无法看清|无法辨认|无法判断|看不到|不确定是否|未能确认是否).{0,48}|"
    r"[^，。；]{0,20}(?:被.{1,9}遮(?:了|住了?|挡了?)|处[于在].{1,10}状态|已(?:经)?(?:放稳|放好|压好|夹牢|夹紧|停好|装好|敲好|装妥)|已停机)(?:后|时)?|"
    r"(?:只见|仅见|只看到|只看见|画面只显示|只能看到).{1,15}(?:在动|移动中|晃动|颤动|抖动|移动|晃动着)|"
    r"(?:操作员|操作者|工人|人员|作业员)?(?:只|仅|原地|在[一-龥]{1,12}|停下|不动|站着|站在.{1,8}){0,3}(?:等|等待|等候|待机|等待中|待命)(?:着|结束|机器|设备|完毕|完成)?|"
    r"(?:机器|设备|.{1,12}机)(?:已|已经)?(?:停好|停稳|停止|停机|就绪|停下|关机)(?:后|时)|"
    r"[^，。；]{1,20}(?:已|已经|原本就)(?:拧到位|完全拧好|安装到位|压到位|预紧|插好|放妥|压紧了|对正了|锁紧了)|"
    r"[^，。；]{0,16}(?:一直|仍然?|全程|并)?(?:没有?|不曾|未)(?:松手|放手|脱手|放开|撒手)|"
    r"(?:左手|右手|手指|手|双手)(?:始终|一直|还|仍|已经?|只|仅|保持|仍在)*(?:扶着|支着|托着|辅助扶稳|按住不动)[^，。；]{0,12}|"
    r".{0,16}(?:要等|等待|等候|需等待|需等|等)(?:待)?(?:[零一二两三四五六七八九十半\d.]+(?:分(?:钟)?|秒(?:钟)?|小时|刻钟)|片刻)(?:即可|左右)?|"
    r"[^，。；]{1,10}(?:停机|检修|换线|开工|保养|装配|开机|开线|开工|维修)(?:时|期间|过程中)"
)
_NO_ACTOR = re.compile(
    r"(?:图|画面|镜头|视野|视频|视角|图像)(?:中|里|上|内)?(?:仅有|只有|仅显示|仅可见|只剩|只见|只拍到|只出现)(?!.*(?:操作员|工人|员工|操作者|手臂|人手)).{1,16}|"
    r"(?:(?:[左右双]手|手部?|脚|手指|动作|操作者|操作员)?(?:是否|有没有|有无|究竟|到底|如何|能否|怎么))[^，。；]{0,16}(?:也|还|仍然?|都|并)?(?:看不清楚?|无法判定|看不出来|不能确定|无法确认|无法看清|没法确认|无从判断|不清楚|未知)|"
    r"(?:图|镜头|画面|视频|图像|视野)(?:中|里|上)?(?:仅|只|只能|仅能)(?:看见|看到|显示|拍到|见到)[^，。；]{1,16}|"
    r"(?:[左右双]手|手部|整个动作|操作过程|关键操作|视线|画面|目标物)(?:被|遭|完全|部分|全被|仍被){0,3}(?:挡住|遮住|遮挡|挡着|不可见|看不见|看不清)|"
    r"(?:且|仍|并且|也|还是|因此|所以|目前|暂时|且仍然)?(?:无法|未能|不能|没法|尚不能|难以|不便|很难|没能|未能从中)(?:根据.{0,8})?(?:判断|确认|确定|看清|辨认|辨别|看出|得知|看见)(?:操作者|操作员|工人|设备|机器|[左右双]手|手指|他|她|物体|物料|零件|实际)?(?:是否|有|有没有|哪|为|是|动作|能否|发生|操作|其|究竟|到底).{0,32}|"
    r"(?:画面|光线|视频|图像|视线|镜头|视野|光照)(?:很|特别|太|非常|显示|看起来|显得|比较|有点|完全|仍然)?(?:暗|模糊|不清晰|看不清|被挡住|被挡|被遮住|被遮挡|不清楚|不清|不足|太差|异常|抖动|不可见|模糊不清)"
)
# A static configuration does not acquire a new target merely because a
# location or the name of a control contains a verb. Match a whole clause,
# and keep changes to the configuration (and independent checks) billable.
_SCENE = re.compile(
    r"(?:本次|此时|目前|原本|当时|起初|现在|现场|当前|操作前|动作开始前|开工前|本步开始前)?"
    r"(?:(?:操作员|操作者|操作工|作业员|工人|人|员工)?(?:此时|只是|仅|还|仍然?|一直|始终|保持)?"
    r"(?:(?:双手|两手|手|两只手|手掌|掌心|手背|手指|指尖|[左右]手|[左右]脚|双脚|身体)(?:也|都|此时|仍然?|还|保持|一直|继续|始终|原地){0,3}"
    r"(?:(?:静止|不动|悬空|空闲|维持原状)(?:着|不动)?|(?:停留|停|悬停|悬|搭|靠|扶|托|支|放着|搁着)在[\w-]{1,12}(?:上方|下方|上|旁边?|边上|两边|两侧|前方|下面|上面|外侧|边缘|附近|处|侧)(?:不动)?)|"
    r"(?:在[\w-]{1,12})?(?:站着|坐着|站立|原地|站在原地|静止)(?:不动|等候|等待|未动)|(?:站着|坐着|站立)|(?:静止|不动)|停在[\w-]{1,9}(?:工位|台边|位|台旁|旁|前|侧)|在[\w-]{1,10}(?:前|旁|上|外|内|边)(?:静止|不动))|"
    r"(?:[\w-]{0,8}(?:灯|信号|指示器))(?:仍然?|已经?|原本|本来|一直|持续|保持|刚好|就){0,3}(?:亮着?|亮起|亮了|熄灭|熄了|灭着?|常亮|处于亮灯状态)|"
    r"(?:在)?[\w-]{1,10}(?:已经?|早已|早就|原先就|一直|本来就|事先|仍然?)(?:装|插|安|安放|夹|套|固定|摆|放置|安装|贴|卡|放|锁|挂|接|扣)?(?:在[\w-]{1,12}(?:上|处|里|内|中|旁|下|侧|外|边)|(?:好|上|入|到位)(?=的?状态下))(?:了|的状态下|状态下|时|并被(?:手指|双手|[左右]手)(?:握住|捏住|夹住)?)?|"
    r"(?:[左右]手的?|手里的?|手中的?)?[\w-]{1,10}?(?:器|冲子|冲头|扳手|印章|模具|刀|刷子|工具|印模|钳|量规|锤|锤子|字模)(?:已|已经|早已|事先)(?:在[\w-]{1,8})?(?:就位|定位好?|对好位置|准备就绪)|"
    r"(?:(?:[左右双]手|操作员|操作者|工人|手中|手里)(?:原先|事先|此前)?(?:已经?|仍然?|一直|始终)(?:控制住|握稳|控制着|捏稳|抓稳|握持着?)(?![^，。；]*(?:擦|锉|磨|刷|拧|按下|移动|割|拉断|取出|拿起|压下|画|划|喷|上提|提起|翻|旋|刮|推|交给|锯|敲|紧固|挪|转))[\w-]{1,10}|"
    r"已(?:经)?(?:旋|拧|推|压|卡|插|拧紧)(?:到|至)(?:底|端面|末端|止点|限位|尽头)的[\w-]{1,9}(?:螺丝|螺钉|螺栓|螺母|螺帽|顶杆|调节环|锁环|盖板|工件|零件))|"
    r"[\w-]{1,9}(?:已经?|早已|原本就)(?:拧|旋|压|插|推|转|装)(?:至|到)(?:底|头|尽头|末端|最后|止点|极限|接触[\w-]{1,9})|"
    r"(?:两|多|几|数|\d+)[个片张块只枚件根][\w-]{1,8}(?:互相|相互|已经?|原本)?(?:叠|粘|黏|贴|挤|缠|混|套|连)在一起|"
    r"(?:全程|本次|这里|此处)?(?:只有|仅有|仅为|只是)(?:取放|取物|移放|放置|定位|移位|装入|按压|操纵|检查|移动|调整)(?:的)?(?:动作|过程|步骤))"
)
_SCENE_CHANGE = re.compile(
    r"随后|然后|再将|之后|并将|拿起|取出|走到|把|将|送到|带到|放到|移至|移到|交给|摆到|拿到|装到|插入|拎到|递给|接过|穿过|对准|按下|按动|压下|松开|用力|装入|踩下|抬起|拧紧|推开|移动到|转向|(?:检查|确认|判断|查看|观察|核对)(?!按钮|键|台|位|工位|开关|杆|区|站|屏|窗|面板|灯|表|员|单)|发现|盯着|看到|看见|触发|目视|是否|读出"
)


_UNCLEAR_EVENT = re.compile(
    r"(?:画面|录像|现场|监控|镜头|视频|全程|上|里|中){0,4}"
    r"(?:(?:看不清楚?|看不到|看不出|没看到|无法确认|无法看清|未看清|难以确认|无法辨认)"
    r"(?:[\w-]{0,9}?(?:员|工|工人|人员|操作者|人|手|手指|员工|师傅))?(?:有没有|是否|有无|如何|怎么|能否|是不是)[^，。；]{1,22}|"
    r"(?:未见|未观察到|看不到|没看到|没拍到|未拍到|未看到)[^，。；]{0,15}?(?:动作|人工操作|过程|操作|工序|步骤|工作|行为))"
)
_CHANGE_CLAUSE = re.compile(
    r"然后|接着|再将|而是|又|实际|之后|并且|但是|随后|同时|随即|却|确实|仍然|再按|再取|再拿|只看到|但|转而|只好|改为|于是|从而|现在|后(?:就|又|才|用|按|把|将|拿|取|放|移|走)"
)


def unseen(q):
    if _UNCLEAR_EVENT.fullmatch(q) and not _CHANGE_CLAUSE.search(q):
        return True
    if re.fullmatch(
        r"(?:现场|视频|监控|镜头|图像|画面|录像|片段|内|里|上|中){1,4}"
        r"(?:没有拍到|没拍到|没有录到|看不到|未显示|未记录到|未拍到|没有看到|没有显示)"
        r"(?:拿|取|伸手|按|握|举|移|装入|放|扳|操作|复核|检查|打开|转动|关闭)[^，。；]{0,16}",
        q,
    ) and not re.search(
        "随后|实际|并且|但是|后来|接着|后再|然后|而是|却|之后|只是|同时", q
    ):
        return True
    # A negative observation governs the subordinate predicate, not just
    # the observed employee. A later affirmative clause stays independent.
    return bool(
        re.fullmatch(
            r"(?:本次|此处|现场|全程|监控|录像|视频|画面|片段|镜头|中|里|内|上|也|既|并且|仍然|亦|同样){0,4}(?:没有看到|未见|没有拍到|没拍到|未拍到|未看到|未观察到|没有观察到|看不到|无法看清)(?:工人|人员|操作人员|操作工|操作员|员工|作业员|作业人员|操作者|手|[左右双]手|装配员|装配工|检验工|装配人员|作业工|工作人员|其(?=拿|取|搬|抱|夹|捡|抓|插|压|按|移|拧|动|伸|操|碰|触|转)|他|她)[^，。；]{1,25}",
            q,
        )
        and not _CHANGE_CLAUSE.search(q)
    )


_GUIDANCE = re.compile(
    r"(?:(?:用|靠|在|借助|通过|凭借|配合|依靠)?(?:目视|视线|目光|视觉|眼睛|肉眼|目测)(?:只是|是|仅|仅仅|只|只作|仅作|仅供|仅为|只是为了|只是用于|仅用于|只用于|是为了|只是为|用于|起|一起|仅起|只起)?(?:普通|一般|辅助|对准|对正|定位|插入|放置|装配|动作|移动|随动|随手|简单|常规){0,2}(?:引导|导向|随动|跟随|辅助|引领|辅助定位)(?:作用|之用|而已|下)?|"
    r"(?:只是|仅|属于|全程|只是普通|只做|仅做|进行|只有|提供)?(?:随动|一般|简单|普通)?(?:目视|视觉)(?:动作)?引导(?:作用|而已)?)",
)


# A marker for simultaneous looking is weaker than an explicit visual
# test. Only plain gaze tracking may be left with the placement.
_TRACKING = re.compile(
    r"(?:先|随后|再|然后)?(?:一?边)(?:看着|盯着|瞄着|注视着?|目视着?)"
    r"(?:[左右]侧|[上下]方|前面|前方)?(?P<point>[\w-]{1,10}?)(?:一?边)"
)
_SEPARATE_VIEW = re.compile(
    r"有无|是否|有没有|有没|能否|是不是|颜色|指示|显示|仪表|表盘|亮|标识|信号|异常|数值|故障|灯|刻度|读数|编号|看清|分辨|确认|监视|观察|检|比对|变化"
)
_CONFIRMED = re.compile(
    r"(?:(?:核查|核对|检查|核实|确认|判断|判定)(?:合格|无误|正常|无异常|没有问题|通过|无问题|到位|在位|到达|到点|一致|符合要求|完毕)(?:了)?(?:后|之后|以后))"
    r"(?=(?:才|再|就|便|又|另|立即|随即|然后|从|开始|直接|轻轻|先|[左右]手|[人]工){0,3}(?:触|点|轻触|轻按|拿|取|按|脚踩|踩|把|将|扳|拉|握|推|夹|放|装|转|旋|拧|拔|搬|抓|抽|抬|插|塞|摆|贴|走|从|上料|松开|松手|刷|擦|盖|撕|操作))"
)


def result_boundary(text):
    m = _CONFIRMED.match(text)
    return m.end() if m else 0


def guided_operation(text):
    if (
        (m := _TRACKING.match(text))
        and not _SEPARATE_VIEW.search(m[1])
        and re.match(
            r"(?:顺势|轻轻|慢慢|再|缓慢|直接)?(?:[把将][\w-]{1,10}?)?(?:送|装|放|插|塞|穿|摆|压|推|移|卡|对准|对齐|套|靠|贴|挂)",
            text[m.end() :],
        )
    ):
        return m.end()
    if (m := _GUIDANCE.match(text)) and re.match(
        r"(?:把|将|使|沿|往|向|在|顺手|按|点|轻触|拿|取|举|抬|对正|定位|对准|慢慢|再|轻轻|准确|直接|插|装|送|放|塞|套|压|移|推|卡|贴|引入|穿|挂|摆|滑|拧)",
        text[m.end() :],
    ):
        return m.end()
    return 0


def visual_guidance(text):
    return _GUIDANCE.fullmatch(text) is not None or bool(
        (m := _TRACKING.fullmatch(text)) and not _SEPARATE_VIEW.search(m[1])
    )


def scope(segments):
    from .cycle_note import condition as cycle_condition

    filtered = []
    excluded = []
    machine = None
    for segment_index, seg in enumerate(segments):
        group = (
            seg.get("station", ""),
            seg.get("groupId", "1"),
            seg["id"].split("~")[0],
        )
        raw = seg["text"]
        data = list(raw)
        conditional = False

        def omit(start, end, kind, reason=""):
            if start >= end:
                return
            excluded.append(
                dict(
                    segmentId=seg["id"],
                    start=start,
                    end=end,
                    quote=raw[start:end],
                    completion=kind,
                    negated=kind == "否定",
                    reason=reason or REASONS[kind],
                    ruleIds=["N02", "L02"] if kind == "伴随" else ["N01"],
                    eligible=False,
                )
            )
            data[start:end] = " " * (end - start)

        from .purpose import read as purpose
        frame = purpose(raw.strip(" 。"))
        if frame and frame.goal in ("伴随撤手","过程标注"):
            omit(0,len(raw),"伴随",frame.basis)
            continue
        start = 0
        pieces = []
        for m in BOUNDARY.finditer(mask_labels(raw)):
            if (
                not m.group()
                and raw.startswith("随后", m.start())
                and mechanism_result(raw)
            ):
                # 随后 connects a machine subject to its own predicate.
                continue
            if (
                m.start()
                and m.start() == m.end()
                and re.fullmatch(
                    r"(?:[左右双两]手|工人|操作者|操作员|人|手指|脚|食指|本次|作业员|他|她|两只手|机器|设备)",
                    raw[start : m.start()],
                )
            ):
                continue
            if not m.group() and raw.startswith(("并没有", "并未"), m.start()):
                # Keep a bare subject with its negative predicate. If an
                # earlier action is explicit, the contrast remains a boundary.
                subject = raw[start : m.start()]
                if len(subject) <= 18 and not re.search(
                    rf"{PICK}|{PLACE}|{PRESS}|{CHECK}|{SCAN}|{Z}|走到|松手|抓住|握住|举起|放开|按下|擦拭|翻转|旋转|递过|送入|拧紧|拆开|看过|已完成|做完|放好|检查|接到|启动|组装",
                    subject,
                ):
                    continue
            pieces.append((start, m.start(), m.group()))
            start = m.end()
        pieces.append((start, len(raw), ""))
        previous = ""
        prior_status = ""
        for pos, (x, y, delimiter) in enumerate(pieces):
            part = raw[x:y]
            if not part.strip():
                continue
            prior_machine = machine
            machine = None
            if (
                prior_machine == group
                and (
                    _MACHINE_FOLLOW.fullmatch(part)
                    or re.fullmatch(
                        r"(?:随后|然后|再|接着)?(?:自行|自动)?(?:停止|停稳|停下|停机|复位|回位|结束|完成)(?:后|以后|之后|时)?",
                        part,
                    )
                )
                and not seg.get("hand")
                and not seg.get("boundary")
            ):
                omit(x, y, "伴随", "同一自动过程的后续响应，不另计人工操作")
                excluded[-1]["ruleIds"] = ["L05"]
                machine = group
                continue
            if re.fullmatch(
                r"(?:并|也|这|这次|本次)?(?:不|无须|无需|不用|没有|未)(?:再|另|另行|单独|独立)(?:做|进行|实施|执行|作|算作)?(?:一次|一个)?(?:取物|取件|拿取|调向|转向|翻转|调整|定位|按压|操作|移动|移放|检查|判断|放置|施力|复位|目检|目视|复查)(?:动作|步骤|操作|过程)?",
                part,
            ) or re.fullmatch(
                r"(?:这|其)?(?:并不|并非|不|并不是|不是|并没有)(?:是|在)?(?:操纵|操作|启动|按压|触发|使用|调整)?(?:控制件|设备|辅助工具|按钮|工具|开关|机器)(?:的?动作)?",
                part,
            ):
                omit(x, y, "伴随", "排除独立目的或另一种解释，不另计动作")
                continue
            # A legend describes the device. Keep commands to read or
            # actuate it separate from a static inscription.
            if (
                label_spans(part)
                and re.fullmatch(
                    r"[\w-]{0,14}(?:按钮|开关|标牌|面板|铭牌|标签|警告牌|显示屏|按键|控制器|工件|零件|产品|箱盖|箱|盒|标贴|包装袋|物料|标签纸|壳体|面板|卡片|工艺卡|盖板|盖|牌|说明书|手册|手册页|文件|单据|信息栏|状态栏|提示栏|状态条|仪表|终端|窗口|屏幕|操作屏|标签卡|指南|规定|袋|包装|纸板|外壳|台面|外表面|图纸|图示|图例|工序表|指导书|说明牌|提示卡|工艺文件|说明卡|作业指导书|看板|警示语|提示牌|表面)(?:上面?|旁边|表面|外面|正面|背面)?(?:只是|仅仅|只|仅)?"
                    r"(?:写有|写着|标着|贴着|印着|印有|标有|刻有|刻着|显示|注明|提示|标示|要求|规定|注明为|说明为|字样为|字样是|内容为|内容是|标识为|文字是|标为)(?:了)?[：:]?＿+(?:的?字样)?",
                    mask_labels(part),
                )
                and not re.search(
                    r"读|确认|看|检查|核对|目视|按下|按动|点按|触摸|压下|取|拿|查看|贴上|拨|观察|操作|更换|测试|张贴|清洁|是否|有无",
                    mask_labels(part),
                )
            ):
                omit(x, y, "伴随", "标牌或控制件铭文，没有独立操作")
                continue
            if re.fullmatch(
                r"(?:本次|这里|本工位|本工序|现场|本阶段|全程|目前|实际)?(?:没有|无|不需要|无需|不用|未见|并无|不涉及)(?:人|工人|员工|操作员|人员|人工|任何人)(?:再|直接|实际|手动|手工|亲自|用手|进行|额外){0,3}(?:操作|干预|处理|参与|介入|工作|辅助|动作|操作设备|操作机器)",
                part,
            ):
                omit(x, y, "伴随", "原文说明没有人工参与")
                continue
            if visual_guidance(part):
                omit(x, y, "伴随", "视线只引导操作，未说明独立判断")
                excluded[-1]["ruleIds"] = ["V01"]
                continue
            if cycle_condition(part) == "free":
                omit(x, y, "伴随", "说明回程无准确对位要求，不另计定位")
                continue
            if re.fullmatch(
                r"(?:[左右]手|手指|食指|拇指|指尖|左脚|右脚|脚尖|手掌)(?:仍然?|原本|始终|一直)?在[\w-]{1,14}?(?:上方|下方|旁边|左边|右边|附近|边上|上面)(?:不动|停留|没有动|没动|未移动)",
                part,
            ) and not _SCENE_CHANGE.search(part):
                omit(x, y, "伴随", "仅说明手脚所在位置，不另计操纵")
                continue
            if re.fullmatch(
                r"(?:[左右双]手|手掌|手指|手部|食指|拇指|指尖|双脚|[左右]脚)(?:仍|仍然|原本|始终|一直|已|已经)?(?:位于|处于|置于|停在|悬在|搁在)"
                r"[\w-]{1,12}?(?:外|内|上|旁|附近|前面|前|后面|后方|上方|下方|一侧)(?:不动)?|"
                r"(?:[左右]手|手|掌)(?:中|里)(?:的|握着的|拿着的|持有的)[\w-]{1,8}(?:早已|已经|已)(?:对准|套住|卡好|对正|到位|就位|定位好|抵住|摆好|对齐)(?:了)?",
                part,
            ) and not re.search(
                r"再|随后|然后|按下|取出|握紧|将|把|搬|推|拉|移|转|点击", part
            ):
                omit(x, y, "伴随", "仅说明手脚或所持物的初始位置，不重复计入定位")
                continue
            if _SCENE.fullmatch(part) and not _SCENE_CHANGE.search(part):
                omit(x, y, "伴随", "初始或保持状态，未见新增独立操作")
                continue
            if (
                segment_index
                and not seg.get("boundary")
                and not seg.get("parallelGroup")
                and (
                    completed := re.fullmatch(
                        r"(检测|测试|试验|扫码|读码|扫描|检漏|压合|测量|校准)(?:完成|结束|完毕)后",
                        part,
                    )
                )
            ):
                prior = segments[segment_index - 1]
                if (
                    segment_index >= 2
                    and prior_machine == group
                    and not prior.get("boundary")
                    and not prior.get("parallelGroup")
                    and mechanical(prior["text"])
                ):
                    start = segments[segment_index - 2]
                    if (
                        not start.get("boundary")
                        and start["id"].split("~")[0] == group[2]
                    ):
                        prior = start
                if (
                    not prior.get("parallelGroup")
                    and all(prior.get(k) == seg.get(k) for k in ("station", "groupId"))
                    and state(prior["text"]) == "完成"
                    and re.search(
                        r"(?:按下|按压|轻按|按|触动|点击|轻触|点按|操作|踩下|脚踩|踩).{0,10}"
                        + completed[1]
                        + r"(?:启动|功能)?(?:键|按钮|开关|踏板)",
                        prior["text"],
                    )
                ):
                    omit(x, y, "伴随", "前述控制件触发的设备过程结束，不另推定人工执行")
                    excluded[-1]["ruleIds"] = ["L05"]
                    continue
            if description := non_work_context(part):
                omit(x, y, "伴随", description)
                continue
            if passive_wait(part):
                omit(x, y, "伴随", "等待过程，未见独立检查或其他人工操作")
                excluded[-1]["ruleIds"] = ["L05"]
                continue
            if (
                re.fullmatch(
                    r"(?:视频|画面|录像|现场|片段|监控|镜头|图像|图中|视野)?(?:中|里|上)?"
                    r"(?:仅|只|只能|后来|随后|实际|还|接着|确实|现在)?(?:拍到|录到|可见|看见|看到|观察到|显示出|显示|可看见|能看到|看得见|看出|可看到|见到)(?:了)?",
                    part,
                )
                and segment_index + 1 < len(segments)
                and all(
                    segments[segment_index + 1].get(k) == seg.get(k)
                    for k in ("groupId", "station")
                )
            ):
                omit(x, y, "伴随", "录像可见性说明，操作以随后动作计")
                continue
            if unseen(part):
                omit(x, y, "不确定", "没有观察到相关操作，不推测为完成")
                continue
            if _NO_ACTOR.fullmatch(part) and not re.search(
                "人工|[左右]手(?:伸|按|拿|抓|取|装|夹)|随后|接着|抬起|操作员(?:正|拿|取|按)|又|确实|已完成|作业员",
                part,
            ):
                omit(x, y, "伴随", "原文只说明可见范围或观察限制，实际操作仍需核实")
                continue
            kind = state(part)
            # A negated precision requirement qualifies an earlier action.
            if kind == "否定":
                from .qualifiers import kind as note

                if note(part) in ("fit", "continuity"):
                    kind = "完成"
            if (
                not _NEXT.search(part)
                and _BACKGROUND.fullmatch(part)
                and not _INSPECTION.search(part)
                and not re.search(
                    "再|然后|并(?:将|把|用|移|推|拉)|移到|移动|放到|拿起|取出|装入|按下|拧紧|削|切[断下]|松开|增加|放置|步行|向[左右前后上下]|拨动|按动|塞入|贴上|转动|直起|送到|压入|搁在|放在|放入|扭转|拧松",
                    part,
                )
            ):
                omit(x, y, "伴随", "背景、初始状态或未证实的操作，保留原文待核对")
                continue
            if mechanical(part):
                omit(x, y, "伴随", "设备自动过程，不单独计入人工动作")
                excluded[-1]["ruleIds"] = ["L05"]
                machine = group
                continue
            if kind == "完成" and implied_continuation(previous, part, prior_status):
                kind = prior_status
            if delimiter == "？" and kind == "完成" and execution_scope(part) == part:
                kind = "不确定"
            if kind == "条件":
                conditional = True
            if (
                conditional
                and re.search("实际|事实上|已经|确实", part)
                and kind == "完成"
            ):
                conditional = False
            if conditional:
                kind = "条件"
            # Completed independent goals before a contrast are not in its scope.
            # Skip a possible empty clause at a zero-width contrast boundary.
            end = next((j for i, j, _ in pieces[pos + 1 : pos + 3] if j > i), y)
            if kind == "完成" and retracted(part, raw[y:end]):
                kind = "计划"
            if (
                _INSPECTION.search(previous)
                and prior_status == "完成"
                and re.match(
                    r"^(?:未发现|没有发现|没发现|未见|未检出|未检测到|无异常|没有异常|无明显)",
                    part,
                )
            ):
                omit(x, y, "伴随", "检查的观察结果，保留依据，不另计动作")
            elif re.fullmatch(r"但(?:是)?|却|然后|随后|同时|接着|并", part):
                data[x:y] = " " * (y - x)
            elif kind in REASONS and part:
                reach = REACH.search(part)
                if reach and kind != "条件" and state(part[: reach.end()]) == "完成":
                    omit(x, x + reach.end(), "已观察")
                    x += reach.end()
                omit(x, y, kind)
            elif (
                ANCILLARY.match(part)
                and not re.search(
                    r"收回(?:到|至)?(?:原来?的?|原先的?)?[\w-]{0,8}(?:架|柜|座|工具箱|笔筒|挂钩|存放处|原处|原位)(?:上|内|里)?$",
                    part,
                )
                and not re.search(
                    r"(?:伸手|手伸|伸出|伸向|伸入).{0,16}(?:厘米|毫米|cm|mm|米)",
                    part,
                    re.I,
                )
                and not re.search(
                    "捞|捡|拾|拣|抱起|抬起|拎起|捏起|掏出|抽出|抓起|捧起|端起|挑出|[夹捏抓抬抽提抱挑掏拎](?:出|起|走|下|来)|拨|压下|点触|点选|轻触|点击|触[碰动]|拿|取|按|检查|紧固|走|控制|对准|定位|打开|放入|放到|装入|插入|拉动|抓取|用力|独立|高控制|站起|起身|直起|站直|移送|摇|转动|挪|移动|向[上下左右前后]移",
                    part,
                )
            ):
                omit(x, y, "伴随")
            if part.strip():
                previous, prior_status = part, kind
            if delimiter in ("。", "！", "？", "；", ";", "\n"):
                conditional = False
                previous = prior_status = ""
        text = "".join(data)
        if re.search(r"[\w\u4e00-\u9fff]", text):
            filtered.append({**seg, "text": text})
    return filtered, excluded
