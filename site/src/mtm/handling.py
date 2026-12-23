"""Continuity of a manual transfer across clauses.

Distinguish custody from acquisition, and an intermediate path from a new
worksite. A join always retains both literal spans. Never infer a move merely
from the proximity of two nouns, or transport across a work/inspection break.
"""

from . import patterns as re

from .ledger import alias
from . import routing
from .professional import evidence_text as text
from .semantic import _NEW_GOAL, _merge, _set
from .semantic_facts import apply_facts, review
from .sequence import refers
from .continuity import compatible, ordered
from .qualifiers import classify as note, kind
from .units import combine, distinct_sites
from .roles import QTY, application_site

# Directional complements select a spatial reading. Grip, origin and end of
# control are separate pieces of evidence.
_LIFT = re.compile(
    r"(?:[提抬拿抱端捧拎搬]离(?!开|地面距离)|[取拿抓抄抽捏拣拾捡夹拎提抬托搬抱端捧舀捞攥捻拈掏摸挑扛挟拔揪摘](?:起|出|走|下|来)(?:来)?|"
    r"钳起|钳出|抓取|夹取|拾取|拿取|提取(?!记录|文件数据|数据|信息|参数|数值|代码|样本值)|捏取|捡取|拈取|取用|取走|捞取|掏取|搬运|"
    r"(?:捞|抓|拣|拿|取|兜|舀)一[大整满]?把|(?:拣|挑|捞|抽|抓|拿|取|夹|捏|捡|抱|捧|舀|端|拎|搬|抬)(?=一[台捆件只条片根张块卷副枚瓶支本套颗个把盒箱袋盘筐篮包桶]))(?!的|难度|距离|行程)"
)
_DEST = re.compile(
    r"(?:摆放|移送|移动|放置|平放|搬运|转移|[挪送贴摆放推塞插架靠安递挂套搬端捧托提抱移搁置装投丢撒抛扔铺运引夹扣嵌举落滑穿])"
    r"(?:至|进|到|入|于|上|在)|压到(?=.{1,12}(?:上|下|侧|末端|端|面|边|点|位|处|部|口|底))|移去(?=碰|接触|触|贴)|移向|送往|放下|搁下|摆下|递给|交给|送给|交到|还给|挂回|移回(?=.{1,10}(?:盒|盘|筒|袋|架|台|柜|箱|座|车|兜|工位|支架|槽|容器))|套上|套下去|套进去|套上去|穿进去|铺平|准确落在"
)
_DIRECTION = re.compile(
    r"(?:先|向前|向里|向内)?移了?[零一二两三四五六七八九十0-9.]+(?:厘米|毫米|cm|mm).{0,5}?(?:点|碰|落|移|靠|送)到|"
    r"(?:朝|沿|向|往)(?:[上下左右前后内外里]|身[旁边前侧]|自己|操作者|斜)[^，。；]{0,8}?(?:平移|移|挪|送|摆|搬|推|递|抬|伸出|端)"
    r"|(?:前|右|左|侧|下|上|横|后|内|外|平)移(?:动|了|至|到|[零一二两三四五六七八九十0-9])"
)
_ALIGN = re.compile(
    r"(?:[对找](?:齐|中|准|正|好|位)|定位|瞄准|调正|就位|对着|套好|贴合|铺平|摆正)"
)
_HELD = re.compile(
    r"(?:保持抓握|保持握持|手[中心里上]|手掌[里中]|掌心|握有|握持着?|手持(?!式)|提着|拿在手|夹在手|握在手|[端抓捏拿捧握攥提抱托拎夹持]着|持有|"
    r"(?:已(?:经)?|原(?:先|来)|仍然?|一直|始终|早已|还|正)(?:用)?(?:[左右双]手)?(?:抓|握|持|拿|攥|夹|捏|托|拎|提|端|捧|抱)(?:住|好|牢|稳|紧|着|有|在)?|"
    r"(?:还|仍然?|已(?:经)?)?在[左右双]手(?:里|中|上|$)|(?:捏|握|夹|抓|托|拿|攥)住的)"
)
_SOURCE = re.compile(
    r"(?<![遵跟听顺])(?:从|由)(?![左右双]手|操作|人员|设备|机器|工人|人工|自动|[上下前后内外左右]向|这时|此时|此处开始|此开始)"
)
_CARRIER = re.compile(
    r"(?:端|抬|舀|搬|抱|托|递|运|拎|提|捧|挪|移送|转移|拿|扛|送|夹|取)(?:至|往|到|入|进|出|起|来|给|向|上|下)"
)
_ACTIVE = re.compile(
    r"目检|检查|核实|确认|目视|触发|按动|按下|操作(?!卡|票|单|表|盘|板|台|区|架|面|指引|手册|指导书|说明书|规程|人员|员|者|工(?!具))|打开|向下压|压下|转动|旋转|旋紧|拧|拧紧|锁紧|夹紧|折弯|撕|剥|推拉|往返|来回|打磨|敲|锤击|装配(?!桌|台|架|工位|位|工序|线上|线边|线$|盘|车间|区|托盘|料盒|板|垫|案|槽|座|夹具|治具|工装|孔|箱|容器)|切断|单向|逐个|依次|[来回]拨|翻开|摇动|对折|切开|刷(?!子?$)|点击|擦拭|弯腰|站起|下蹲|走到|步行"
)
_RELEASE = re.compile(
    r"(?:松手|撒手|脱手|放手|放开手|松开手|交给|交到|递给|离手|放下|搁下|回到原位|归位|放回|挂回|中断|暂停|停顿)"
)
_RESTART = re.compile(
    r"重新|又(?:一次|将|把|移|放|搁|取|送)|另(?:行|外|一)|再次|改放|改送|第二[个处次]|新的?位置|新目标|分开(?:操作|进行)|另一个|独立|单独|暂存(?!箱|台|盘|处|区|位|架|盒|筐|槽)|未松手又"
)
_APPROACH = re.compile(
    r"上方|下方|前方|开口处|跟前|附近|旁边|正上|正下|身前|胸前|面前|外侧|内侧|靠近|边缘|入口|近旁|距.{0,12}处|对准|对齐|靠近|移向"
)
_PRONOUN = re.compile(
    r"^(?:其(?!他)|它们?|这(?:个|只|件|块|枚|片|根|条|支)|该(?:物|件|零件|部件|工件|产品|物体)|此件|上述(?:部件|零件|物体)|同一(?:件|只|个))"
)
_SRC_ONLY = re.compile(
    r"(?:[左右双]手)?(?:先|然后|再|又|随后)?(?:从|由)(.{1,26}?(?:上|中|下|里|处|内|边|旁|方|面|旁边|低处|高处|前|后|侧|尽头|端部|入口|出口|末端|顶端|底部|顶部|位置|身边|面前|旁侧|手中|手里))(?:再|又|先|直接)?$"
)
_SUPPORT = re.compile(
    r"保持|仍|一直|已经?|原来|原本|本来|起初|手[里中心]|在[左右双]手|手持|握有|[端抓捏拿捧握攥提抱托拎夹持]着|持有"
)
_NOUN = re.compile(
    r"^(?:该|此|这|那|上述|同一|仅|已|仍|手[中里上]的|一|个|枚|只|片|张|支|件|块|根|条|套|卷|颗|把|粒|包|袋|箱|盘|组|两个|小心|直接|轻轻|慢慢|就|着|的)+"
)
_HAND_ONLY = re.compile(
    r"^(?:[左右双两]手|手|其|它|工人|操作者|操作人员|操作员|将|把|并|由|仍|的|先|再|手中|手里|已|已经|握着|拿着|拿在|还|同一|最初|原来|稳稳|紧紧|正|用|牢牢|接着|随后|然后|把它|保持|一直)+$"
)


def _remove_note(q):
    return "，".join(x for x in q.split("，") if not kind(x))


def _held_name(q):
    m = _HELD.search(q)
    if not m:
        return ""
    if front := re.match(
        r"(.{2,16}?)(?:已|仍|一直|始终|已经|原本|早已)?在(?:夹持|捏着|握着|手持|拿着|攥着)(?:它|其)?的[左右双]手(?:里|中|上)?$",
        q,
    ):
        return front[1]
    left, right = q[: m.start()], q[m.end() :]
    right = re.sub(
        r"^(?:着|住|稳|好|有|在|的|了|的那|心|手心|里|中|上|已|[左右双]手|[握攥抓捏拿托提]着|拿在)+",
        "",
        right,
    )
    left = re.sub(
        r"(?:已经?|仍然?|一直|还|抓住|握在|攥在|捏在|拿在|仍在|在|把|将|正|始终|保持|的)+$",
        "",
        left,
    )
    for value in (right, left):
        value = re.split(r"沿|向|往|[，,]|把|将|先|接着|然后|直接", value)[0]
        if value and len(value) <= 24 and not _HAND_ONLY.fullmatch(value):
            return value
    return ""


