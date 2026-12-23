"""Raw semantic events, distinct from billable units. Offsets always refer to source text."""

from collections import defaultdict
from typing import Literal
from . import patterns as re
from pydantic import model_validator
from .models_base import Record
from .noun_phrase import governed
from . import lexicon, bps
from .learning_apply import extend_predicates, sense_origin
from .scope import (
    state,
    scope,
    attribute_spans,
    inspected_predicate,
    inspection_parts,
    label_spans,
)
from .semantic import (
    HAND,
    ACTOR,
    CARRY,
    CONTROL,
    PICK,
    PLACE,
    REPOSITION,
    BODY,
    CHECK,
    WAIT,
    PRESS,
    Z,
    RELEASE,
    walk_endpoint,
)
from .semantic_facts import NUM, COUNT
from .physical import _ACQUIRE, _POSITION, _DEFORM, _SEPARATE


class SemanticAction(Record):
    actionId: str
    sourceSegmentId: str
    sourceText: str
    evidenceSpan: tuple[int, int]
    quote: str
    actor: str
    hand: str
    actionConcept: str
    originalVerb: str
    object: str
    sourceLocation: str
    targetLocation: str
    tool: str
    quantity: str
    direction: str
    force: str
    precision: str
    purpose: str
    executionStatus: str
    condition: str
    repetition: str
    parallelGroup: str
    precedingActionIds: list[str]
    confidence: Literal["明确", "推断", "待核实"]
    unresolvedFields: list[str]
    provenance: dict[str, str]
    hypotheses: list[str]
    lexemes: list[str]
    rolePattern: str
    linkBasis: str

    @model_validator(mode="after")
    def anchored(self):
        lo, hi = self.evidenceSpan
        if (
            not 0 <= lo < hi <= len(self.sourceText)
            or self.sourceText[lo:hi] != self.quote
            or (self.originalVerb and self.originalVerb not in self.quote)
        ):
            raise ValueError("语义事件无法定位原始证据")
        return self


# Role cues complement, but never assign, coding conditions.
LINK = r"递给|交给|传给|转交给?|交到|换到"


# 换到 can designate another use point. Only a recipient changes
# custody; a surface, fixture or hole is a spatial destination.
def application_site(verb, target):
    return bool(
        verb == "换到"
        and not re.search(
            r"手(?!柄)|同事|同伴|人员|工人|操作[员者工]|队友|师傅|工友|工位|岗位|挡|档|模式",
            target,
        )
        and re.search(
            r"面|侧|端|孔|槽|座|轴|台|支架|工装|夹具|工作点|位置|焊点|测点|接点|触点|区域|边缘|工件|螺[钉母栓]|第.{1,4}处|另一处|下一处",
            target,
        )
    )


GRIP = r"握持|握住|持有|(?<=[左右双]手)持(?!有)|(?<![左右双])手持|扶住|握着|拿着"
MOTION = r"移向|移动至|移至|搬至|送至|移动到|[举提端捧抬托翻][到至]"
# 零件 is a material noun, not a zero quantity. Keep explicit 0件 available
# for the independent positive-count check in distribution.
MEASURE = r"(?:个|(?<!零)件|颗|片|根|只|组|套|枚|支|条|块|台|张|把|粒|对|双|瓶|罐|包)"
QTY = rf"{NUM}\s*{MEASURE}"
CLASSIFIER = re.compile(rf"^(?:了|出|起)?(?:{QTY}|个|颗|枚|根|片|只|件)(?=.+)")
CLAUSE = re.compile(r"[^，,。；;！？\n]+")
CUES = [
    ("transfer", LINK),
    ("hold", GRIP),
    ("release", RELEASE + "|松开(?!螺|紧固|夹紧|夹具|锁|卡扣)"),
    ("force", r"拉扯|轻压|施压"),
    ("deform", r"去除|剥去|移除|摘除|扯下"),
    ("process", WAIT),
    ("body", BODY + "|后退|前行"),
    ("acquire", PICK + "|" + _ACQUIRE),
    ("orient", _POSITION),
    ("deform", _DEFORM + "|" + _SEPARATE),
    ("orient", REPOSITION),
    ("move", MOTION),
    ("place", PLACE + "|留在"),
    ("inspect", CHECK),
    ("force", PRESS + "|" + Z),
]
PRON = re.compile(
    r"^(?:它|其|之|该件|该零件|此件|此零件|上述部件|该部件|该物料|该物体)$"
)
_DISPOSAL = re.compile(r"(?:把(?!手)|将(?!要))[^，,。；;！？\n]{1,28}$")
_COMPLEMENT = re.compile(
    r"到位|复位|干净|整齐|平整|牢固|竖直|[正直齐平稳紧牢实开好合断净]"
)


def result_end(text, start, end, concepts):
    """A one-character lexical head can govern an explicit result complement."""
    if end != start + 1 or not set(concepts).intersection(
        ("control", "force", "deform", "orient", "place", "assemble")
    ):
        return end
    if _DISPOSAL.search(text[max(0, start - 32) : start]):
        suffix = _COMPLEMENT.match(text, end)
        if suffix and not re.match(
            r"的|工位|工装|工具|装置|机构", text[suffix.end() :]
        ):
            return suffix.end()
    return end


def found(pattern, text, index=0):
    m = re.search(pattern, text)
    return m[index] if m else ""


