"""Index paraphrases using physical roles present in reviewed operations.

The key describes physical roles in the user's text. A role has no code.
Only a set of independently phrased catalog operations with the same ordered
roles and unanimous card subtypes may supply a template. No numbers, tags from
the reference object, or reference-language descriptions enter a new row.
"""

import itertools
import re
from collections import defaultdict
from functools import lru_cache

from .actuation import _DEVICE
from .handling import _DEST, _HELD, _LIFT
from .reference_index import _GROUPS, _shape, library
from .semantic_facts import NUM, number
from .strokes import _BACK_FORTH, _FASTEN, _NEG_RESET, _RESET, _SHORT

_LIMIT = 160
# Derive the vocabulary from the production role lexicons. Conditions and
# nouns below guard against a verb inside a technical noun (e.g. 检查表).
_base = dict(_GROUPS)
_extra = {
    "held": _HELD.pattern,
    "pick": _LIFT.pattern + r"|分取|费力(?:地)?分出",
    "place": _DEST.pattern + r"|投进|投入|搁好|压在|安置在",
    "inspect": r"核查|目检|判定|判读|辨别|辨清|识读|分辨|读(?:完|数(?=是否))|读(?=显示|标签|屏|出|卡上|表上|信号|[“「])",
    "activate": r"扳动|拨回|手动拨|点触|点动(?=一次|一下)",
    "walk": r"倒退|步行|后退|迈步|走过|登上|上楼|下楼",
    "work": r"剥去|撕下|割开|刷(?=一|两|过)|刮去|刮过|冲点|做记号|盖章|扳(?=动|一|两)|掰(?:开|过|弯|一次)|折(?=一|成)|锤击|冲孔|擦除|抛光(?=一|表)|压印",
    "lock": r"固定住|夹紧(?!具)|扣紧|扣牢|紧固|扳松|拧松",
    "neg": r"推测|尚无|暂不|将要|需不需要|想要|即将|建议|疑似|拒绝|拟|预备|下次|本可|等到|计划",
    "spring": r"自复位|靠(?:自身)?弹力(?:复位|回弹|返回)|自动弹回",
}
_tokens = [
    (
        "batch",
        rf"每(?:装|放|取|做|加工|处理|生产|完成|检验|检查|检测|清点)?(?:完|满|好|过)?{NUM}(?:件|个|台|片|次|箱|套|批)",
    ),
    ("quote", _base["quote"]),
    ("component", _base["component"]),
    (
        "name",
        r"(?:打磨|抛光|切割|钻孔|磨削|冲压|装配|划线|检测|测量|检修|冲点|涂胶|贴标|贴膜|压合|剪切|打印|点胶|分拣|进料|分料|喷涂|制动|定位)(?:机|台|规|仪|工位|单|盘|表|针|架|器|线|件|座|板|孔|销|槽|箱|工装|盒)|(?:架上(?=.{0,14}[取拿提举拎])|存放架上|转架上)|(?:检测|质检|安检|检查|校验|装配|试验|测量|回收|抽检|目检|定位|固定|推拉|调节|夹紧|复位|压装|急停|点动|循环)(?:台|桌|室|架|机|工位|区|点|针|座|销|板|口|件|记录表|表|套|杆套|系统|请求)|(?:加热|控制|传动|冷却|点胶|供油|润滑|排气)系统",
    ),
    (
        "note",
        r"不(?:用|需|需要|必|要求)(?:再|精确|准确)?(?:重新定位|回位|回扳|移回|回到原点)|不(?:需要|用|需)额外(?:出力|用力|施力)|不分离地|不分开|不(?:离开|松手)|未曾?松手|[手脚]未离开|未离手|未放手|不改变方向|无需(?:重新)?对准",
    ),
    ("rate", _base["batch"]),
    ("handful", _base["grip"]),
    ("control", _DEVICE.pattern),
    ("returned", r"丢回|扔回|摆回|收回原|送还|交还原"),
    ("regrip", r"保持握持|保持(?:着)?(?:控制|抓握|夹持)|还(?:拿着|握着)|未松开"),
    ("touch", r"(?:已|已经)(?:在|套在|贴在|套好|接触|放在|就位|对准)|已经就位"),
    (
        "secure",
        r"(?:(?:短程|短距离|短行程|短促)(?:地)?(?:用力|施力|发力)?|(?:最后|末端)(?:用力|施力|发力))",
    ),
    ("reset", _base["reset"]),
    ("part", r"一去一回|来回|往复|往返|反复|双向|循环(?![泵管阀机箱线])"),
]
# Keep token roles unique even when adding vocabulary to the main index.
_seen = {key for key, _ in _tokens}
for _key, _expr in _GROUPS:
    if _key in _seen:
        continue
    _tokens.append((_key, _extra.get(_key, "") + "|" + _expr if _key in _extra else _expr))