def _condition(a, ledger):
    """A completed hold is a state. Do not silence an accompanying predicate."""
    q = text(a)
    from .instruments import _HEAD

    if receipt(q):
        return False
    # A preceding hold does not turn an independent, typed stroke into a
    # possession note when revisiting the row after a later clause.
    if a["actionFamily"] == "Z" and a["parameters"].get("类型"):
        from .strokes import independent

        if independent(q):
            return False
    # A possessive form places the item between the operator's fingers.
    # It does not describe moving the item there.
    if m := re.fullmatch(
        r"(?:把|将)?(?:原本|已|早已|原来)?(?:握|夹|捏|攥|拿|托|扣|提)(?:持)?在(?:[左右双]手|手)?(?:手里|里|中|掌中|掌心|指间|指缝间|两指间|拇指和食指之间|手指间)(?:的|的那)([^，。；]{1,14})",
        q,
    ):
        if (
            not _DEST.search(m[1])
            and not _ACTIVE.search(m[1])
            and not _LIFT.search(m[1])
        ):
            a.update(
                object=routing.clean(m[1]),
                target="",
                heldConfirmed=True,
                linkBasis="说明物件已在手中，无额外取物",
            )
            for e in ledger.linked(a):
                e.update(standalone=False, relation="持续保持")
            return True

    if (
        (tool := _HEAD.search(q))
        and tool.end() == len(q)
        and re.fullmatch(
            r"(?:使用|用)(?:[左右双]手|手[里中上])(?:原有|已[有握拿]|握好|握住|已拿好|正握着|拿着|已有|原来|本来)(?:了|着|好|的|在){0,3}[^，。；]{1,14}",
            q,
        )
        and not _ACTIVE.search(q[: tool.start()])
    ):
        for e in ledger.linked(a):
            e.update(standalone=False, relation="持续保持")
        a["linkBasis"] = "注明工具原已在手，未描述新的控制动作"
        return True
    if (
        not _HELD.search(q)
        or not _SUPPORT.search(q)
        or re.search(
            r"[，；。]|用力|打开|锁|折|扭|转|推|拧|拉动|推动|向[上下左右前后]|松开|送|移|翻|抵|施力|敲|刮|摆|插|调整|按下|单独|旋|拿起|取出|压[下紧入]|夹紧|扫码|取下|打字|划|擦|剪",
            q,
        )
        or _ACTIVE.search(q)
        or _LIFT.search(q)
        or _DEST.search(q)
        or _ALIGN.search(q)
    ):
        return False
    if not _held_name(q) and not re.search("保持|还|仍|已|一直", q):
        return False
    events = ledger.linked(a)
    if any(
        e["actionConcept"] in ("inspect", "control", "force", "deform", "body")
        and e["standalone"]
        and e["originalVerb"]
        and not re.search("手持|持有|握着|拿着|已握", e["originalVerb"])
        for e in events
    ):
        return False
    for e in events:
        e.update(standalone=False, relation="持续保持")
    a["heldConfirmed"] = True
    if (name := _held_name(q)) and (
        not a["object"] or a["object"].removeprefix("着") == name
    ):
        a["object"] = name
    a["linkBasis"] = "原文交代已有持物状态，未见新的取得动作"
    return True


def _assign(a, family, verb, basis):
    if a["actionFamily"] != family:
        a["parameters"].pop("类型", None)
        if family == "P":
            for key in ("重量kg", "重量档", "抓取", "难搬"):
                a["parameters"].pop(key, None)
        _set(a, family, verb, "A01" if family == "A" else "P01")
        apply_facts(a, text(a))
        if a["evidence"] != "uncertain":
            a["evidence"] = "uncertain"
        a["assumptions"].append(basis)
    a["linkBasis"] = basis


# A colleague's hand in a source slot does not describe the current
# operator's pre-existing control. A hand-off between the worker's own hands
# is handled separately by composition.handover.
_DONOR = re.compile(
    r"(?:从|由)(?:货|进料|出料|传递|传送|转运|交接|配料|移交|接料|下料|交货|作业)口$|(?:从|由|向)(?![左右双]手|手[中里上]|自己)[^，。；]{1,18}?(?:手中|手上|手里|手边|那里|那儿|处|身边|这里|跟前|旁边)$"
)
_RECEIVE = re.compile(
    r"(?:接过|接回|接住|接下|接到|接来|接收|接取|领到|领取|接(?=一[件个片支枚本盒卷根把只条箱块袋瓶盘套批台]))(?!电|头|信号|故障|警告|指令|通知|信息|要求|任务|异常|电话|报警|接触|位置|待命)"
)
_CARRY_FROM = re.compile(
    r"(?:把|将)(?:位于|在|放在|摆在|放置在)?[^，。；]{1,14}(?:上面|底部|旁边|上|里|边|内|中|间|旁|前|侧|下)(?:放置|摆放|存放|搁着|放着|摆着|放好|装着|取到)?(?:的|重[0-9.]+(?:kg|公斤|克|千克|g)的)[^，。；]{1,24}?(?:提|抬|搬|端|抱|扛|拎|捧|托|拿|夹|捏)(?:出|到|上|进|至|入|起)",
    re.I,
)


def receipt(q):
    if not (m := _RECEIVE.search(q)):
        return False
    lead = q[: m.start()]
    return bool(
        (
            _DONOR.search(lead)
            or not lead
            or re.fullmatch(
                r"(?:再|先|工人|操作员|操作者|操作人员|[左右双]手|伸手|手|随即|接着|接下来|随后){1,4}",
                lead,
            )
        )
        and not re.search(r"换手|交接到|从[左右]手|[左右]手.{0,10}递给[左右]手", q)
    )


def _acquire(a, ledger, basis):
    _assign(a, "A", "拿取", basis)
    a["heldConfirmed"] = False
    a["method"] = a["method"].replace("已持有", "").strip("、")
    for e in ledger.linked(a):
        if e["executionStatus"] == "完成" and (
            e["actionConcept"] == "acquire" or _RECEIVE.search(e["quote"])
        ):
            e.update(standalone=True, relation="独立动作", actionConcept="acquire")


_LOCATION_NP = re.compile(
    r"(?P<verb>放置?|摆放?|搁|平放|存放|堆放|挂|装|贴|卡|插|安放|插放|套|压|夹|收)(?:在|于|入|至|进|到)(?P<source>[^，。；的]{1,14})的"
    r"(?P<part>[\w.·-]{1,28})"
)


_LIFT_OFF = re.compile(
    r"(?:先|随后|然后|用手|徒手|[左右双]手|直接|将|把|轻轻|轻松|顺手|容易地|从.{1,8}[上里中]){0,4}"
    r"(?:取下|拆下|摘下|卸下|拿掉|拔下|拎下|拿下)(?:了)?(?P<item>[^，。；]{1,20})"
)


def _free_pickup(a, ledger):
    # A detachable item can be lifted off without a separate release
    # stroke. Require positive grip evidence, never infer this from 拆 alone.
    if a["actionFamily"] not in ("Z", "") or len(a["fragments"]) != 1:
        return False
    q = text(a)
    m = _LIFT_OFF.fullmatch(q)
    if not m or not re.search(
        r"轻松|随手|轻轻|便于|易于|好拿|好抓|容易|松放|松搁|未固定|松置|不需施力|无需用力",
        q,
    ):
        return False
    if re.search(
        r"锁|紧|扳|撕|拧|卡住|钳|扭|压|敲|旋|剥|工具|螺|强行|克服|粘|粘合|胶带|粘贴|再|然后|并|(?:施力|用力)(?!的)",
        q.replace("无需用力", "").replace("不需施力", ""),
    ):
        return False
    part = re.sub(
        r"^(?:(?:便于|易于|容易|方便|好)(?:摘取|摘下|抓取|拿取|拿起|提起|抓|拿|取下|拿下|取)的|松放的|松置的|未固定的)",
        "",
        m["item"],
    )
    if not part or _DEST.search(part):
        return False
    a.update(object=routing.clean(part))
    _acquire(a, ledger, "可直接抓取或取下，核实有无单独解脱、施力动作")
    for e in ledger.linked(a):
        if e["executionStatus"] == "完成":
            e.update(standalone=True, relation="独立动作", actionConcept="acquire")
    return True