# Class nouns at the end of a source or patient slot can have an activity
# modifier. Require both sides of the slot so an independent predicate survives.
_NOMINAL_HEAD = r"(?:台|架|盘|垫|盒|板|卡|棒|袋|帽|样板|探针|片|杆|座|箱)"
_PLACE_SOURCE = re.compile(rf"{_NOMINAL_HEAD}(?:上|中|里|内)(?:面|方|部)?(?={PICK})")
_PATIENT_HEAD = re.compile(
    rf"{_NOMINAL_HEAD}(?=$|[，,。；;！？\n]|{PLACE}|{MOTION}|拿[到至])"
)
_SLOT_LEFT = re.compile(rf"(?:将|把|{PICK}|{PLACE}|{MOTION})$")


def nominal_context(text, start, end):
    """An attributive activity describes a patient or station, not an observed step."""
    if any(x <= start < y for x, y in label_spans(text)):
        return True
    left, right = text[:start], text[end:]
    verb = text[start:end]
    if governed(left, verb, right):
        return True
    # A dynamic property with a 的 complement is part of the noun
    # (including under negation), not a second asserted movement.
    if (
        re.search(
            r"(?:仍在|继续在|正在|尚在|还在|刚刚|一直在|处于|已经|原先|刚|被)[\w-]{0,4}$",
            left,
        )
        and re.match(r"^(?:着|中|着的?|起来|过|完成|完|好|到位|完毕)?的[\w-]", right)
        and not re.search(r"(?:然后|接着|随后|再|并)", left[-4:])
    ):
        return True
    if (
        re.search(
            r"(?:[一两二三四五六七八九十0-9][件只张份片枚块个根盒支台把条副套袋批]|取|拿|用|把|将|夹起|放在|装在|放入|从|上的|里的)$",
            left,
        )
        and re.match(
            r"^(?:拉链|推杆|开关座|拉杆|推车|扳手|压板|提手|提篮|支架|取样管|夹具|夹头|钻头|插头|插座|卡簧|冲头|移动(?:车|架|座|台|板|轮)|固定(?:扣|架|板|环))(?:头|件|片|子|盖|螺丝|把|组件|手柄|小轮|套|扣|轮)?(?:$|[上中里下内外前后边处的]|[，。；]|一|再|然后|直接|并|送|移|摆|放|搬|丢|取|拿|挂|套|装|贴|插|向|提|压|搁|推|置|扔)",
            text[start:],
        )
        and (len(verb) == 1 or verb in {"移动", "固定", "取样"})
    ):
        return True
    # A disposal/source phrase may contain a full relative clause. Only
    # protect a locative modifier if a patient follows its 的 marker.
    if re.search(
        r"(?:把|将|从|拿起|取出|取|拿|挑出|举起|捡起|提起|搬起|[一两二三四五六七八九十0-9][件只张份片枚块个根盒支台])(?:原本|本来|原先|预先|已经|刚才|刚刚|已|正|平|存|摆|堆|安|静|平整地)?$",
        left,
    ) and re.match(
        r"^(?:放置?|摆放?|搁|收|卡|安[装放]?|置|装|套|压|插|挂|存放|固定|夹|平放|堆放|放置好|存)(?:在|于|到|入|进|至)[^，。；的]{1,15}的[\w·-]",
        text[start:],
    ):
        return True
    # Attributive verbs can name a part, a tool, or a printed field.
    # Keep a fresh subject or an asserted verb outside this protection.
    if (
        re.search(
            r"(?:的|标有|印着|贴着|带有|[一两二三四五六七八九十0-9][件只张份片枚块个根盒支台]|从|拿|取|把|将)$",
            left,
        )
        and re.match(
            r"^(?:片|条|卡|架|座|板|台|头|记录单|键|器|用具|点|面|工位|表|单|传感器|模具|部件|工装|线|笔|夹|孔|标识|标记|规程|方案|说明|报告|标签|区域|结果|区)(?:$|[上里下中内侧口外沿处的]|并|再|[，。；]|放|摆|收|贴|送|挂|插|搬|运|装|捏|拉|拧|拿|取|摆|看)",
            right,
        )
        and verb
        in (
            "检查",
            "检测",
            "观察",
            "检验",
            "接触",
            "启动",
            "夹紧",
            "压紧",
            "控制",
            "调整",
            "放置",
            "移动",
            "装配",
            "安装",
            "锁紧",
            "定位",
            "测量",
            "接通",
            "调节",
            "标记",
            "切割",
            "点胶",
            "焊接",
            "印刷",
            "操作",
        )
    ):
        return True
    if re.search(
        r"(?:直到|到|至|得)(?:能|可以|能够|可|足以|便于|允许|刚好可以)$", left
    ) and re.match(r"^.{0,6}?(?:的程度|的状态|为止|即可|就行|的距离|的位置)$", right):
        return True
    if (
        verb in {"罩上", "盖上", "贴上", "套上", "座上", "板上"}
        and re.search(
            r"(?:贴在|移到|靠在|抵在|压在|对着|擦拭|清洁|清洗|放到|在|放在)[^，。；]{0,16}(?:轴|外|内|夹|导|管|护|塑料|绝缘|灯|防护|保护|安全|电机|防尘|罐|纸箱|箱|盒|壳)$",
            left,
        )
        and re.match(r"^(?:面|方|来回|往返|反复|单向|往复|擦|刷|磨|[，。；]|$)", right)
    ):
        return True
    if (
        text[start:end] in {"盖上", "板上", "盖下"}
        and re.search(
            r"(?:到|至|放在|搁在|放于|置于|在|从|向|放入|放上|摆在|置入|摆上)[^，；。]{0,16}(?:壳|盒|箱|瓶|柜|机|托盘|门|桌|板|顶|罐|舱|桶|盖|碗|罩)$",
            left,
        )
        and not re.search("随后|然后|再|把|将", left[-3:])
        and (
            not right
            or re.match(r"^(?:面|方|侧|部|层|的|方|[，。；]|就|然后|并|随后|再)", right)
        )
    ):
        return True
    if re.search(
        r"(?:给|交给|交至|送往|递给|交到|找|由|从|让|协助|负责)[^，,；。]{0,9}$", left
    ) and re.match(
        r"^[^，,；。]{0,7}的(?:作业员|同事|人员|员工|师傅|工人|操作员|操作工|工友|搭档|技术员|班长|检验员|同伴|助手)",
        right,
    ):
        return True
    if re.search(r"(?:握[着住]|拿着|手持|捏住|夹住|持有)(?:的)?$", left) and re.match(
        r"^(?:勺|杯|瓶|管|棒|枪|扳手|钳|刀|器|刷|工具)(?:$|[，。；])", right
    ):
        return True
    verb = text[start:end]
    if (
        verb
        in (
            "选择",
            "启动",
            "急停",
            "暂停",
            "调节",
            "换档",
            "换挡",
            "定位",
            "切换",
            "操作",
            "调速",
            "制动",
            "复位",
            "停止",
        )
        and re.match("手柄|旋钮|按钮|开关|杆|踏板|键|控制器|拨杆", right)
        and (
            not left
            or re.search(
                "的|握|从|把|将|手|左右|压|扳|按|拨|持|装|抓|拿|推|旋|碰|机|台|控|用",
                left[-8:],
            )
        )
    ):
        return True
    if verb in ("手持", "持", "握持") and right.startswith("式"):
        return True
    if (
        verb == "加工"
        and left.endswith("机")
        and re.match("件|面|工艺|零件|设备", right)
    ):
        return True
    if (
        re.search(
            "^(?:工具|海绵|刷|刷子|布|抹布|海棉|锉刀|油漆|滚轮|托盘|小车|容器|装置|卡具|量规|仪器|夹子|头|砂轮|纸|液|剂|粉|笔|胶带|胶水|喷枪|材料|用具|插头|键|按钮|手柄|夹|套装|垫片|棒|棉|棉签)",
            right,
        )
        and re.fullmatch(
            "清洁|擦拭|测量|抛光|润滑|涂布|检查|加工|打磨|固定|打标|刻印|维护|清洗|消毒|包装|研磨|装配|喷油|点胶|焊接|冷却|喷涂|密封|止动|标记",
            verb,
        )
        and re.search(
            r"(?:的|把|一|片|块|手|抓起|夹出|拿起|放在|送到|松开|装有|取下|拿|取|位于|移到|提起|支|装|枚|瓶|套|个|盒|袋|条|卷|张|量|重|[0-9]克).{0,5}$",
            left,
        )
    ):
        return True
    if (
        verb == "锁紧"
        and re.match(r"环|套|螺母|手柄|螺钉|销|垫圈", right)
        and re.search(
            r"的|这个|一个|握住|原有|取|抓|拿|把|将|放入|放在|装入|移动|套上|持有|已在",
            left[-5:],
        )
    ):
        return True
    # A productive noun compound occupies a complement slot. E.g. a process
    # can name a liquid, a tool or a person as well as describe a separate task.
    if re.fullmatch(
        r"装配|加工|组装|清洗|包装|检测|检验|操作|试验|焊接|维修|测试|测量|抛光|抛磨|清洁|消毒|焊|冷却|密封|防护|润滑|研磨|锁紧|涂装|粘合|切削|喷涂|消磁|过滤|记录|搬运|扫码|分选|检查|压装|封口|调试|传动|上料|下料",
        verb,
    ):
        if re.match(
            r"(?:工(?:人)?(?!件|装|具|序)|人员|员|师傅|操作员|工装|工位|工作台|工具|刀具|设备|治具|夹具|线体|液|剂|膏|油|水|粉|带|站|单|表格|报告|票|笔|表面剂)(?:$|[上里内中下处旁位置边键台架头端枪板材桶瓶罐筒盒管箱]|的|同事|再|并|送|摆|移|搁|贴|放|铺|递|交|取)",
            right,
        ) and (
            re.search(
                r"(?:[一二两三四五六七八九十百0-9]+(?:个|件|块|张|支|根|卷|瓶|盒|罐|桶|管|包|片|条|台|枚|把|名|位)|的|给|到|把|将|对|用|取|从|拿|在|由|向|见|查|装|提|握|抓|住|交给|上的|里的|干净|新|旧|一位|同事).{0,8}$",
                left,
            )
            or not left
            and re.match(r"(?:工人|人员|员|师傅|液|剂|膏|油|粉|工位|工装|工具)", right)
        ):
            return True
    if (
        verb
        in (
            "确认",
            "标记",
            "报警",
            "急停",
            "复位",
            "启动",
            "运行",
            "停止",
            "照明",
            "检验",
            "操作",
            "压紧",
            "开机",
            "定位",
            "指示",
            "调节",
            "锁定",
            "触发",
        )
        and re.match(
            r"(?:灯|键|钮|杆|指示灯|按钮|信号|开关|手柄|旋钮|踏板|扳机|面板|拨钮|触点)",
            right,
        )
        and left
        and re.search(
            r"按|拨|点|触|踩|扳|拉|推|转|对|的|观察|检查|看|查看|确[认定]|核[实对]|读|判[断别]|处|上|将|把",
            left,
        )
    ):
        return True
    if (
        verb
        in (
            "标记",
            "标示",
            "贴合",
            "焊接",
            "安装",
            "装配",
            "记录",
            "指示",
            "固定",
            "压合",
            "锁紧",
            "确认",
            "定位",
            "标识",
            "印刷",
        )
        and re.match(
            r"^(?:位置|方向|状态|效果|情况|标记|指示灯)?(?:是否|有没有|能否|有无|对不对|是不是|正不正|合不合)",
            right,
        )
        and re.search(
            r"(?:核实|检查|目视|核对|看|判断|查验|检验|辨认|观察|确认|检视|目检|辨别)(?![^，。；]*?(?:然后|随后|接着|再把|再将))[^。；，]{0,32}$",
            left,
        )
    ):
        return True
    if verb == "往返" and re.search(
        r"(?:打磨|擦|抹|刷|锯|搓|磨|刮|划|涂|推|拉|扳|摇)[^，；。]{0,12}?(?:[零一二两三四五六七八九十0-9]+个?|一次|来回|做)$",
        left,
    ):
        return True
    if verb == "往返" and re.match(
        r"(?:擦|刮|刷|切|摇|涂|拉|推|搓|抛|划|磨|研|锯|摆|滚|滑|拧|转动|抹)", right
    ):
        return True
    # Qualifiers of a patient are not additional acquisitions or placements.
    # Use the nominal slot and its 的 complement, not the mere presence of 放/取.
    if re.fullmatch(
        r"放(置)?|摆放?|存放|堆放|混放|装好|装入|固定|分开|叠放|摆好", verb
    ):
        if re.search(
            r"单独|独立|分开|集中|单|整齐|散乱|混合|预先|分别|并排|平|竖|堆|叠|提前|随意",
            left[-4:],
        ) and re.match(r"(?:在.{1,10})?(?:且.{1,6})?的.{1,20}", right):
            return True
    if (
        re.fullmatch(r"取|抓取|握持|夹取|拣取|拿取|捏取|抓|拿|握|捏", verb)
        and re.search(r"(?:好|容易|不易|难|难以|便于|易|方便|不便)$", left)
        and (not right or right.startswith(("的", "且", "并")))
    ):
        return True
    if (
        verb
        in (
            "回收",
            "检查",
            "检验",
            "测试",
            "装配",
            "摆放",
            "收集",
            "缓存",
            "复查",
            "测量",
            "清洗",
            "组装",
            "启动",
            "零件检查",
        )
        and re.match(
            r"(?:工作)?(?:座椅|椅|区|工位|口|点|台|线|架|箱|盒|抽屉|筐|罐|斗|桶|框|盘|站|室|车|栏|机|设备|平台|柜|标记|按键|开关|灯|按钮|杆|旋钮)",
            right,
        )
        and (
            re.search(
                r"(?:至|向|入|到|上|从|的|往|到达|在|由|移|送|放|进|去|下|出|沿|距|经|外|前).{0,12}$",
                left,
            )
            or not left
            and re.search(r"上的|旁|中的|里的|内的|前方", right)
        )
    ):
        return True
    if bps.MODIFIER.match(text, start):
        return True
    if inspected_predicate(text, start, end) or any(
        a <= start and end <= b for a, b in attribute_spans(text)
    ):
        return True
    if re.search(r"(?:已经?|刚刚?|预先)(?:完成|通过|经过|做完)?$", left) and re.match(
        r"(?:完毕|完成|好|过)?的.+", right
    ):
        return True
    if re.match(
        r"(?:方向|角度|朝向|位置|姿态|结果|状态|结论)(?:$|为|是|已|符合|的|并|及)",
        right,
    ) and re.search(r"调整|调正|校准|确认|核对|判断|检查|观察|读取", left):
        return True
    # A control's function is part of its name when an operating predicate
    # already governs it. A solitary operating verb must remain eligible.
    if re.match(CONTROL, right) and re.search(rf"(?:{PRESS})$", left):
        return True
    # A directional complement after an explicit pickup introduces a
    # destination. Do not swallow this second predicate into the patient just
    # because the destination is a fixture (an otherwise common noun suffix).
    v = text[start:end]
    if (
        re.fullmatch(PLACE, v)
        and v.endswith(("入", "进", "至", "到", "在", "于"))
        and right
        and not right.startswith("的")
        and re.search(rf"(?:{PICK})[^，。；！？]+$|[把将][^，。；！？]+$", left)
    ):
        return False
    if (left.endswith(("从", "由")) and _PLACE_SOURCE.match(right)) or (
        _SLOT_LEFT.search(left) and _PATIENT_HEAD.match(right)
    ):
        return True
    if right.startswith("的") and re.search(
        r"(?:带有?|印有|附有)[^，。；！？]{0,8}$", left
    ):
        return True
    # "取下 X 查看工具上的编号" has an independent visual predicate.
    # A tool-name prefix such as "检查工装" remains protected when there
    # is no observation target or the worker is just naming equipment.
    if (
        re.fullmatch(CHECK, v) or v in ("看一下", "看清", "看清楚", "分辨", "判定", "判断", "辨认")
    ) and re.match(
        r"[^，。；的]{1,10}(?:上|内|中|处|外)?的?[^，。；]{0,10}(?:是否|有无|有没有|是不是|能否)",
        right,
    ) and not re.search(r"走到|拿起|取出|放到|按下|再|然后|随后|以便|用来|为了", right):
        return False
    # In a role slot, an activity qualifying a noun is not a second predicate.
    if re.match(
        r"(?:孔|槽|座|口|线|布|刷|杆|架|管|头|盘|带|片|块|套|工具|机构|部件|装置|工位|区域|枪|夹具|器具|机头|设备|模具|扳手|工装)(?:[内外中上下处旁前后边里]|$|并|再|放|移|至|向|到|的|进行)",
        right,
    ) and (
        re.search(
            r"(?:将|把|从|用|至|到|入|往|在|于|对|给|向|拿|取|握|查|察|看|持|起|出|放|回|送|压|件|个|的|电动|气动|手动)$",
            left,
        )
        or re.search(rf"{QTY}$", left)
        or re.search(PICK + "|" + PLACE + "|" + CHECK, left)
    ):
        return True
    if re.match("的.+", right) and re.search(
        r"(?:将|把|从|由|已|取用|拿取|放回)$", left
    ):
        return True
    if re.match("工位|区域|位置|工序|工装", right) and re.search(
        r"走[向到]|移至|返回|抵达|离开", left
    ):
        return True
    if re.search(r"(?:已(?:经)?|待|需(?:要)?|用于|尚待)$", left) and re.match(
        r"(?:过|好|完成|完毕|完)?的.+", right
    ):
        return True
    return bool(
        re.search(
            r"(?:从|由|移至|送至|移到|搬到|放到|放入|送入|置于|至|入|到|在)$", left
        )
        and re.match(
            r"(?:舱|槽|隧道|工位|工装|架|线体|室|工段|站|台|区|机|箱)(?:内|中|上|外|旁|下|处|前|后|里|边|$|(?=取|拿|抓|捡|搬|移|抬))",
            right,
        )
    )