_SCAN = re.compile("|".join("(?P<" + k + ">" + term + ")" for k, term in _tokens), re.IGNORECASE)
# A weak frame is never allowed to carry another predicate. Include temporal
# markers for branching, an independent position and a second actor.
_GAP = re.compile(
    r"执行|检查|检验|判别|辨认|检出|对照|校对|核验|目测|观察|戴上|取下|上交|领取|松脱|扭紧|清洁(?=一|了)|换手|接着又|中断|交接|从头|移开|放回|夹起|插入|核查|归回|归位|装上|收起|手动(?:开|关)|开合|关闭|开启|打开|启动设备|粘贴|一边|并行|二次|两次|另(?:行|外|一|取)|不|没|未|禁止|打算|停止|继续操作|单独操作|等待|代替|拒绝|独立施力|开机|人工介入|换用|使用|改用|折叠|安装|拆除|贴好|短按|长按|解开|旋开|剥开|翻开|手写|书写|上下料|系紧|滴入|打扫|移交|再动|试(?:图|着)|漏装|扫描|记录(?:下|到|一)|擦净|装配(?!线|区|板|台|桌|架|班|车)|分两|读出|读到|揉|拧|敲|拽|筛|剥|揿|撕|撬|扣上|拨动|挤出|翻动|压合|放松|放下|套回|贴紧|印上|转动|旋转|塌下|站起来|判断|分开|[放拿取走递夹抓推拉按翻擦切拧锯扫](?=[一两二三四五六七八九十0-9次])"
)
_BRANCH = re.compile(
    r"另外|另[一取拿]|再拿|改为|分别|依次|先后|同时|各自|换手|转交|交还|并行|暂存后|(?<![左右])各[取拿放按]|多次|多遍|若干|几次|几件|每种|(?:两个|两件|两只|两块)(?:不同|独立)|又将|左右手"
)
_OPERATOR = re.compile(r"(?:[左右双两]手(?!边)|另一(?:只)?手)")
_MORE = re.compile(
    r"另|第[二三四五六七八九十2-9]|再次|重[新复]定位|独立定位|换至|复测|校验点|测点|下一个|先放|暂放|再放|再次放|放好后|停稳后|已经放|改放"
)
_CONTROLS = {"control", "handle", "button"}
_REPETITION = re.compile(rf"(?<![每第])({NUM})(?:个(?:来回|往返|循环)|次|遍|趟|下(?![面层])|回|轮)")
_DRIVEN = re.compile(
    "阻力|附加力|克服|精确控|卡入|啮合|脱开|用力|加力|解锁|压入|上提|拉起|提起|拉出|锁止|卡位|附加压力|额外施力|额外压力|解除锁定|需要施压|脱离锁止"
)
_TOOL = re.compile(
    "笔|针|枪|刷|刮刀|扳手|锤|螺丝刀|剪刀|锉|滚轮|套筒|钳|刮板|冲子|印章|毛刷|锯|工具|规|量具|砂块|磨块"
)
_SEP = re.compile(r"[，、,。；;！!]")


def _split(text, at, previous):
    """Prefer the clause break to the verbal head; keep all offsets in input space."""
    stops = list(_SEP.finditer(text, previous + 1, at + 1))
    if stops:
        return stops[-1].end()
    return at


def _ranges(text, events):
    boundaries = [0] + [_split(text, b[1], a[1]) for a, b in itertools.pairwise(events)] + [len(text)]
    if any(l >= r for l, r in itertools.pairwise(boundaries)):
        return None
    return [(l, r) for l, r in itertools.pairwise(boundaries)]


def _result(text, names, spans):
    if len(names) > 5 or len(names) != len(spans):
        return None
    if any(not text[a:b].strip(" ，,。；;") for group in spans for a, b in group):
        return None
    return tuple(names), spans


def _simple(text, key, repeat=False):
    n = 2 if repeat else 1
    return _result(text, [key] * n, [[(0, len(text))] for _ in range(n)])


