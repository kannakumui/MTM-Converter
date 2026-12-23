"""Read-only retrieval for the local converter.

Look up an entire operation, never a substring. For a changed utterance, require
the same ordered action anchors before comparing the replaceable vocabulary.
Offsets here and in the catalog are half-open Unicode code point ranges.
"""

import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from .bps import NOUN_HEADS
from .semantic_facts import NUM

_PATH = Path(__file__).resolve().parent.parent / "industrial" / "reviewed.json"
VERSION = "builtin/2.2.0"
_SPACE = re.compile(r"\s")
_BREAK = frozenset("，,、；;。！？!?\n\r")
_BOUND = 260
# Typed measurements are replaceable; specifications, angles, part numbers
# and positions are not. Keep decimal points and signs in literal lookup.
_MEASURE = rf"(?:重量|净重|毛重|总重|重|手距|移距|距离|行程)?(?:为|约)?{NUM}(?:千克|公斤|kg|克|g|厘米|毫米|cm|mm)(?![a-z])"
_CYCLES = rf"(?<!第){NUM}(?:个完整循环|个完整往返|个往返|个来回|个循环|次|回|趟|下(?![层侧料表])|遍|圈|级台阶|级楼梯|级踏步|级梯子|米|步|位数(?:字)?|个字符|个字母|道线)"
_BATCH = (
    rf"(?:频率[为:：=]?{NUM}(?:/{NUM})?|每{NUM}(?:件|次|个|箱|台|层|批)(?:发生|执行|操作)?(?:一|1)?次?)"
)
# Protect operations that are easy to confuse even when the texts differ by
# just one character. Examples include resetting a switch vs replacing it,
# an observed defect vs failure to observe, and returning vs discarding tools.
_GROUPS = (
    ("batch", _BATCH),
    ("measure", _MEASURE),
    ("count", _CYCLES),
    (
        "grade",
        r"抓取(?:难度)?(?:为)?(?:容易|困难|满手)|(?:大约|大致|随意|松弛|紧密|粗略)放置|(?:松|紧)配合|精确定位|容易抓取|易抓取?|轻松|费力|艰难|费劲|困难|混放|缠[绕住]|(?:互相|相互)[粘黏]连|单独摆放|单独放置|摆放整齐",
    ),
    (
        "modifier",
        r"随手|轻轻|大致|随便|随意|清楚地|仔细地?|紧接着|直接|然后|随后|接着|之后|顺势|顺手|工人|作业人员|操作人员|操作者|操作工|作业员|操作员|师傅",
    ),
    ("operator", r"(?:左|右|两|双)(?:手|脚)(?!边)|另一只?手|另一手|原手|同一只?手"),
    ("digit", r"(?<!第)(?:一|1)(?:枚|只|件|个|块|根|盒|片|支|张|台|包|条|把|卷|颗|套|袋|瓶|管|筐)"),
    ("quote", r"“[^”]{0,32}”|「[^」]{0,32}」|‘[^’]{0,32}’|\"[^\"]{0,32}\""),
    ("grip", r"(?:(?:满手|满把|一把)(?:抓取|抓住|拿取|捞取|抓起|捞出|抓|捞)|抓满一把|捞满一把)"),
    ("joint", r"一起|一并|同时|一同|整把|满把|满手|整批|合计|整叠|一次性"),
    ("each", r"逐一|逐件|逐个|逐块|每一?次|每件|分别|依次|轮流|各重|先后"),
    (
        "retain",
        r"(?:始终|一直|手指|手)?(?:未|没|没有|不)(?:曾|再)?(?:松手|松开|放开|离手|释放|放下)|保持(?:着)?(?:抓握|抓持|握持|夹持|持握|控制|抓紧)|仍(?:然)?(?:保持|拿|夹|抱|握|捏|持|抓|托)着?",
    ),
    ("release", r"放开手指?|松开(?:双手|手指|手)?|放手|松手|撒手|释放(?!(按钮|键))"),
    ("rest", r"不动|静止|原地等待|手不离开|始终扶|仅扶|只扶"),
    (
        "spring",
        r"自动(?:回弹|复位|弹起|回位|返回|弹回)|自行(?:弹回|回弹|弹起|回位|复位)|靠弹簧(?:复位|回弹|弹回|回位)|弹簧(?:复位|回弹|弹回|回位)|自回弹",
    ),
    ("reset", r"(?:准确|精确)(?:地)?(?:移回|回到|退回|回位|移到)|移回(?:原点|起点|原位)"),
    (
        "neg",
        r"未能|尚未|未见|无法|看不清|没有|没|不(?:能|可|必|得|用|再|须|需|要|曾)?|未|禁止|严禁|无需|取消|放弃|勿|并非|无须|仅|准备|打算|若|如果|可能|计划|假如|看不到|尚没|等待|等候|待机",
    ),
    ("automatic", r"自动|自行|机械手|机器人|机械臂|气缸|重力|自重|摄像头|相机|视觉系统|系统|无人|自行"),
    (
        "held",
        r"手(?:里|上|中)(?:已|原)?(?:经|本)?(?:有|握着|拿着)?|手持|(?:已|原|正|一直|始终)?(?:握|抓|拎|夹|捏|托|抱|拿|提|持)着|已持有|握持|持有",
    ),
    (
        "pick",
        r"拿取|取出|取下|取起|取走|取来|取回|抽出|拔出|搬起|捡起|拿(?:出|走|到|下|来|起|回)|抓(?:取|住|起|出)|握起|拣(?:起|出)|捏起|夹(?:出|起|取)|抬起|抱起|拾取|拾起|摘下|拎起|提起|端起|捧起|托起|挑出|捞出|(?<!读)取(?![件料放样数])|拿(?!着|在)|搬(?!动机器人)",
    ),
    ("receive", r"承接|接收|接过|接住|接下|接回|接到"),
    ("pass", r"交给|交到|递交|递给|递到|转交|传给|转递|移交给"),
    ("return", r"放回|插回|搁回|挂回|塞回|送回|归还|归位|还到|还回|收回|还至|回到原处"),
    ("waste", r"废(?:料|纸|布|品)|垃圾|扔掉|丢弃|抛弃|丢[进入到]|扔[进入到]"),
    (
        "place",
        r"置于|安放(?:到|在|于|至)?|移放(?:到|在|于|至)?|移动到|改放|转放|[移放摆搁铺送挪搬靠平推落贴换挂投转带](?:到|到达|往|进|至|入|于|上|在|下|向|放)|(?:放|摆|搁|铺|送)(?:好|下|稳|置)|[移送摆放](?=它|其|进|入|到|至|在|回)|放(?=到|在|上|进|下|入|至)",
    ),
    (
        "insert",
        r"插入|插到|插进|插至|装到|装进|装入|推入|推到|塞入|塞进|嵌入|卡入|套到|套入|套在|套进|套上|穿到|穿入|压入|扣到",
    ),
    (
        "adjust",
        r"翻转|翻面|翻到|翻过|转正|调正|调整|调转|变换朝向|改变方向|改变朝向|变换方向|转为|转成|转到(?=[水平竖直朝])",
    ),
    ("aim", r"定位(?![套销板杆环座卡架片块台点孔尺工夹头垫挡槽])|对正|对齐|对准|对好|找正|就位|对中"),
    (
        "next",
        r"第[一二三四五六七八九十0-9]+(?:个|处|只|道|根|次|张|颗)?|此外|另外|另一(?:只|个|枚|件|处|端|侧|面)|再次|再一次|重新|另[行取拿]|改[放为]",
    ),
    (
        "walk",
        r"步行|徒步|行走|走到|走向|走过|往前走|向前走|往后退|后退|退后|走下|走上|走了?|前行|台阶|爬上|上楼梯|登上|通道|过道",
    ),
    ("turn", r"转身|转体"),
    ("bend", r"俯下身子?|俯身|弯下腰|弯腰|下蹲|蹲下(?:身)?|蹲到|单膝|双膝|跪下"),
    ("rise", r"起身|直起|直腰|站起|挺直|站直|起立"),
    ("sit", r"坐下|坐到|落座|入座|就座|坐定|坐好"),
    ("guide", r"目视引导|目光引导|视线引导|视觉引导|引导|看着"),
    (
        "inspect",
        r"目视(?:判断|确认|检查|判读|查看|核对|核实|观察|辨认)?|目测|目检|观察|看一眼|看清|查看|看看|核对|核实|确认(?!键|钮|按|开)|辨认|辨读|读出|读取|阅读|检查(?![台板工架表位员])|判断|查验|检视|判读|比对|(?<![查试])看(?!板|着)",
    ),
    ("decision", r"是否|有无|有没有|亮不亮|是不是|能否"),
    (
        "component",
        r"(?:操作杆|操纵杆|控制杆|按钮|开关|旋钮|按键|手柄|手轮|踏板|阀门)(?:的)?(?:塑料|橡胶|硅胶|金属|防护|保护|绝缘|密封|外)?(?:套|盖|罩|壳|帽|支架|组件|贴片|垫片|挡板|螺丝|弹簧)(?!到|在|上|进|入)",
    ),
    (
        "button",
        r"开关(?![壳帽座板机])|按钮(?![帽板组件])|按键|软键|踏板|踏键|扳机|(?<![关机])键(?!槽)|钮(?!扣)",
    ),
    ("handle", r"手轮|手柄(?![套盖])|操作杆|操纵杆|旋钮|旋柄|选[挡档]杆|拨杆|控制杆|换[挡档]杆"),
    (
        "activate",
        r"点按|点击|点选|点触|单击|轻点|轻触|触动|触按|按动|按压|压下|按下|点动(?=一|[0-9])|踩下|踩踏|踏下|扣动|扣下|拨动|拍下|触碰|(?<![检依])按(?![钮键])|踩(?!踏板)|扣(?=一|[0-9])|点(?=一[下次])",
    ),
    (
        "resist",
        r"解锁|解除锁定|啮合|脱开|脱离|附加压力|额外(?:压|施|用)力|阻力|精确控位|压入|拉出|拔出|上提|用力",
    ),
    ("cycle", r"来回|往返|往复|反复|双向|推拉|抬起|抬脚|抬回|下踩|回程|循环|一去一回|一推一拉"),
    ("repeat", r"重复|连续|连按|连踩|连扣"),
    ("lock", r"锁紧|扳松|扳紧|拧紧|拧松|紧固|旋紧|旋松|锁死|压紧|松脱"),
    ("force", r"施力|加力|短促|短程|短行程|短距离"),
    ("rotate", r"转动|旋转|转至|旋到|扭到|拨至|拨到|旋至|扳到|扳入|拧动|扳动|拨入|推至"),
    ("stroke", r"单向|单方向|一个方向|从左往右|从右往左|由左向右|从上向下|一次性"),
    (
        "work",
        r"划[一过开出]|划(?=线|[0-9])|画[一出]|敲印|敲击|压印|盖印|剪断|切断|划开|撕开|撕掉|扯断|撕去|扯开|撕下|揭开|揭掉|折叠|弯折|对折|打磨|研磨|锯削|锉削|刮削|刮去|刮掉|刷洗|滚压|擦拭|擦洗|[擦磨锉刷剪敲刮涂](?=[这它该过一了上下遍至两三四五六七八九十\d])",
    ),
)
_WORD = re.compile("|".join(f"(?P<{tag}>{exp})" for tag, exp in _GROUPS), re.IGNORECASE)
_SOFT = {"modifier", "digit", "measure", "grade", "batch"}
_RISK = {
    "neg",
    "automatic",
    "operator",
    "component",
    "quote",
    "rest",
    "next",
    "joint",
    "each",
    "bend",
    "walk",
    "decision",
    "force",
}
# Novel predicates must not be swallowed by the variable noun slots.
_UNBOUND = re.compile(
    r"拿|取|递|移|夹起|拆|切|夹紧|解开|放|扔|送|拉|推|翻|转|压|伸手|扳|提|抓|捏|夹住|拧|按|插|摆|走|复位|捡|锁|检|核|看|读|查|长按|穿过|打开|关上|还有|并且|另|再次|交给|停下|挂|写|甩|拣|靠|碰|触|拨|转动|数次|敲|锤击|划|撕|磨|剪|扫|擦|折|刷|刺|锉|刮|等待|加力|施力|失效|已持|仅|不得|否|没|不|规定|保持|松|离开|故障|手动|自动|机器|确认|循环|[。；，,:;!?！？\n]"
)