def first_predicate(pattern, text):
    return next(
        (m for m in re.finditer(pattern, text) if not nominal_context(text, *m.span())),
        None,
    )


def predicates(text, hits):
    spans = defaultdict(list)

    def inside_location(i, j):
        return any(
            h["slot"] in ("OBJ", "DST", "EQP", "TOOL", "SRC")
            and h["start"] < i < h["end"] <= j
            for h in hits
        )

    for m in CARRY.finditer(text):
        spans[m.span("verb")].append("move")
    for key, pattern in CUES:
        for m in re.finditer(pattern, text):
            if not re.fullmatch(PLACE, m[0]) and any(
                h["slot"] in ("OBJ", "DST", "EQP", "TOOL", "SRC")
                and h["start"] <= m.start()
                and h["end"] > m.end()
                for h in hits
            ):
                continue
            if re.fullmatch(PLACE, m[0]) or not inside_location(*m.span()):
                spans[m.span()].append(key)
    for h in hits:
        if (
            h["slot"] in ("VERB", "PROC")
            and h["concepts"]
            and not inside_location(h["start"], h["end"])
        ):
            end = result_end(text, h["start"], h["end"], h["concepts"])
            spans[h["start"], end].extend(h["concepts"])
    last = 0
    for (start, end), cs in sorted(spans.items(), key=lambda x: (x[0][0], -x[0][1])):
        if start < last:
            continue
        verb = text[start:end]
        if nominal_context(text, start, end):
            continue
        if (
            verb.endswith("上")
            and re.search("(?:从|由)[^将把]+$", text[:start])
            and not re.search("(?:把|将).+(?:到|至)", text[end:])
        ):
            continue
        if verb == "手持" and start and text[start - 1] in "左右双":
            continue
        if start and verb in ("启动", "确认") and re.match(CONTROL, text[end:]):
            continue
        if (
            end < len(text)
            and re.match("位|区|工装|站|机|台|器|装置|枪|头", text[end:])
            and verb not in ("拿", "取", "推", "拉", "按下", "拍下")
        ):
            continue
        last = end
        yield start, end, list(dict.fromkeys(cs))