def _device(text, tags):
    if re.search("目视|核对|确认是否|定位后|另一个|有无|放回|装到|放置|握紧|接近|触摸开关外壳", text):
        return
    if not tags.intersection(_CONTROLS):
        return
    if not tags.intersection({"activate", "rotate", "resist", "pick", "insert"}) and not re.search(
        "扳|旋|踏|踩|推入|扭|拉起", text
    ):
        return
    if re.search("不存在|无须|无需|未进行|取消|没有|不需要|无法|无阻力|无额外", text):
        return
    if "pick" in tags and (
        not re.search("提起|拉起", text) or not re.search("档|挡|解锁|锁定|扳|拨动|旋至|旋转", text)
    ):
        return
    if "手动" in text and "自动" in text:
        return
    if _DRIVEN.search(text):
        if re.search("无阻力|无须|无卡位|无额外|无附加", text):
            return
        return _simple(text, "resisted")
    if any(number(m[1]) > 1 for m in _REPETITION.finditer(text)):
        if "spring" in tags or re.search("自复位|自动.*(?:回弹|复位|回位)|单方向|只需单向", text):
            return _simple(text, "spring-repeat", True)
        if _BACK_FORTH.search(text) or "拨回" in text:
            return _simple(text, "hand-return", True)
        return
    if "repeat" in tags or "part" in tags:
        return
    return _simple(text, "light-control")