_MANUAL_RETURN = re.compile(
    r"(?:操作员|工人|搬运员|检验员|装配工|[左右双]手|再|随后|手动|用手|亲自|人工){0,3}(?:把|将)"
    r"(?P<item>[\w-]{1,12}?)(?:沿着?[\w-]{1,8})?(?:手动|向后|往后|向前|轻轻)?(?:送回|推回|退回|拉回|移回)(?:到|至)?"
    r"(?P<site>原位|起始位置|起点|初始位[置]?|原点|原处|原来的位置|待机位|原站位)"
)


def manual_return(q):
    ret = _MANUAL_RETURN.match(q)
    if ret and not re.search(
        r"手柄|阀|开关|杆|旋钮|按钮|踏板|取|放|拿|抓|压|转动|扳动|夹住|移至|随后|然后|再|未|不|没有",
        ret["item"],
    ):
        return ret
    return None


def prepare(actions, ledger):
    """Recognize implicit source-to-site moves and initial control evidence."""
    for ix, a in enumerate(actions):
        if (
            a["actionFamily"] not in ("A", "P", "", "Z")
            or a["parallelGroup"]
            or a.get("manualFields")
            or a.get("actor") == "机器人"
            or note(a)
        ):
            continue
        if (
            not a["actionFamily"]
            and (ret := manual_return(text(a)))
            and ret.end() == len(text(a))
        ):
            a.update(object=ret["item"], target=ret["site"])
            _assign(a, "P", "移回", "原文以物件为对象移回已知位置，核实此前是否已持有")
            for e in ledger.linked(a):
                if e["actionConcept"] == "unknown":
                    e.update(
                        standalone=True, relation="独立动作", actionConcept="place"
                    )
            continue
        if (
            not a["actionFamily"]
            and (
                item := re.fullmatch(
                    r"(?:[左右双]手|再|接着|随后|接下来)?(?:提取|取起|拣取)([\w-]{1,18})",
                    text(a),
                )
            )
            and not _ACTIVE.search(item[1])
            and not _DEST.search(item[1])
            and not re.search(r"数据|信息|参数|代码|数值|信号|文件|读数", item[1])
        ):
            a["object"] = routing.clean(item[1])
            _acquire(a, ledger, "原文为物件的提取，暂按取得控制权，核实目标位置")
            continue
        if (
            (
                aim := re.fullmatch(
                    r"(?:[左右双]手)?(?:将|把)?(?:当前|已经?|始终|一直|仍然?|正){0,3}(?:[左右双]?手[里中上]|拿着|夹着|捏着|托着|握着|捧着|端着)的"
                    r"([\w-]{1,12}?)(?:先|再)?(?:向|朝|往)([\w-]{1,10}?)(?:移近|靠近|移动|移去)?",
                    text(a),
                )
            )
            and not _ACTIVE.search(text(a))
            and re.search(
                r"移动|移去|移近|靠近", ledger.segments[a["segmentIds"][0]]["text"]
            )
        ):
            a.update(object=aim[1], target=aim[2], heldConfirmed=True)
            _assign(a, "P", "移向", "初始已持物，过程中的接近位置保留为中间目标")
            continue
        # Some storage nouns end in a syllable shared with the pickup
        # verb. Prefer the complete result complement following that noun.
        if (
            a["actionFamily"] == "A"
            and (
                storage := re.match(
                    r"^(?:[左右双]手)?(?:从|由)([\w-]{1,12}(?:夹|钳|抓手|吊钩|卡扣))(取下|取出|取走)([\w-]{1,12})(?:，|$)",
                    text(a),
                )
            )
            and a["object"] == storage[2][-1] + storage[3]
        ):
            a.update(origin=storage[1], object=storage[3])
        if _free_pickup(a, ledger) or a["actionFamily"] == "Z":
            continue
        q = _remove_note(text(a))
        if not q:
            continue
        if (
            (
                carry := re.fullmatch(
                    r"(?:后|随后|然后|接着|直接|拿着|[左右双]手)?(?:将|把)?"
                    r"(?:原先|早已|一直|仍然?|已经?|原本|当前|仍在){0,3}(?:在[左右双]?手(?:里|中|上)|[左右双]?手(?:里|中|上)|拿着|持着|捧着|握着|端着|托着)的"
                    r"([\w-]{1,15}?)(?:直接|一并|顺手)?(带|携带|送|拿|搬)(?:到|往|至|向|去)([\w-]{1,14})",
                    q,
                )
            )
            and not _ACTIVE.search(carry[3])
            and not _LIFT.search(carry[3])
        ):
            a.update(object=carry[1], target=carry[3], heldConfirmed=True)
            _assign(a, "P", "移送", "已有持物状态，只改变物件位置，不再取得")
            continue
        if (
            move := re.fullmatch(
                r"(?:随后|再|接着|接下来|然后|又|将其|把它|继续|直接|另行)*(换到)([^，。]{1,24}?)(?:(?:单独|独立|重新|另行)?定位)?",
                q,
            )
        ) and application_site(*move.groups()):
            a["target"] = move[2]
            _assign(a, "P", "移到", "更换使用点，核实持物及独立定位")
            continue
        # Distinguish a storage site inside a relative clause from the
        # actual delivery target. Only accept a fresh acquisition as governor.
        first = q.split("，")[0]
        if (
            (pickup := _LIFT.search(first))
            and (np := _LOCATION_NP.fullmatch(first, pickup.end()))
            and not _DEST.search(np["part"])
        ):
            a.update(object=routing.clean(np["part"]), origin=np["source"], target="")
            _acquire(a, ledger, "前置处所说明物体原来所在的位置，当前动作取得该物")
            continue
        if (
            pickup
            and (
                topic := _LOCATION_NP.fullmatch(
                    re.sub(
                        r"(?:由|让|被|是由|现在由|要由)(?:[左右双]手|两手|操作[工员者]|工人|作业员)(?:先|直接)?$",
                        "",
                        re.sub(r"^(?:把|将)", "", first[: pickup.start()]),
                    )
                )
            )
            and not _HELD.search(first)
        ):
            part = re.sub(
                r"^(?:(?:重|重量|净重)?(?:约)?[0-9.]+\s*(?:kg|g|公斤|千克|克)的?)",
                "",
                topic["part"],
                flags=re.I,
            )
            a.update(object=routing.clean(part), origin=topic["source"])
            if (
                a["target"]
                and "的" in a["target"]
                and (part in a["target"] or topic["source"] in a["target"])
            ):
                a["target"] = ""
            if not first[pickup.end() :].strip("来起后了"):
                _acquire(a, ledger, "承载位置修饰被取物，尚未发生新的放置")
                if len(a["fragments"]) == 1:
                    continue
        # A fronted recipient is a destination, not part of the noun.
        # Leave work on a different item in the receiving hand independent.
        from .custody import _TO_HAND

        if a["actionFamily"] == "A" and (to_hand := _TO_HAND.search(q)):
            shortened = _TO_HAND.sub("", a["object"])
            if shortened and shortened != a["object"] and not a["target"]:
                a.update(object=shortened, target=to_hand["receiver"])
        routing.direct_origin(a, first)
        if receipt(q):
            if m := _RECEIVE.search(q):
                src = q[: m.start()]
                if _DONOR.search(src):
                    a["origin"] = src[1:]
                part = re.split(
                    _DEST, q[m.end() :].lstrip("来").split("，")[0], maxsplit=1
                )[0]
                if (
                    part
                    and len(part) <= 20
                    and not _ACTIVE.search(part)
                    and not a["object"]
                ):
                    a["object"] = routing.clean(part)
            _acquire(a, ledger, "从他人处接收物体，核实是否由同一人员双手交接")
            continue
        path = routing.route(q.split("，")[0])
        if path:
            obj, source, site = path
            if obj and not _ACTIVE.search(obj) and not _HELD.search(q):
                from .custody import continued_route

                if ix and continued_route(actions[ix - 1], a, ledger, obj, source):
                    a.update(
                        object=actions[ix - 1]["object"],
                        origin=source,
                        target=site,
                        heldConfirmed=True,
                    )
                    _assign(
                        a,
                        "P",
                        "移放",
                        "前一目标与本段起点一致且原文明示持续持有，不再取得控制权",
                    )
                    continue
                a.update(object=obj, origin=source, target=site)
                if routing.in_control(
                    actions[max(ix - 5, 0) : ix], a, obj, q, _HELD, _held_name
                ):
                    _assign(a, "P", "移放", "前序已明确持有同一件，来源只表示移动起点")
                    a["heldConfirmed"] = True
                else:
                    _acquire(
                        a,
                        ledger,
                        "物件位于明确支承面，取送到另一位置，核实此前是否已经持有",
                    )
                continue
        if (
            _CARRY_FROM.search(q)
            and not _HELD.search(q)
            and not re.search(
                "齿轮|铰链|手轮|槽内滑动|沿着|导轨|未离开|一直握|保持控制", q
            )
        ):
            _acquire(a, ledger, "从明确支承面拿起并搬走，核实是否事先持物")
            continue
        phrases = q.split("，")
        if (
            len(phrases) > 1
            and _SEIZE.search(phrases[0])
            and _RAISE.fullmatch(phrases[1])
            and not re.search(
                "原有|原来|先前|先已|已经?|一直|始终|仍|拿着|握着|持有", phrases[0]
            )
        ):
            _acquire(a, ledger, "首次抓握后提离支承面，按同一控制过程合计")
            continue
        if _condition(a, ledger):
            continue
        # A face is an orientation, not a destination. It must be
        # distinguished from a real surface named as the final target.
        if (
            a["actionFamily"] == "A"
            and a["target"] in ("正面", "背面", "反面", "正", "反", "底面")
            and _LIFT.search(q)
            and not _DEST.search(q)
            and re.search(
                r"(?:翻|转|调)(?:到|至|成|为)?(?:正面|背面|反面|底面)(?:朝|向)[上下左右内外前后]$",
                q,
            )
        ):
            a["method"] = "、".join(filter(None, (a["method"], q.split("，")[-1])))
            a["target"] = ""
        dest, travel = _DEST.search(q), _DIRECTION.search(q)
        lift = _LIFT.search(q)
        if lift and a["object"] in ("", "起", "出", "下", "来", "走", "件"):
            tail = q[lift.end() :].split("，")[0]
            part = re.split(_DEST, tail, maxsplit=1)[0]
            part = re.split(_ALIGN, part, maxsplit=1)[0]
            part = re.sub(r"(?:然后|直接|同时|并|再|一起|随即|立刻|立即)$", "", part)
            if (
                part
                and len(part) <= 22
                and not re.fullmatch(QTY, part)
                and not re.search(
                    r"另|跟|与|而|从|[左右双]手|然后|为|后将|以便|拿起|仍|再", part
                )
            ):
                a["object"] = routing.clean(part) or a["object"]
        # A resultative pickup verb sometimes remains inside the patient
        # extracted for the placement (将…抱起放到). Reconstruct only the
        # exact object of a fronted disposal, not a following fresh patient.
        if lift and (
            front := re.search(
                r"(?:把|将)([^，。；]{1,16}?)(?:直接|轻轻|一起|小心|一把|整个|整体)?$",
                q[: lift.start()],
            )
        ):
            part = front[1]
            if not re.search(
                "从|再|已|另外|转向|沿着|朝|向上|取|提|拿|松手", part
            ) and (
                refers(part)
                or a["object"]
                in ("", "其", "它", "起", "出", "下", "来", "走", part + lift[0])
                or a["object"].startswith(part + lift[0])
            ):
                a["object"] = part
        if (
            a["object"].startswith("着")
            and re.search(r"(?:将|把)(?:它|其|该件|该零件)", q)
            and a.get("objectId")
        ):
            a["object"] = a["object"][1:]
        if dest and dest[0] in a["object"] and (not lift or lift.end() < dest.start()):
            noun = a["object"].split(dest[0], 1)[0]
            if noun and noun in q[lift.end() if lift else 0 : dest.start()]:
                a["object"] = noun
        grip = _HELD.search(q)
        if grip and (
            dest and dest.start() < grip.start() or lift and lift.start() < grip.start()
        ):
            grip = None
        origin = _SOURCE.search(q)
        carry = _CARRIER.search(q)
        from_source = bool(
            origin
            and carry
            and 0 < carry.start() - origin.end() < 38
            and not re.search(
                r"自动|手里|手中|滑道|导轨|滑轨|铰链|铰接|夹持中|原处|当前位置|此位置|该位置|沿|一直握|仍然?握",
                q,
            )
        )
        if (
            not grip
            and not lift
            and dest
            and dest[0] in ("交到", "递给", "交给", "送给")
            and a["actionFamily"] in ("P", "")
        ):
            from .semantic import HAND

            receiver = q[dest.end() :]
            if (
                receiver
                and not re.fullmatch(HAND, receiver)
                and not re.search("另[一只]*手|换手|交给自己|另一侧手|那只手", receiver)
            ):
                _assign(a, "P", "移交", "实物递交至外部接收者，复核移交前的持物状态")
                for e in ledger.linked(a):
                    if (
                        e["actionConcept"] == "transfer"
                        and e["executionStatus"] == "完成"
                    ):
                        e.update(standalone=True, relation="顺序执行")
        if lift and not grip and re.search("交给|交到|递给", q):
            for e in ledger.linked(a):
                if (
                    e["actionConcept"] == "transfer"
                    and _LIFT.search(e["quote"])
                    and e["executionStatus"] == "完成"
                ):
                    e.update(
                        standalone=True, relation="独立动作", actionConcept="acquire"
                    )
        if dest and not a["target"]:
            target = q[dest.end() :].split("，")[0].strip("了的")
            if (
                target
                and target not in ("去", "来", "去后", "到", "了", "正", "好", "住")
                and len(target) <= 24
                and not _ACTIVE.search(target)
                and not _LIFT.search(target)
            ):
                a["target"] = target
        controlled = routing.held_before(q, dest or travel) if grip else ""
        if controlled and not (lift and lift.start() < grip.start()):
            a["object"] = controlled
        if (
            grip
            and (dest or travel)
            and not (lift and lift.start() < grip.start())
            and (controlled or not _ACTIVE.search(q))
        ):
            _assign(a, "P", "移放", "已有持物证据，按随后的移送或定位判断")
            a["heldConfirmed"] = True
            for e in ledger.linked(a):
                if (
                    e["actionConcept"] == "hold"
                    and (_DEST.search(e["quote"]) or _DIRECTION.search(e["quote"]))
                    and e["executionStatus"] == "完成"
                ):
                    e.update(standalone=True, relation="独立动作", actionConcept="move")
        elif (
            from_source
            or (
                lift
                and not re.search(
                    r"退回|仍握|仍拿|从手[中里]|在手[中里]|直接按|单独|松开|取样|测量|检查|滑动|操作手柄|按下",
                    q,
                )
            )
        ) and not grip:
            if not a["actionFamily"] or (
                a["actionFamily"] == "P" and (from_source or lift)
            ):
                _assign(
                    a,
                    "A",
                    "拿取",
                    "物体离开来源再移送，暂按连续取得控制权，核实初始持有状态",
                )
        elif (
            (dest or travel)
            and not _ACTIVE.search(q)
            and not lift
            and not re.search(
                "捏住|松开|固定|开关|按钮|装置自动|按压|送丝|压力|退回|取下|扎紧|推到底",
                q,
            )
        ):
            if not a["actionFamily"]:
                _assign(
                    a, "P", "移放", "有明确移动方向或落点，先按移放候选，核实是否已持物"
                )
    # A control state may be contained in a segment that also expressed an
    # independent move. A lexical hit inside that same state is still a state.
    for group in ledger.by_id.values():
        held_spans = {
            tuple(e["evidenceSpan"])
            for e in group
            if e["actionConcept"] == "hold"
            and not e["standalone"]
            and not _ACTIVE.search(e["quote"])
            and not _DEST.search(e["quote"])
            and not _DIRECTION.search(e["quote"])
        }
        if held_spans:
            for e in group:
                if (
                    e["actionConcept"] in ("tool", "acquire", "place")
                    and not _LIFT.search(e["quote"])
                    and not re.search(
                        "再|随后|然后|接着|独立|另外|同时|取下|拿下|取一", e["quote"]
                    )
                    and tuple(e["evidenceSpan"]) in held_spans
                    and _HELD.search(e["quote"])
                ):
                    e.update(standalone=False, relation="持续保持")
    from .custody import resolve

    resolve(actions, ledger)
    return actions