def patient(name):
    """Strip only role modifiers, never the head of a component or a fixture."""
    name = re.sub(
        r"^(?:已经?|刚刚?|预先)(?:完成|通过|经过|做完)[^，并]{1,10}的(?=.)", "", name
    )
    name = re.sub(r"直至.+$", "", name)
    name = re.sub(
        r"^(?:(?:已经?|刚|刚刚)?(?:取下|拆下|去除|拆除|拿出|打开)的|该|此|上述|前述)(?=..)",
        "",
        name,
    )
    name = re.sub(r"(?<=.)(?:向|朝|往)(?:上|下|左|右|前|后|内|外)(?:方|侧)?$", "", name)
    return re.sub(r"(?<=.)(?:的)?(?:方向|位置|姿态|方位|朝向|角度)$", "", name).strip(
        " 的"
    )


def noun(text):
    # A noun can re-enter this helper after its classifier is stripped.
    if text.strip() == "把手":
        return "把手"
    text = re.sub(
        r"^(?:然后|随后|再|先|接着|最后|左手|右手|双手|并|同时|将|把|已(?![^并]{1,7}的)|了|从|的)+|(?:然后|随后|接着|最后|并|再|以便|并将|并把|且|的|，|。)+$",
        "",
        text.strip(),
    )
    text = re.sub(rf"(?:{COUNT}|(?:连续|重复|共|各|每次))+$", "", text)
    return CLASSIFIER.sub("", text).strip()