@dataclass(frozen=True)
class Pattern:
    text: str
    clean: str
    pos: tuple
    key: tuple
    skeleton: tuple
    starts: tuple
    ends: tuple


def canonical(text):
    chars = []
    positions = []
    for i, ch in enumerate(text):
        piece = unicodedata.normalize("NFKC", ch)
        if _SPACE.fullmatch(piece):
            continue
        for c in piece:
            chars.append(c)
            positions.append(i)
    while chars and chars[-1] in "。，,；;.!！?？":
        chars.pop()
        positions.pop()
    return "".join(chars), tuple(positions)


@lru_cache(maxsize=768)
def pattern(text):
    clean, pos = canonical(text)
    values = []
    starts = []
    ends = []
    key = []

    def add(value, a, b):
        values.append(value)
        starts.append(pos[a])
        ends.append(pos[b - 1] + 1)

    last = 0
    for m in _WORD.finditer(clean):
        for i in range(last, m.start()):
            add("，" if clean[i] in _BREAK else clean[i], i, i + 1)
        word = m[0]
        tag = m.lastgroup
        if tag not in _SOFT:
            if tag in _RISK:
                tag += "." + word
            if tag == "count":
                # Only the magnitude may change. Identifiers are not counts.
                tag += "." + re.sub("^" + NUM, "", word)
            key.append(tag)
            add("#" + tag, m.start(), m.end())
        last = m.end()
    for i in range(last, len(clean)):
        add("，" if clean[i] in _BREAK else clean[i], i, i + 1)
    return Pattern(text, clean, pos, tuple(key), tuple(values), tuple(starts), tuple(ends))