def _name_compatible(a, b, y):
    # An explicit patient takes precedence over an inferred ID carried by
    # a classifier. Require exact names or a corroborated class reference.
    front = re.search(r"(?<![一两整满大])(?:把|将)([^，。]{1,22})", y)
    if not front:
        return True
    phrase = front[1]
    if _PRONOUN.match(phrase) or refers(phrase):
        return True
    patient = re.split(_DEST, phrase)[0]
    patient = re.split(
        r"(?:向|往|朝|沿|轻轻|小心|慢慢|直接|迅速|大致|随意|准确|精确|放|送|提|拿|取|移|摆|对准|调整|定位|从|靠|落在|落到)",
        patient,
    )[0]
    if patient.removesuffix("子") in set("袋箱盒篮筐卷盘桶架套") and patient:
        from .carry_path import same_item

        return same_item(a["object"], patient)
    patient = re.sub(
        "精确|准确|大致|轻轻|缓慢|直接|小心|细心", "", _NOUN.sub("", patient)
    )
    name = _NOUN.sub("", a["object"] or _held_name(text(a)))
    if (
        re.fullmatch(
            "[盒箱袋盘筐篮瓶杯桶布垫片板套壳罩帽架杆钉纸卡线管圈轴球盖把柄轮壶绳框棒夹块]",
            patient,
        )
        and name.endswith(patient)
        and not re.search("另|别的|剩余|新|旧|之后|重新", phrase)
    ):
        return True
    if (
        patient.endswith("子")
        and len(patient) >= 2
        and name.endswith(patient[:-1])
        and not re.search("另|别|新|旧|[0-9]|[红蓝黄黑白]", patient)
    ):
        return True
    if len(name) >= 2 and re.fullmatch(
        r".{1,5}(?:端|头|口|尖|尾|边|角|面|顶端|末端|前端)", patient
    ):
        stem = re.sub(r"(?:顶端|末端|前端|端|头|口|尖|尾|边|角|面)$", "", patient)
        if (
            stem
            and name.endswith(stem)
            and (_HELD.search(text(a)) or _LIFT.search(text(a)))
        ):
            return True
    return bool(
        patient
        and (
            patient == name
            or alias(name, patient)
            or name.endswith(patient)
            and len(patient) >= 2
        )
    )