def fronted_patient(prefix):
    """Recover a quantified patient before the operation (五件物料逐个拿起)."""
    m = re.search(
        rf"(?:^|总共|一共|共有?|其中|将|把)({QTY})([^，。；]{{1,32}}?)"
        r"(?:逐[一个件颗片根条]|分别|依次|全部|都)*$",
        prefix,
    )
    if not m or re.search(r"从|由|放入|放在|拿起|取出|按下|检查|每", m[2]):
        return ""
    return m[2].strip(" 的")


def _parse(text, hand=""):
    from .semantic_facts import batch_offset

    offset = batch_offset(text)
    if offset and offset < len(text):
        for item in _parse(text[offset:], hand):
            yield {**item, "position": offset + item["position"]}
        return
    hits = [h for h in lexicon.match(text) if h["primary"]]
    from .intent import intent

    from .control_evidence import single_operation

    # Control legends are data: a button labelled "自动运行" is still
    # a human actuation. Use the same bounded parse as the action unit.
    cmd = single_operation(text)
    if cmd and cmd[0] == "B" and cmd[1] in text and cmd[2] in text:
        start = text.index(cmd[1])
        yield dict(
            actionConcept="control",
            originalVerb=cmd[1],
            hand=found(HAND, text[:start]) or hand,
            object=cmd[2],
            sourceLocation="",
            targetLocation="",
            tool="",
            hypotheses=["control"],
            lexemes=[h["id"] for h in hits],
            position=start,
        )
        return

    # Keep the event ledger and semantic parser on the same predicate span.
    # Do not create a placement or control event from a noun in the destination.
    if parsed := intent(text):
        kind, m = parsed
        verb = m["verb"]
        obj = (
            inspection_parts(m["query"])[0]
            if kind == "inspect"
            else m.groupdict().get("obj", "")
        )
        yield dict(
            actionConcept=kind,
            originalVerb=verb,
            hand=found(HAND, text[: m.start("verb")]) or hand,
            object=patient(noun(obj)),
            sourceLocation="",
            targetLocation=m.groupdict().get("site", ""),
            tool="",
            hypotheses=[kind],
            lexemes=[h["id"] for h in hits],
            position=m.start("verb"),
        )
        return
    verbs = extend_predicates(text, list(predicates(text, hits)))
    for i, (start, end, cs) in enumerate(verbs or [(0, 0, ["unknown"])]):
        left = text[verbs[i - 1][1] if i else 0 : start]
        right = text[end : verbs[i + 1][0] if i + 1 < len(verbs) else None]
        verb = text[start:end]
        obj = found(r"(?:将|把)([^从由向到]+?)(?=从|由|向|$)", left, 1)
        if verb.endswith("工具") and verb != "工具":
            if cs[0] in ("acquire", "place", "move") and not obj:
                obj = "工具"
        src = found(
            r"(?:从|由)(.+?)(?:里面|之中|里|内|中|上)?(?:逐个|依次|分别|逐一|先)?$",
            left,
            1,
        )
        tool = found(r"(?:使用|用|借助)(.+?)(?:把|将|对|给|$)", left, 1)
        tool = re.sub(
            r"(?:依次|逐个|逐一|分别|然后|连续|同时|同步|进行|完成)+$", "", tool
        )
        if verb.endswith("工具"):
            tool = "工具"
        if not tool and cs[0] not in (
            "acquire",
            "hold",
            "place",
            "move",
            "orient",
            "inspect",
        ):
            tool = next(
                (h["text"] for h in hits if h["slot"] == "TOOL" and h["end"] <= start),
                "",
            )
        dest = ""
        k = cs[0]
        if application_site(verb, right):
            k = "move"
            dest = noun(right)
        elif re.fullmatch(LINK, verb) and re.search(HAND, right):
            k = "transfer"
            dest = found(HAND, right)
        elif k == "acquire" and verb == "拿到" and not obj:
            obj = noun(right)
        elif k in ("move", "place", "assemble") or re.search(
            "入$|到$|至$|在$|于$", verb
        ):
            if not obj and left and i and not src:
                obj = noun(left)
            before, sep, after = re.sub(r"到|在|至|于", "到", right, count=1).partition(
                "到"
            )
            if sep:
                obj = obj or noun(before)
                dest = noun(after)
            elif obj or verb.endswith(("到", "入", "至", "在", "于", "进", "上", "回")):
                dest = noun(right)
            else:
                obj = noun(right)
        elif k not in ("body", "release", "process"):
            obj = obj or noun(right)
        if k == "acquire" and not obj:
            obj = fronted_patient(left)
        if k == "inspect":
            obj, _ = inspection_parts(obj)
        if k == "unknown" and not verb:
            obj = ""
        if k == "orient" and "在" in obj and re.search("将|把", left):
            obj = obj.partition("在")[0]
        if k == "orient" and obj in ("方向", "位置", "角度", "姿态", "朝向"):
            obj = ""
        if k in ("force", "control", "orient", "place", "assemble", "move") and (
            re.search(CONTROL, obj)
            or any(h.get("type") == "OP" and h["text"] in obj for h in hits)
        ):
            if k in ("control", "force") or (k == "orient" and re.search(PRESS, verb)):
                k = "control"
        elif k == "control":
            if "force" in cs or re.search(PRESS, verb):
                k = "force"
            elif not re.search(r"程序|设备|机器|面板|电脑|操作屏|屏幕|系统", text):
                k = "unknown"
        if k == "orient" and re.fullmatch(
            "方向|位置|方位|角度|姿态|朝向", patient(noun(obj))
        ):
            obj = ""
        if (
            k == "force"
            and not obj
            and (
                touch := re.search(
                    r"(?:接触|抵住|按在)(.+?)(?:并|再|后)(?:向[前后上下左右])?$", left
                )
            )
        ):
            obj = touch[1]
        if k == "release" and not obj:
            obj = noun(right)
        if k in ("release", "force") and re.search(CONTROL, obj):
            k = "control"
        if k == "control" and not re.search(CONTROL, obj) and re.fullmatch(PRESS, verb):
            k = "force"
        if k == "body":
            obj = ""
            dest = noun(right) if re.search("向|到|回|往", verb) else ""
        if verb in ("向上", "向下", "向左", "向右") and i + 1 < len(verbs):
            continue
        if k == "transfer" and not dest:
            k = "move"
        if k == "acquire" and re.match("移|送|挪|放", verb):
            k = "move"
        cs = list(dict.fromkeys([k] + cs))
        yield dict(
            actionConcept=k,
            originalVerb=verb,
            hand=found(HAND, left) or hand,
            object=patient(noun(obj)),
            sourceLocation=src,
            targetLocation=dest,
            tool=tool,
            hypotheses=cs,
            lexemes=[h["id"] for h in hits],
            position=start,
        )