def _shape(entry):
    return tuple(u["code"][:1] if u["code"][0] in "APH" else u["code"][:2] for u in entry["units"])


@lru_cache(maxsize=1)
def library():
    data = json.loads(_PATH.read_text(encoding="utf8"))
    if data["version"] != VERSION or not data["entries"]:
        raise ValueError("内置参考库版本不符")
    exact = {}
    families = defaultdict(list)
    for e in data["entries"]:
        clean = canonical(e["text"])[0]
        if clean in exact:
            raise ValueError("内置参考原文重复")
        exact[clean] = e
        key = tuple(e.get("anchors", ()))
        if key and e["units"] and not e.get("conditional"):
            families[key].append(e)
    return exact, families


# Only relax a verb-like character in a governed noun slot. A bare verb,
# new action clause or operator remains an incompatible change.
_NOMINAL = re.compile(
    r"^(?:(?:装配|送料|校验|检测|检查|检验|质检|取样|取料|周转|回收|收纳|存放|排料|夹紧|锁紧|定位|折弯|备料|复位|读数|观测|压装)[板架筐盘台机柜桌口盒槽站区车箱轮座杆件头]|[磨压折夹刮扳拨推转拉切打锤铣冲锉研锁插擦检查控][杆头座机块板手口棒钳针刀轮销套片具床尺笔筒刷架台]|(?:压[力强]|电压|转速|拉力|刻度|扭矩|测量|检测|读数)值?|读数)$"
)
_NOUN_SLOT = re.compile(
    r"(?:#(?:pick|place|inspect|aim|held|return|adjust)|把|将|于|到|向|对|在|从|和|的|经|持|着|上|至|由|用|取|拿|[个件片枚只支根台张块])(?:轻质|备用|金属|塑料|绝缘|橡胶|[新旧薄小大])?$"
)