def frame(text):
    """Extract a conservative, number-free key plus fresh, covering spans."""
    if not text or len(text) > _LIMIT or "\n" in text or _BRANCH.search(text):
        return
    if len(set(_OPERATOR.findall(text))) > 1:
        return
    raw = list(_SCAN.finditer(text))
    if not raw:
        return
    if re.search(
        "改为|切换至|替代|作废|原计划|取消|假设|并未|请勿|不要|原本|改由|代为|其实|实际上|并未发生|并非|旁边的人|另一人|乙方|工作人员甲|由他人",
        text,
    ):
        return
    residual = " ".join(
        text[a:b] for a, b in zip([0] + [m.end() for m in raw], [m.start() for m in raw] + [len(text)])
    )
    if _GAP.search(residual) or re.search(
        r"转(?:了|动了?)?(?:半|一整?|[0-9一二三四五六七八九十百]+)(?:度|圈|周)|描(?:一|线)|打(?:一|了)[下次]|返回.{0,6}米",
        residual,
    ):
        return
    if re.search(
        r"不(?:需要|用|需)额外(?:出力|用力|施力)|暂放|临时定位|单独定位|(?:落点|目标|位置|端|侧|处|槽|点|孔|线|上|里|内|中|外|前|后|面|处)定位.{1,25}(?:移放|移到|挪到|移至|送至|送到|摆到|放到|换到)",
        text,
    ):
        return
    tags = {m.lastgroup for m in raw}
    if tags.intersection({"neg", "automatic", "rest", "pass", "component", "receive", "turn", "guide"}):
        return
    if "each" in tags and not tags.intersection({"spring", "reset", "part", "cycle"}):
        return
    if "returned" in tags:
        tags.add("return")
    if (
        "work" in tags
        and ("part" in tags or "cycle" in tags)
        and "reset" not in tags
        and re.search("精确|准确|重新对准|单向|单程", text)
    ):
        return
    if "joint" in tags and not tags.intersection({"handful", "pick", "grip"}):
        return
    if "quote" in tags and (
        not tags.intersection(_CONTROLS | {"inspect"})
        or re.search("阅读|读|看清|观察", text)
        and "inspect" not in tags
    ):
        return
    if re.search(r"无(?:法|需|动作|操作)|尚待|并非|待(?:定|核实)|本次不|从.{1,8}手[中上里]接", text):
        return
    if "decision" in tags and "inspect" not in tags:
        return
    if tags.intersection(_CONTROLS) and not tags.intersection(
        {"work", "inspect", "walk", "place", "lock", "return", "bend", "sit", "adjust", "release"}
    ):
        if sum(m.lastgroup == "activate" for m in raw) > 1 and not tags.intersection(
            {"spring", "part", "cycle"}
        ):
            return
        if sum(m.lastgroup in _CONTROLS for m in raw) > 1 and "spring" not in tags:
            return
        return _device(text, tags)
    if not tags.intersection(
        {
            "pick",
            "handful",
            "walk",
            "inspect",
            "return",
            "bend",
            "sit",
            "next",
            "button",
            "handle",
            "control",
        }
    ):
        if (
            "place" not in tags
            and "reset" in tags
            and _RESET.search(text)
            and not _NEG_RESET.search(text)
        ) and (
            tags.intersection({"work", "rotate", "activate"})
            or re.search("冲|扳|扭|拧动|敲|划|压|拨|刮", text)
        ):
            return _simple(text, "accurate-return")
        if "place" not in tags and "insert" not in tags:
            if (
                _SHORT.search(text)
                and _FASTEN.search(text)
                and not tags.intersection({"reset", "rotate", "work"})
                and not re.search(r"转(?:了)?(?:一|半|1|两)", text)
            ):
                return _simple(text, "fasten-release")
            if (
                ("part" in tags or "cycle" in tags)
                and "work" in tags
                and "reset" not in tags
                and not re.search("精确|准确|重新对准", text)
            ):
                return _simple(text, "reciprocate")
            if (
                "work" in tags
                and ("stroke" in tags or re.search("一次|一下|一遍|一条|一道", text))
                and not _BACK_FORTH.search(text)
                and not tags.intersection({"force", "reset", "lock", "resist", "repeat"})
            ):
                return _simple(text, "stroke")
    # A localized fastening or loosening operation is independent of a
    # preceding target. It can be part of a returned-tool sequence.
    secure = bool(_SHORT.search(text) and _FASTEN.search(text) and "secure" in tags)
    if tags.intersection({"rotate", "reset", "repeat"}):
        return
    if not secure and tags.intersection({"force", "lock", "secure", "resist"}):
        return
    if secure and tags.intersection(
        {"part", "cycle", "work", "activate", "button", "handle", "control"}
    ):
        return
    if ("part" in tags or "cycle" in tags) and "work" not in tags:
        return
    if "activate" in tags and not tags.intersection(_CONTROLS):
        return
    if "walk" in tags and not re.search(rf"{NUM}\s*(?:米|m\b|步)", text):
        return
    if "walk" in tags and re.search("台阶|级|楼梯|上梯|转身|一边|返回|折回", text):
        return
    if "next" in tags and "return" not in tags:
        return
    if "aim" in tags and re.search("先.{0,18}(?:定位|对准).{0,14}再", text):
        return
    found = []
    held = False
    for m in raw:
        k = m.lastgroup
        if k in {"held", "touch"}:
            if not found:
                held = True
            continue
        if k in {"pick", "handful", "grip"}:
            if held:
                return
            role = "acquire"
        elif k in {"place", "insert", "waste"}:
            if k == "waste" and m[0].startswith(("废", "垃圾")):
                continue
            role = "land"
        elif k == "inspect":
            role = "view"
        elif k == "activate":
            role = "control"
        elif k == "walk":
            if m[0] in ("通道", "过道", "迈步"):
                continue
            role = "carry"
        elif k == "bend":
            role = "bend"
        elif k == "sit":
            role = "sit"
        elif k == "secure":
            role = "fasten-release"
        elif k == "work":
            role = "reciprocate" if _BACK_FORTH.search(text) else "stroke"
        elif k in {"return", "returned"}:
            role = "return"
        else:
            continue
        if found and role == found[-1][0]:
            if role == "bend" and m.start() - found[-1][1] <= 3:
                continue
            if (
                role == "land"
                and not _MORE.search(text)
                and re.match(
                    r"(?:移动|移送|移向|移至|移到|送到|送至)[^，,；。]{0,10}(?:上方|旁边|前方|附近|左边|右边|附近处)",
                    text[found[-1][1] : m.start()],
                )
            ):
                continue
            # Two synonymous observations of one proposition, not two tests.
            if (
                role == "view"
                and m.start() - found[-1][1] <= 3
                and not _SEP.search(text[found[-1][1] : m.start()])
            ):
                continue
            return
        found.append((role, m.start()))
    if not found or len(found) > 7:
        return
    roles = [k for k, _ in found]
    if "adjust" in tags and ("land" not in roles or "acquire" not in roles and not held):
        return
    if "decision" in tags and re.search("判定|判断|核查", residual):
        return
    if "rise" in tags and not tags.intersection({"bend", "sit"}):
        return
    if "sit" in tags and ("rise" not in tags or "读" in residual):
        return
    if "control" in roles and (_DRIVEN.search(text) or roles.count("control") > 1):
        return
    if tags.intersection(_CONTROLS) and "control" not in roles:
        return
    if "inspect" in tags and re.search(
        r"(?:核对|检查|检验|读数|目检)(?:记录表|记录单|结果表|卡片|标签纸|机|站|单|表格|清单|报告|平台|指导书|用的)",
        text,
    ):
        return
    if any(k in roles for k in ("reciprocate", "stroke")) and (
        "acquire" not in roles or "return" in roles and not _TOOL.search(text)
    ):
        return
    if roles.count("acquire") > 1 or roles.count("view") > 1 or roles.count("fasten-release") > 1:
        return
    if roles.count("carry") > 1 or "return" in roles[:-1]:
        return
    if "carry" in roles and len(re.findall(rf"{NUM}\s*(?:米|m(?!m)|步)", text)) != 1:
        return
    if len(roles) == 1 and roles[0] not in {"land", "view", "carry", "bend", "sit"}:
        return
    if "land" in roles:
        if re.search("拿到手|送到手里|递给|交给|再从|换成|改放", text):
            return
        if re.search("定位.{0,25}(?:再|又|重新|第二|复测|改放|转送)", text) and "return" not in roles:
            return
        if _MORE.search(text) and "return" not in roles:
            return
        if not held and "acquire" not in roles:
            return
        if (
            roles[-1] == "land"
            and re.search("移向|送往|送到上方|伸向", text[found[-1][1] :])
            and not re.search("放|置|插|落|目标|上方", text[found[-1][1] :])
        ):
            return
    spans = _ranges(text, found)
    if spans is None:
        return
    units = []
    intervals = []
    if "return" in roles:
        if (
            not _TOOL.search(text)
            or roles[0] != "acquire"
            or not set(roles).intersection({"stroke", "control", "reciprocate", "fasten-release"})
        ):
            return
        roles[0] = "tool"
    for i, k in enumerate(roles):
        if k == "return":
            intervals[0].append(spans[i])
            continue
        if k == "land" and units:
            # Route and ordinary targeting remain with acquisition; a test
            # or a distinct operation between them fixes a new placement.
            j = len(units) - 1
            if units[j] == "carry":
                j -= 1
            if j >= 0 and units[j] in {"acquire", "tool"}:
                intervals[j].append(spans[i])
                if units[j] == "acquire":
                    units[j] = "transport"
                continue
        units.append(
            ("held-target" if held and "acquire" not in roles else "new-target") if k == "land" else k
        )
        intervals.append([spans[i]])
    if "acquire" in units and len(units) == 1:
        return
    if not all(0 <= a < b <= len(text) for l in intervals for a, b in l):
        return
    return _result(text, units, intervals)