# A productive transfer has a source/reach, custody, an optional approach
# and one placement objective. These phases permit ellipsis of the patient,
# not a second placement on a different object or at a new site.
_REACH_ONLY = re.compile(
    r"(?:先|然后|再|向前|向外|向下|向上|把|将|用|朝|往|伸出|探出){0,3}"
    r"(?:[左右双两]手|手臂|手|指尖|食指)(?:向前|往前|向外|向下|向上)?"
    r"(?:伸|探|移|伸手|探手)(?:进|入|到|向|至|近|往)[^，；。]{1,20}"
)
_RAISE = re.compile(
    r"(?:然后|接着|再|并|慢慢|小心|向上|直接|往上|轻轻|同时|将其|把它|双手|一起|用力){0,3}(?:提|端|捧|托|搬|抬|抓|拿|夹|拎|抱|举|捞|取|抽|拉)(?:起|出|起了|起来|出来|上来|离原处)"
)
_CARRY = re.compile(
    r"(?:再|然后|接着|随后|直接|顺势|慢慢|稍微|轻轻|向[左右上下前后]|往[左右前后上下]|把它|将其){0,4}(?:移|送|递|挪|搬|运|托|端|提|捧|抬|拿|带|平移|移动|移送)(?:去|来|过去|过来|到跟前|向前|开|走|到近旁|到手边|起来|到面前)"
)
_SEIZE = re.compile(r"(?:抓|捏|握|夹|提|端|托|抱|捧|拿|攥|卡)(?:住|稳|牢|好|紧)")
_KEEP = re.compile(
    r"^(?:一边|全程|继续|一直|仍然?|用|原来|照样|再|将|把|[左右双]手|中途|保持|同一|仍然保持|向[前后左右里外]){0,5}(?:夹|拿|攥|提|抓|捏|托|端|握|抱|捧)(?:好|着|紧|稳|住|牢)(?:它|其|该件|该零件|这个|该物|它们)?(?=直接|小心|轻轻|随即|移|放|安|搁|送|递|按|挪|推|向|往|沿|装|直到)"
)
_STOP_AT = re.compile(
    r"(?:一直|直到|直至|直推|推|插|塞|落|移|靠|压|送|放|装|坐|顶|滑|套|摆|安|嵌|置|推入|插入|靠上|贴住|推到|顶住|接触){1,3}(?:到|为止|抵住|碰到|碰着|触及|接触|上|至|到达|牢牢贴住|贴着|紧靠)?(?:左右两侧|[内外上下左右前后]侧|槽内|孔内|内壁|末端|定位|机械|后端|前端)?(?:挡板|底部|底|底面|到位|位|限位|止挡|挡块|止点|限位块|挡边|定位销|档块|终点|定位面|台肩|边缘)(?:为止|即止|即停|即可|处|上)?"
)
_INSERT = re.compile(
    r"(?:随后|并|稍微|沿着?|慢慢|再|直至|直接|轻轻|顺势|小心|准确|精确|紧密|向[内下前里]|向前|对正后|用手|最后|把它|将其){0,4}(?:推|插|装|压|卡|套|塞|放|穿|嵌|滑)(?:上|进|入|到底|到位|下去|进去)(?:[^，；。]{0,7}(?:孔|槽|座|开口|接头|缝|口|端|轴|销|套|格|卡扣|导轨|夹具|定位点|接插件)(?:内|里|上|中|处|底|底部)?)?"
)
_APPROX = re.compile(
    r"(?:伸入|稍稍|再次?核准|大致|大体|对着|对好|找正|中心|正中|对位|对中|对准|对齐|对正|入口|前端|附近|(?:孔|槽|口|管)(?:处|边|上|旁)|对到|靠近|上方|下方|口前|止挡前|槽口|孔口|到位前|同轴|平齐|中心对齐|对好)"
)
_ALIGNMENT_ONLY = re.compile(
    r"(?:小心|粗略|仔细|精确|准确|大致|大体|稍微|轻轻|直接|细心|细细|略微|先|再|并|粗略地|初步|进一步|稍稍|随后|(?:紧贴|贴着|沿着|紧靠)[^，。；]{1,6}|宽松|紧密|慢慢|用手|将其|把它){0,4}(?:定位|对齐|对正|对准|对位|对中|对好|对着|靠齐|摆正|摆好|找正|居中|调好位置|调整到位|放平|铺平|摆平|就位|放好|压平|对牢|贴合)(?:[^，。；]{0,7}(?:面|线|孔|中心|中心线|口|轴|头|槽|头部|标记|定位销|边|位置|角|接头|榫头|边缘|点|标识|座|盘|框|底|底部|止挡|接口|内壁|表面))?"
)


_SITE_FINAL = re.compile(
    r"(?:全程|始终|只|这次|本次|整个过程|仅|全过程).{0,12}?(?:一个|同一个|唯一).{0,6}?(?:目标|落点|位置|放置点|目的地|终点)"
)
_IN_FLIGHT = re.compile(
    r"(?:顺便|随手|途中|顺势|随之|直接|在途中|移动中|边移动边|边挪边|边移边|同时|并|一边|把它|将它|将其|轻轻|左手|右手|双手|手腕){0,4}"
    r"(?:转动手腕|转腕|转一下手腕|转手腕|旋转手腕)?(?:调(?:整)?方向|转正|调正|翻面|转过来|旋正|翻过来|翻正|转向|调转方向|摆正|保持抓握|保持握持|保持控制|拿在手中)"
)
_HEADING = re.compile(
    r"(?:第[一二三四五六七八九十0-9]+次|再一次|下一次|同一手)(?:移动|移放|转移|定位|放置|取放|拿取|抓取|取料|搬运)(?:时)?"
)
_GUIDE = re.compile(
    r"^(?:用|以|在)(?:眼睛|目光|视线|视觉)(?:引导|辅助|的?引导下)(?:它|其)?，?"
)
_HOLD_BRIDGE = re.compile(
    r"^(?:始终|一直|仍然?|继续)?(?:保持抓握|保持握持|保持控制|抓住不放|中途未松手)(?:阶段)?，?"
)
_DIRECTION_ONLY = re.compile(
    r"(?:然后|接着|直接|顺势|水平|慢慢|小心|轻轻)?(?:朝|向|往)(?:上|下|左|右|前|后|外|里|内|斜上|斜下)(?:侧|方)?(?:送|移|移送|挪|挪动|托|提|运|递|移动|搬|抬|平移|横移|移去)"
)


_IN_TRANSIT = re.compile(
    r"(?:在|一边|正)?(?:向|朝|往)?(?:左|右|前|后|上|下|内|外|旁边)?(?:平移|移动|移|挪|送|提起|移送)"
    r"(?:的同时|一边|途中|时|中|同时|过程中)(?:把|将|顺势将|顺便把|让)?(?P<surface>[\w-]{0,6}?)"
    r"(?:调正|转正|翻正|翻面|翻过来|转向[上下内外左右前后]侧?|(?:翻|转|调)(?:到|至|成|为)?(?:正面|背面|反面|底面)?(?:朝|向)[上下左右内外前后])"
)