def _noun_slot(seq, start, end):
    left = "".join(seq[max(0, start - 3) : start])
    if not _NOUN_SLOT.search(left):
        return False
    word = "".join(seq[start:end]).strip("，")
    if len(word) < 1 or len(word) > 6:
        return False
    # A matching suffix may be outside the differing range, e.g. a tool head.
    for tail in ("", *seq[end : end + 1]):
        term = word + tail
        if term in NOUN_HEADS or _NOMINAL.fullmatch(term):
            return True
    return False


def _compatible(a, b):
    # Compare text only *between* corresponding anchors. A new noun, colour,
    # tool name, location or a measurement can change. An unmatched action,
    # negation, or clause cannot disappear into the alignment.
    ca, cb = a.skeleton, b.skeleton
    if not ca or not cb or max(len(ca), len(cb)) > 2 * min(len(ca), len(cb)) + 4:
        return None
    ops = SequenceMatcher(None, ca, cb, autojunk=False).get_opcodes()
    equal = 0
    anchors = 0
    for tag, start, end, left, right in ops:
        if tag == "equal":
            equal += end - start
            anchors += sum(x.startswith("#") for x in ca[start:end])
            continue
        for seq, i, j in ((ca, start, end), (cb, left, right)):
            chunk = seq[i:j]
            if any(t.startswith("#") for t in chunk):
                return None
            diff = "".join(chunk).strip("，")
            if len(diff) > 10 or (_UNBOUND.search(diff) and not _noun_slot(seq, i, j)):
                return None
    # For a lone anchor insist on enough matching surface context.
    weight = 2 * anchors
    score = (equal + weight) / ((len(ca) + len(cb)) * 0.5 + weight)
    minimum = 0.61 if anchors >= 3 else 0.67 if anchors == 2 else 0.77
    if not anchors or score < minimum or (anchors < 2 and equal < 4 and ca != cb):
        return None
    return score, ops