def signature(e):
    if not e.get("units") or e.get("conditional"):
        return
    t = frame(e["text"])
    if t:
        return ".".join(t[0])


@lru_cache(maxsize=1)
def index():
    """Conflicting labels disqualify the whole key, not just the minority."""
    groups = defaultdict(list)
    for e in library()[0].values():
        if e.get("frame"):
            groups[e["frame"]].append(e)
    out = {}
    for key, cases in groups.items():
        if len(cases) < 2:
            continue
        choices = {(_shape(e), tuple(u.get("repeat", "") for u in e["units"])) for e in cases}
        if len(choices) != 1:
            continue
        shape, repeat = next(iter(choices))
        if len(shape) != len(key.split(".")):
            continue
        if bool(any(repeat)) != (key.startswith(("spring-repeat.", "hand-return."))):
            continue
        out[key] = cases
    return out


def similar(text):
    query = frame(text)
    if not query:
        return
    roles, spans = query
    cases = index().get(".".join(roles))
    if not cases:
        return
    # Labels must already agree. Pick a single nearby citation solely to
    # make the decision easy to audit in the read-only catalogue.
    terms = set(itertools.pairwise(text))

    def proximity(e):
        other = e["text"]
        return sum(pair in terms for pair in itertools.pairwise(other)) / (len(text) + len(other))

    chosen = max(cases, key=proximity)
    shell = {"id": chosen["id"], "text": chosen["text"], "support": len(cases), "units": []}
    for u, ranges in zip(chosen["units"], spans):
        fresh = {"code": u["code"], "spans": ranges, "q": 1}
        if "类型" in u.get("facts", {}):
            fresh["facts"] = {"类型": u["facts"]["类型"]}
        if u.get("repeat"):
            fresh["repeat"] = u["repeat"]
        shell["units"].append(fresh)
    return shell, "structure", lambda pos, start: pos