def _in_transit(a, q):
    """Orientation change on the held part, not a parallel action on an unrelated part."""
    m = _IN_TRANSIT.fullmatch(q)
    if not m:
        return False
    part = m["surface"]
    if (
        not part
        or refers(part)
        or re.fullmatch(
            r"(?:其|它的)?(?:大头|小头|正面|底面|反面|背面|开口|有字的面|带孔的一面|末端|前端|尾端)",
            part,
        )
    ):
        return True
    stem = re.sub(r"(?:口|边|头|柄|面|侧|端)$", "", part)
    return bool(stem and a["object"].endswith(stem))


def _flight(a, b, x, y, following):
    """A path modifier before a stated destination, never an isolated turn."""
    if a["actionFamily"] not in ("A", "P") or b["actionFamily"] not in ("P", "", "A"):
        return False
    if (
        a["target"]
        or _RELEASE.search(x)
        or _RESTART.search(y)
        or _DEST.search(x)
        or not (_LIFT.search(x) or _HELD.search(x) or _SEIZE.search(x))
    ):
        return False
    if (
        not following
        or not compatible(a, following)
        or not compatible(b, following)
        or following["actionFamily"] != "P"
    ):
        return False
    z = text(following)
    return bool(
        _DEST.search(z)
        and not _RESTART.search(z)
        and not _LIFT.search(z)
        and _name_compatible(a, following, z)
        and not re.search(
            "独立|先放|另放|另取|暂停|再从|暂放|中断|重新|放下后|放好后|取下|换手|转交",
            z,
        )
    )


def _phase(a, b, x, y):
    if (
        not x
        or not y
        or b["actionFamily"] not in ("A", "P", "")
        or a["actionFamily"] not in ("A", "P", "")
        or _RESTART.search(y)
        or _RELEASE.search(x)
        or re.search(
            "放回|取出另一|向后退|再取|再拿|并行|用力|单向|压紧|压合|弹簧|夹紧|锁紧|验证|查验|判断|换手|重复|分开",
            y,
        )
    ):
        return False
    if (
        re.fullmatch(
            r"(?:再|随手|直接|紧接着|并|随即|便|马上|然后|随后|接着|将它|把它|将其){0,4}(?:交到|交给|递给|传给|送给)[^，。；]{0,16}(?:同伴|工人|操作工|操作员|人员|同事|员工|工友|师傅|搭档|作业员|助手|另一人|组长|检验员|班长)(?:手上|手中|手里)?",
            y,
        )
        and not _DEST.search(x)
        and not a["target"]
        and (_LIFT.search(x) or _HELD.search(x))
        and not re.search(r"取下|拿走|拿起|放到|塞入|起身", y)
    ):
        return True
    # Follow a named approach into the same guide. A new or separately
    # identified slot is a new destination even when its verb is identical.
    guide = re.fullmatch(
        r"(?:继续|再|直接|轻轻|顺势|小心){0,2}(?:沿着?|顺着|顺|循着|贴着)(?:该|这个|原来的?|同一)?"
        r"([^，。；]{0,6}?(?:孔|槽|导轨|滑道|通道|开口|缝|轴|口|管))(?:口|内壁|底部|侧壁|边缘)?"
        r"(?:送|塞|插|推|放|卡|装|滑|穿|套|嵌)(?:进|入|到底|至|到|下去|进去)(?:底面|底部|底|限位|止挡|终点|去|槽底|孔底|为止|位|头|尽头)?",
        y,
    )
    if guide:
        return (
            _name_compatible(a, b, y)
            and not re.search(r"第[二三四五六2-9]|另|新|改|换", guide[1])
            and (
                (guide[1] in x and _APPROX.search(x))
                or (
                    not a["target"]
                    and not _DEST.search(x)
                    and bool(_LIFT.search(x) or _HELD.search(x) or _DIRECTION.search(x))
                )
            )
        )
    # A trailing release or settling expression without another patient
    # completes the same transfer. A new site or a later regrip never does.
    if re.fullmatch(
        r"(?:接着|然后|随后|轻轻|慢慢|小心|便|就|再|最终|最后|并|将它|将其|把它){0,3}(?:放|搁|摆|置)(?:下|下去|下来)(?:了|后松手|并松手)?",
        y,
    ):
        return bool((_DEST.search(x) or _DIRECTION.search(x)) and not _ACTIVE.search(y))
    if re.fullmatch(
        r"(?:随后|接着|然后|直接|随手|顺便|立即|就){0,2}(?:拿|带|提|拎|抱|搬|端)(?:去|来|过去|过来)(?:摆|挂|摆放|放置|放|搁|送|插|置|交|递)(?:至|入|进|到|上|给|在)[^，。；]{1,18}",
        y,
    ):
        return bool(
            not a["target"]
            and not _DEST.search(x)
            and not _LIFT.search(y)
            and (_LIFT.search(x) or _HELD.search(x))
        )
    if (
        not a["target"]
        and not _DEST.search(x)
        and _HOLD_BRIDGE.match(y)
        and _DEST.match(_HOLD_BRIDGE.sub("", y))
        and not _ACTIVE.search(y)
    ):
        return True
    if (
        _SITE_FINAL.search(text(b))
        and not _RELEASE.search(x)
        and _name_compatible(a, b, y)
        and _DEST.search(y)
        and not _LIFT.search(y)
        and not _SOURCE.search(y)
        and not re.search(
            "第一|另放|两处|先放|放稳|暂停|先搁|已放|定位后|中断|检查|停留|短暂", x
        )
    ):
        return True
    if (
        _RAISE.fullmatch(y)
        and (_SEIZE.search(x) or _LIFT.search(x))
        and not a["target"]
        and not _DEST.search(x)
    ):
        return a["actionFamily"] == "A"
    if (
        (
            _CARRY.fullmatch(y)
            or re.fullmatch("平移|横移|前移|侧移|直移|送过去|向前推送", y)
        )
        and not a["target"]
        and not _DEST.search(x)
    ):
        return bool(
            a["actionFamily"]
            and (_LIFT.search(x) or _HELD.search(x) or _SEIZE.search(x))
        )
    if re.fullmatch(
        r"(?:对准|对着|对好|对齐|贴着|沿着|沿|顺着|沿该|顺着该)?(?:孔|槽|管|口|导轨|边|线|边沿|边缘|边框|挡边|滑道|导向槽|导向孔|切口|开口|缺口|槽口|孔壁|孔口)(?:向[里内前下])?(?:推|装|插|套|塞|穿)(?:入|进|进去|到底|入到底|上|紧|好|到位)",
        y,
    ):
        return bool(
            _APPROX.search(x)
            or re.search(r"(?:孔|槽|口|管)(?:的)?(?:旁|边|前|口|上|外)$", x)
        )
    if re.fullmatch(
        r"(?:跟|和|同|与|沿着|对着|按|按着).{1,10}?(?:同轴|平齐|平行|对齐|对正|对中|重合|垂直|共线|中心对齐)",
        y,
    ):
        return bool(_DEST.search(x) or _DIRECTION.search(x) or _APPROX.search(x))
    if re.fullmatch(
        r"(?:小心|轻轻|慢慢|稳稳|直接|顺势|最后|缓缓|仔细|轻轻地|确保){0,2}(?:放|摆|搁|放置|安放|铺|安|插|推|套|塞|压)(?:稳|好|妥|住|平|正|到底|到位)(?:就|即|后|了|并|了就)?(?:松开手|松手|放手|放开手|撒手|移开手)?",
        y,
    ):
        return bool(_DEST.search(x) or _DIRECTION.search(x) or _APPROX.search(x))
    if (
        re.fullmatch(
            r"(?:将其|把它|小心|轻轻|顺势|沿边框|平整地|大致|整体){0,3}(?:铺|贴|套|搁|放|摆|挂|按|靠|落|盖|置)(?:上|在|到|于|到位|好|平).{0,18}",
            y,
        )
        and a["target"]
    ):
        # A target's approach and surface are one destination only with
        # a shared place name. Another named stand remains a separate P.
        site = re.sub(
            r"正?(?:口前方|正上方|上方|下方|前方|附近|边缘|旁边|面前|前|旁|口处)$",
            "",
            a["target"],
        )
        if len(site) >= 2 and site != a["target"] and site in y:
            return True
    if _STOP_AT.fullmatch(y):
        return bool(_DEST.search(x) or _DIRECTION.search(x) or _ALIGN.search(x))
    if _ALIGNMENT_ONLY.fullmatch(y):
        if re.search(r"再|重新|另|调整|伸手|松手|挪到|取下|第二", y):
            return False
        return bool(
            _APPROX.search(x)
            or _DEST.search(x)
            or _DIRECTION.search(x)
            or _LIFT.search(x)
            or _HELD.search(x)
        )
    return bool(
        _INSERT.fullmatch(y)
        and _APPROX.search(x)
        and not re.search(r"第[二三2-9]|另|临时|离开|先放下", x)
    )