def _alignment(a, b, ops):
    pins = [(0, 0), (len(a.text), len(b.text))]
    for tag, i, j, k, l in ops:
        if tag != "equal":
            continue
        for u, v in zip(range(i, j), range(k, l)):
            pins.extend(((a.starts[u], b.starts[v]), (a.ends[u], b.ends[v])))

    def locate(p, start):
        if p == 0:
            return 0
        if p == len(a.text):
            return len(b.text)
        # Align punctuation boundaries to the corresponding side, even
        # when a newly supplied measurement precedes or follows the verb.
        lo = max((v for u, v in pins if u < p), default=0)
        hi = min((v for u, v in pins if u > p), default=len(b.text))
        here = [v for u, v in pins if u == p]
        if here:
            return min(here) if start else max(here)
        return lo if start else hi

    return locate


def _exact(a, b):
    from bisect import bisect_left

    def locate(p, start):
        i = bisect_left(a.pos, p)
        if start:
            return b.pos[i] if i < len(b.pos) else len(b.text)
        return b.pos[i - 1] + 1 if i else 0

    return locate


def _lookup(text):
    if not text or len(text) > _BOUND:
        return None
    b = pattern(text)
    if not b.clean or text.rstrip().endswith(("?", "？")):
        return None
    exact, families = library()
    e = exact.get(b.clean)
    if e is not None:
        return e, "exact", _exact(pattern(e["text"]), b)
    if not b.key or not any(x.split(".")[0] not in _RISK and not x.startswith("count.") for x in b.key):
        return None
    best = None
    second = 0
    for e in families.get(b.key, ()):
        a = pattern(e["text"])
        if a.key != b.key:
            continue
        hit = _compatible(a, b)
        if not hit:
            continue
        score, ops = hit
        if not best or score > best[0]:
            if best and _shape(best[2]) != _shape(e):
                second = max(second, best[0])
            best = (score, a, e, ops)
        elif _shape(best[2]) != _shape(e):
            second = max(second, score)
    if not best or best[0] - second < 0.09:
        return None
    _, a, e, ops = best
    return e, "structure", _alignment(a, b, ops)


def lookup(text):
    hit = _lookup(text)
    if hit is not None or not text or len(text) > _BOUND or text.rstrip().endswith(("?", "？")):
        return hit
    from .reference_frames import similar

    return similar(text)


def catalogue():
    """Read-only copy for the reference tab. No journal, preferences or model data."""
    entries, _ = library()
    return {
        "version": VERSION,
        "entries": [
            {k: value for k, value in e.items() if k not in ("anchors", "frame")}
            for e in entries.values()
        ],
    }