def parse_clause(text, hand=""):
    # Shared patient is stronger evidence than a previous, unrelated grip.
    rows = list(_parse(text, hand))
    from .instruments import work_roles
    work_roles(text, rows)
    for a, b in zip(rows, rows[1:]):
        if (
            a["actionConcept"] in ("hold", "acquire")
            and b["actionConcept"] == "orient"
            and (not b["object"] or re.fullmatch(PLACE, b["object"]))
            and not re.search(HAND, text[a["position"] : b["position"]])
        ):
            b.update(object=a["object"], hand=a["hand"])
        if (
            re.fullmatch(
                "并且|并|且",
                text[a["position"] + len(a["originalVerb"]) : b["position"]],
            )
            and a["hand"]
            and not re.search(HAND, text[a["position"] : b["position"]])
        ):
            b["hand"] = a["hand"]
            if (
                not a["object"]
                and b["object"]
                and a["actionConcept"] in ("hold", "orient", "force")
                and b["actionConcept"] in ("deform", "orient", "force", "assemble")
            ):
                a.update(object=b["object"], shared=True)
        if a["actionConcept"] not in ("force", "orient", "assemble", "deform") or b[
            "actionConcept"
        ] not in ("force", "orient", "assemble", "deform"):
            continue
        between = text[a["position"] + len(a["originalVerb"]) : b["position"]]
        if (
            not re.fullmatch("并且|且|并|与|及|", between)
            or a["hand"]
            and b["hand"]
            and a["hand"] != b["hand"]
        ):
            continue
        if bool(a["object"]) != bool(b["object"]):
            missing = a if b["object"] else b
            missing["object"] = a["object"] or b["object"]
            missing["shared"] = True
            if not b["hand"]:
                b["hand"] = a["hand"]
    yield from rows