def _can_join(a, b):
    if a["actionFamily"] not in ("A", "P") or b["actionFamily"] not in ("A", "P", ""):
        return False
    x, y = _remove_note(text(a)), _GUIDE.sub("", _remove_note(text(b)))
    if distinct_sites(a["target"] or x, b["target"] or y):
        return False
    if (
        a["origin"]
        and not a["target"]
        and (lift := _LIFT.search(x))
        and (
            _LOCATION_NP.fullmatch(re.sub("^(?:把|将)", "", x[: lift.start()]))
            or _LOCATION_NP.fullmatch(x, lift.end())
        )
    ):
        x = lift[0]
    if _phase(a, b, x, y):
        return True
    if a["actionFamily"] == "A" and not a["target"] and not _DEST.search(x):
        y = _KEEP.sub("", y)
    if (
        not x
        or not y
        or _NEW_GOAL.search(y)
        or _RESTART.search(y)
        or _LIFT.search(y)
        or _ACTIVE.search(y)
        or _SOURCE.search(y)
        or re.search("取(?!时)|重新拿|另拿|放回|搁回|挂回|归还", y)
    ):
        return False
    if _RELEASE.search(x) or not _name_compatible(a, b, y):
        return False
    end = min(
        (m for m in (_DEST.search(y), _DIRECTION.search(y), _ALIGN.search(y)) if m),
        key=lambda m: m.start(),
        default=None,
    )
    if not end:
        return False
    # Reject a leading named patient unless it belongs to the current holder.
    prefix = y[: end.start()]
    if prefix and not re.search(
        r"把|将|沿|顺着|向|往|[在于].{1,16}(?:上|下|处|面|旁|边)$", prefix
    ):
        prefix = re.sub(
            r"(?:[左右双]手|用|由|保持(?:同一|连续)?(?:夹持|抓握|握持|抓持|姿势|姿态)|一次性?(?:全都|全部|全|统统|一起)?|整把|整批|整个|整体|合在一起|一起|全部|一并|一同|全都|一道|同步|同时|接着|接下来|随即|随后|然后|大致|大约|平稳|缓缓|松弛配合|紧密配合|松配合|紧配合|松弛|松松|紧密|粗略|要|细细|精细|再|并|使|让|略微|轻轻|慢慢|轻|准确|精确|小心|粗略|松松|轻巧|顺手|手|随手|随意|直接|先|一直|自由|到|就|平|紧接着|直到|直至|最终|前移|牢牢|对正|对齐|仔细|轻放|稳稳|水平|地|它|其|扔|顺势|[前后左右]移|横移|移动|移送|挪动|挪|了|[零一二两三四五六七八九十0-9.]+(?:厘米|毫米|cm|mm))",
            "",
            prefix,
            flags=re.I,
        )
        if (
            prefix
            and not re.fullmatch(
                "挪动|沿着|在这里|在此|放到这里|推送|平移|落下|横移|移动|轻推", prefix
            )
            and not _PRONOUN.match(prefix)
            and not (
                a["object"]
                and (
                    alias(a["object"], prefix)
                    or prefix == a["object"]
                    or prefix.endswith("子")
                    and len(prefix) > 1
                    and not re.search(r"另|再次|其他|别的", prefix)
                    and a["object"].endswith(prefix[:-1])
                )
            )
        ):
            return False
    landed = _DEST.search(x)
    if (
        landed
        and landed[0] == "架上"
        and not a["target"]
        and _LIFT.search(x, landed.end())
    ):
        landed = _DEST.search(x, landed.end())
    if (
        not landed
        and a["target"]
        and not _DIRECTION.search(x)
        and not _ALIGN.search(x)
        and not _HELD.search(x)
    ):
        return False
    # The same destination can be refined by a surface or slot on it.
    if (
        landed
        and not re.match("再|随后|然后|又|最终|接着", y)
        and not _RELEASE.search(x)
    ):
        surface = re.search(
            r"(?:在|至|到|入)([^，；]{1,16}?)(?:顶|上面|面上|内侧|底部|边缘|槽内|孔中|里面|内部|中心|上层|里面)",
            y,
        )
        if (
            surface
            and a["target"]
            and (a["target"].endswith(surface[1]) or alias(a["target"], surface[1]))
        ):
            return True
        if (
            _ALIGN.search(y)
            and not _DEST.search(y)
            and a["actionFamily"] == "A"
            and not re.search("再|另|随后|又|二次|重新|调|改变", y)
        ):
            return True
    if (
        not landed
        or _APPROACH.search(x[landed.start() :])
        and (
            _ALIGN.search(y) or re.search("插入|套到|套在|靠上|放下|放好|插进|落在", y)
        )
    ):
        return True
    if (
        _ALIGN.search(y)
        and not _DEST.search(y)
        and not re.search(r"再|之后|随后|另|独立", y)
    ):
        return bool(_APPROACH.search(x) or _ALIGN.search(x))
    return False


def _travel_ends(actions, order):
    """Separate the time anchor of a held placement from initial custody.

    A held item need not be acquired again. The row for its final placement
    belongs after the walk even if its first evidence is a grip before it.
    Conversely an acquired load spanning the walk already owns the first
    destination. A same-clause settling suffix adds no new move.
    """
    from .carry_path import same_item

    out = []
    for b in actions:
        if (
            out
            and compatible(out[-1], b)
            and b["actionFamily"] == "K"
            and b["verb"] == "行走"
        ):
            p = out[-1]
            if (
                p["actionFamily"] == "P"
                and len(p["fragments"]) == 2
                and order[p["segmentIds"][0]] < order[b["segmentIds"][0]]
                and order[b["segmentIds"][-1]] < order[p["segmentIds"][-1]]
                and re.fullmatch(
                    r"(?:[左右双]手|一直|保持|仍然?|随后|继续){0,3}(?:持有|拿着|抱着|托着|拎着|提着|握着|抱住|持着|捏着|捧着)[\w-]{0,12}",
                    p["fragments"][0][1],
                )
                and re.search(
                    r"放下|放好|放在|放到|搁在|搁下|摆上|交给|递给",
                    p["fragments"][-1][1],
                )
            ):
                out.insert(-1, b)
                p["linkBasis"] = "行走前只说明持有，独立移放发生在行走之后"
                continue
        if (
            len(out) >= 2
            and out[-1]["actionFamily"] == "K"
            and b["actionFamily"] in ("P", "")
        ):
            a = out[-2]
            if (
                a["actionFamily"] in ("A", "P")
                and a["target"]
                and not b["target"]
                and order[a["segmentIds"][0]] < order[out[-1]["segmentIds"][0]]
                and order[out[-1]["segmentIds"][-1]] < order[a["segmentIds"][-1]]
                and a["segmentIds"][-1] == b["segmentIds"][0]
                and compatible(a, b)
                and (not b["object"] or same_item(a["object"], b["object"]))
                and re.search(
                    r"(?:送|移|搬|拿|运|放)(?:到|至|往|在)", a["fragments"][-1][1]
                )
                and re.fullmatch(
                    r"(?:顺势|轻轻|稳稳|直接)?(?:放下|搁下|放稳|放好|搁好|放平)(?:并?松(?:开)?手?)?",
                    text(b),
                )
            ):
                _merge(a, b, False)
                a["linkBasis"] = "行走后在所述目标放稳，没有第二次移放"
                continue
        out.append(b)
    return out