def _track_hand(held, kind, hand, item, receiver, status, eid):
    """Replay the same continuity observations for fresh and cached events."""
    if status == "完成":
        if kind in ("acquire", "hold") and item:
            held[hand] = (item, eid)
        elif kind == "transfer" and receiver:
            prior = held.pop(hand, None)
            if item or prior:
                held[receiver] = (item or prior[0], eid)
            return receiver
    if kind == "release" and status in ("完成", "伴随"):
        held.pop(hand, None)
    return hand


def events(segments, prefix=(), *, prefix_key=None):
    """Extract events after an unchanged prefix of pre-ledger observations.

    The caller supplies the station and group of the final cached segment.
    Within that group the empty predecessor list marks the state reset.
    """
    _, excluded = scope(segments)
    by_id = defaultdict(list)
    for exc in excluded:
        by_id[exc["segmentId"]].append(exc)
    out = list(prefix)
    key = None
    if out:
        key = prefix_key
        if key is None and segments:
            key = (segments[0].get("station"), segments[0].get("groupId"))
        held = {}
        prev = out[-1]["actionId"]
        start = len(out) - 1
        while start and out[start]["precedingActionIds"]:
            start -= 1
        for e in out[start:]:
            _track_hand(
                held,
                e["actionConcept"],
                e["hand"],
                e["object"],
                e["targetLocation"],
                e["executionStatus"],
                e["actionId"],
            )
    for s in segments:
        ident = (s.get("station"), s.get("groupId"))
        if ident != key:
            key = ident
            held = {}
            prev = ""
        sid, text = s["id"], s["text"]
        parallel_by_start = {}
        sentences = list(re.finditer(r"[^。；;！？\n]+", text))
        for part in sentences:
            portion = part[0]
            if (
                len(set(re.findall(HAND, portion))) > 1
                and (
                    re.search("同时|一边|同步", portion)
                    or re.search(GRIP, re.split("[，,]", portion)[0])
                )
                and not re.search(LINK + "|先后|随后|然后|接着|依次", portion)
            ):
                name = sid if len(sentences) == 1 else f"{sid}@{part.start()}"
                for clause in CLAUSE.finditer(text, part.start(), part.end()):
                    parallel_by_start[clause.start()] = name
        current = s.get("hand", "")
        for m in CLAUSE.finditer(text):
            q = m[0]
            if (
                out
                and (lead := out[-1])["sourceSegmentId"] == sid
                and lead["actionConcept"] == "body"
                and lead["executionStatus"] == "完成"
                and not lead["targetLocation"]
                and not lead["parallelGroup"]
                and re.fullmatch(
                    r"\s*[,，]\s*", text[lead["evidenceSpan"][1] : m.start()]
                )
                and (target := walk_endpoint(lead["quote"], q))
            ):
                # One physical event, one predicate, both original spans.
                start = lead["evidenceSpan"][0]
                lead.update(
                    quote=text[start : m.end()],
                    evidenceSpan=(start, m.end()),
                    targetLocation=target,
                    rolePattern=lead["rolePattern"] + " + 目标",
                )
                lead["provenance"]["targetLocation"] = "原文明确描述"
                continue
            role_rows = list(parse_clause(q, current))
            for i, r in enumerate(role_rows):
                pos = m.start() + r.pop("position")
                status = next(
                    (
                        x["completion"]
                        for x in by_id[sid]
                        if x["start"] <= pos < x["end"]
                    ),
                    state(q),
                )
                k = r["actionConcept"]
                if status == "完成" and re.search(r"不|无|未|没", q):
                    from .qualifiers import kind

                    if kind(q) in ("fit", "continuity"):
                        status = "伴随"
                hand = r["hand"]
                if k == "transfer" and r["targetLocation"] == hand:
                    hand = current
                # Cross-segment control is resolved by the evidence ledger, not a stale last hand.
                r["hand"] = hand
                link = "并列谓词共用对象" if r.pop("shared", False) else ""
                eid = f"{sid}@{m.start()}-{m.end()}:{i}"
                current = _track_hand(
                    held, k, hand, r["object"], r["targetLocation"], status, eid
                )
                purpose = lexicon.ontology().get(k, {}).get("name", "")
                missing = []
                if k == "unknown":
                    missing.append("动作目的")
                if not r["object"] and k not in ("body", "process", "release"):
                    missing.append("对象")
                if k == "acquire" and not r["targetLocation"]:
                    missing.append("是否连续移放")
                if k in ("place", "move") and not link and hand not in held:
                    missing.append("前置控制权")
                r.update(
                    actor=found(ACTOR, q),
                    quantity=next(
                        (
                            x[0]
                            for x in re.finditer(QTY, q)
                            if r["object"]
                            and q[x.end() :].lstrip(" 的").startswith(r["object"])
                            and not q[: x.start()].endswith(("每", "第"))
                        ),
                        "",
                    )
                    if len(role_rows) > 1
                    else found(QTY, q),
                    direction=found(
                        "逆时针|顺时针|朝向?[左右上下前后内外]|向[左右上下前后内外]|方向|朝向",
                        q,
                    ),
                    force=found("用力|按压|压入|压紧|施力|压实|敲击", q),
                    precision=found("精确|紧密|松弛|大约|准确", q),
                    purpose=purpose,
                    executionStatus=status,
                    condition=q if status == "条件" else "",
                    repetition=found(COUNT + "|连续|反复|重复|循环", q),
                    parallelGroup=parallel_by_start.get(m.start(), ""),
                )
                prov = {
                    n: "缺少证据"
                    if not v
                    else "原文明确描述"
                    if str(v) in q
                    else "上下文推断"
                    for n, v in r.items()
                    if isinstance(v, str)
                }
                prov.update(
                    actionConcept="词汇库映射" if purpose else "缺少证据",
                    purpose="词汇库映射" if purpose else "缺少证据",
                    executionStatus="原文作用域",
                )
                if learned := sense_origin(sid, q, r["originalVerb"], k):
                    prov["actionConcept"] = "学习词义 · " + learned
                    prov["purpose"] = prov["actionConcept"]
                    missing.append("学习词义适用性")
                if link:
                    prov["object"] = "上下文推断"
                pattern = " + ".join(
                    v
                    for v in [
                        "来源" if r["sourceLocation"] else "",
                        "工具" if r["tool"] else "",
                        purpose or "未定",
                        "对象" if r["object"] else "",
                        "目标" if r["targetLocation"] else "",
                    ]
                    if v
                )
                ev = SemanticAction(
                    **r,
                    actionId=eid,
                    sourceSegmentId=sid,
                    sourceText=text,
                    evidenceSpan=m.span(),
                    quote=q,
                    precedingActionIds=[prev] if prev else [],
                    confidence="待核实" if missing else "推断" if link else "明确",
                    unresolvedFields=missing,
                    provenance=prov,
                    rolePattern=pattern,
                    linkBasis=link,
                )
                out.append(ev.model_dump())
                prev = eid
    return out