def stitch(actions, ledger):
    from .carry_path import close, endpoint
    from .scope import visual_guidance
    from .custody import completed_site, grip_only

    ids = tuple(ledger.segments)

    out = []
    order = {sid: i for i, sid in enumerate(ledger.segments)}
    actions = _travel_ends(close(actions, ledger, order), order)
    for idx, b in enumerate(actions):
        a = out[-1] if out else None
        # A paired bend / straighten or a walk can have its start ordered
        # before the load but its end inside an uninterrupted transfer.
        gap = order[b["segmentIds"][0]] - order[a["segmentIds"][-1]] if a else 0
        spanning = bool(
            gap == 2
            and len(out) > 1
            and out[-2]["actionFamily"] == "K"
            and order[out[-2]["segmentIds"][-1]] == order[b["segmentIds"][0]] - 1
        )
        if gap == 2 and not spanning:
            gap_segment = ledger.segments[ids[order[b["segmentIds"][0]] - 1]]
            spanning = not gap_segment.get("boundary") and (
                grip_only(gap_segment["text"]) or visual_guidance(gap_segment["text"])
            )
        if not a or not compatible(a, b) or (gap > 1 and not spanning):
            out.append(b)
            continue
        x, y = text(a), text(b)
        if completed_site(a, b, x, y):
            _merge(a, b, False)
            a["linkBasis"] = "定位说明的是当前落点，保留独立的后续目标"
            continue
        if endpoint(a, b, x, y):
            continue
        if _IN_FLIGHT.fullmatch(y) or _DIRECTION_ONLY.fullmatch(y) or _in_transit(a, y):
            following = (
                actions[idx + 1]
                if idx + 1 < len(actions)
                and order[actions[idx + 1]["segmentIds"][0]]
                <= order[b["segmentIds"][-1]] + 1
                else None
            )
            if _flight(a, b, _remove_note(x), y, following):
                _merge(a, b, False)
                a["linkBasis"] = "持续控制同一物件，中途保持或调姿服务于后续落点"
                a["method"] = "、".join(filter(None, [a["method"], y]))
                continue
        if (
            (
                _HEADING.fullmatch(x)
                or re.fullmatch("另一只?手|同一只?手|一只手|另外一只手|这只手", x)
            )
            and b["actionFamily"] in ("P", "A")
            and a["actionFamily"] in ("P", "A", "")
            and a["segmentIds"][-1] == b["segmentIds"][0]
            and not a["target"]
            and (_LIFT.search(y) or _DEST.search(y) or b["target"])
        ):
            _merge(b, a, False)
            ordered([b], order)
            b["linkBasis"] = "手别或次序引出同一段的实际操作，无额外取放"
            out[-1] = b
            continue
        if (
            a["actionFamily"] in ("A", "P")
            and b["actionFamily"] in ("P", "")
            and idx + 1 < len(actions)
            and compatible(b, actions[idx + 1])
            and re.fullmatch(
                r"(?:用|以|在)(?:眼睛|目光|视线|视觉)(?:引导|辅助|的?引导下)(?:它|其)?",
                y,
            )
            and _ALIGNMENT_ONLY.fullmatch(text(actions[idx + 1]))
            and not _RELEASE.search(x)
            and (_DEST.search(x) or _DIRECTION.search(x) or _LIFT.search(x))
        ):
            _merge(a, b, False)
            a["linkBasis"] = "目光引导同一落点，无独立的视觉判断"
            continue
        if b["actionFamily"] == "A" and a["actionFamily"] in ("", "A", "P"):
            offer = routing.offer(x, y)
            start = routing.bare_origin(a, b, x, y, _LIFT)
            if offer or start:
                if offer:
                    b["object"] = offer
                    b["linkBasis"] = "上游人员递来、本工位接收，按接收方的取得控制合计"
                else:
                    b["origin"] = start
                    b["linkBasis"] = "邻接的来源短语，后续为首次拿取"
                _merge(b, a, False)
                ordered([b], order)
                out[-1] = b
                continue
        if (
            a["actionFamily"] in ("", "P", "A")
            and _REACH_ONLY.fullmatch(x)
            and b["actionFamily"] == "A"
            and not _ACTIVE.search(x)
            and not _LIFT.search(x)
            and not re.search(
                "另|再取|改|放入|放到|装入|握住|接触|摸到|碰到|拉开|按动|抓|合上|伸手去按",
                x + text(b)[:2],
            )
        ):
            _merge(b, a, False)
            b["linkBasis"] = "同手伸向取物位置，按连续取得控制合计"
            ordered([b], order)
            out[-1] = b
            continue
        if (
            (
                m := _SRC_ONLY.fullmatch(x)
                or re.fullmatch(
                    r"(?:从|由)([^，。；]{1,16}(?:台|轨道|导轨|机|盘|箱|柜|架|筐|盒))",
                    x,
                )
                or re.fullmatch(
                    r"(?:再|单独|独立|随后|然后|接着)*(?:把|将)(?:其|它|该件|该物|[一-龥]{1,6})从([^，；。]{1,12})",
                    x,
                )
                or re.fullmatch(r"()(?:先|再|随后|然后)?(?:把|将|从)", x)
            )
            and a["actionFamily"] in ("", "P")
            and b["actionFamily"] in ("A", "P")
            and (not _ACTIVE.search(x) or _DONOR.search(x) and receipt(text(b)))
            and not _LIFT.search(x)
        ):
            b["origin"] = b["origin"] or m[1]
            if b["actionFamily"] == "A":
                apply_facts(b, x)
            _merge(b, a, False)
            b["linkBasis"] = "来源位置补充后续取放"
            ordered([b], order)
            out[-1] = b
            continue
        if (
            _condition(a, ledger)
            and b["actionFamily"] == "P"
            and _name_compatible(a, b, text(b))
        ):
            patient = (
                a["object"] if a.get("heldConfirmed") and a["object"] else _held_name(x)
            )
            if patient and (
                not b["object"]
                or refers(b["object"])
                or _PRONOUN.match(b["object"])
                or b["object"] == "着" + patient
                or b["object"] == "手"
                or re.fullmatch("(?:沿|朝|向|顺着|贴着|往|沿着).{1,12}", b["object"])
            ):
                b["object"] = patient
            b["heldConfirmed"] = True
            _merge(b, a, False)
            b["linkBasis"] = "沿用兼容手别的持物状态，无需再次获取"
            ordered([b], order)
            out[-1] = b
            continue
        if (
            a["actionFamily"] == "A"
            and b["actionFamily"] == "P"
            and re.search("手到|伸手|手程|手距|够取", x)
            and b["target"]
            and re.fullmatch(
                r"(?:抬|端|捧|抱|移|送|提|搬|拿)(?:到|至)[^，。；]{1,10}，?(?:手|手部|手要)?走了?[0-9.一二三四五六七八九十]+(?:厘米|cm|毫米|mm)",
                text(b),
                re.I,
            )
            and not _RESTART.search(text(b))
        ):
            site = re.sub("面|上|边|处", "", b["target"])
            if site and re.search(
                r"(?:到|至)[^，。；]{0,12}" + re.escape(site) + r"(?:上|面|顶|处|，|$)",
                x,
            ):
                _merge(a, b, False)
                for m in re.finditer(
                    r"[0-9.一二三四五六七八九十]+(?:厘米|cm|毫米|mm)", text(b), re.I
                ):
                    apply_facts(a, m[0])
                a["linkBasis"] = "取物与送到同一落点的手部距离说明，按一次取送处理"
                a["assumptions"].append("请核实手部移动距离，以及有无独立行走")
                continue
        if (
            a["actionFamily"] == "A"
            and any(_LIFT.search(q) and not _DEST.search(q) for _, q in a["fragments"])
            and any(
                _RELEASE.search(q) and order[sid] > order[b["segmentIds"][-1]]
                for sid, q in a["fragments"]
            )
        ):
            # A trailing release can already be attached. Test the interval
            # before that release, never treat it as a prior interruption.
            base = dict(
                a,
                fragments=[
                    (sid, q)
                    for sid, q in a["fragments"]
                    if order[sid] <= order[b["segmentIds"][-1]]
                ],
            )
        else:
            base = a
        # 拿到 + location expresses carriage of the current patient,
        # whereas 拿到 + new item expresses a new acquisition.
        if (
            base["actionFamily"] in ("A", "P")
            and b["actionFamily"] == "A"
            and not base["target"]
            and not _RELEASE.search(text(base))
            and not _RESTART.search(text(b))
            and (
                arrival := re.fullmatch(
                    r"(?:顺势|就|直接|然后|随后|接着|再|将其|把它|一直){0,2}(?:拿|提|拎|抱|搬|端)(?:到|至)([^，；]{1,18}?(?:台|架|旁|边|柜|内|口|前|上|里|下|位|中|处|面|侧|区|箱|槽|盘|筐|旁边|附近|上方))(?:[，并再后就]?(?:挂|放|摆|搁|插|套|放置|铺)(?:好|上|下|入|进去|稳|妥))?",
                    text(b),
                )
            )
            and not re.search(
                "另外|另[一只个]|一[只件张片支枚盒包根]|另一|第二|下一个", arrival[1]
            )
        ):
            _merge(a, b, False)
            a["target"] = arrival[1]
            a["verb"] = "移至"
            a["evidence"] = "uncertain"
            a["linkBasis"] = "连续持物后到达明确地点，同一操作没有再次取物"
            a["assumptions"].append("核实是否为同一件、同一落点且未中断")
            apply_facts(a, text(b))
            continue
        if not _condition(a, ledger) and _can_join(base, b):
            if a["actionFamily"] == "A":
                apply_facts(a, text(b))
            combine(a, b)
            if not a["target"]:
                review(a, "按同一落点合并，核实是否中途另有独立目标")
            continue
        out.append(b)
    return ordered(out, order)
