"""Track a single uninterrupted transfer through non-billable path details.

Only close an open transfer when there is positive evidence of initial
acquisition and one placement. Walking and a posture pair retain their own
units. A station break, parallel branch, second object, or independent task
ends the search. No provisional matches are committed until closure.
"""

from . import patterns as re
from .professional import evidence_text as text
from .semantic import _merge, BEND
from .semantic_facts import apply_facts, NUM
from .continuity import compatible, ordered
from .sequence import refers
from .units import combine, distinct_sites
from .ledger import alias

# Surface noun forms. Do not erase distinguishing identifiers, colours, or
# ordinal positions. A classifier by itself never proves object identity.
_CLASS = re.compile(
    rf"^(?:(?:(?:这|那|该|此|同一|原来那)(?:{NUM})?|{NUM})[把根捆组套盒支只包个枚件片张块粒条卷辆台筐批摞对双]|该|整捆|整个|一整件|整批)(?:的)?(?=.+)"
)
_HOLD = re.compile(
    r"(?:在|用|中间|期间|中途|途中|一路|全程|一直|继续|原来|始终|尚|仍然?|保持|没有|双手|两手|[左右]手|同一只手|手|沿途|紧紧|牢牢){0,6}"
    r"(?:环抱|抱持|夹持|握持|持握|抓握|抓持|握紧|捏住|托住|拿住|抱住|抓牢|夹紧不放|持有|抓住|握住|提着|夹着|抱着|捧着|拿着|拎着|端着|攥着|托着|握着|不离手|不松手|未松手|不放手|没有脱手|保持原(?:来|有)的抓握|边拿边|边抱边|边端边)"
    r"(?:该件|此件|其|它|这个|同一件|它们|该工件|该零件|不放|不动|的状态|状态|姿势|不变|不中断|在手中|向前)?"
)
_CARRY_WAIT = re.compile(
    r"(?:一路|期间|全程|中间|途中|中途)(?:没有|无|未)(?:其他|别的|另行|任何其他|其它|其他独立)(?:的)?(?:动作|操作|工作|工序)"
)
_DIRECTION = re.compile(
    r"(?:顺便|再|同时|随手|顺手|顺势|略微|稍微|微微|适当|将其|把它|在|先|轻轻|小幅|稍|小幅度){0,3}"
    r"(?:调(?:整)?(?:成|为)?|旋转|调整(?:朝向|方向)?|转动|转为|转成|翻成|翻为|旋成|转|翻|翻转|转过来|翻过来|调一下|调换|转一下|翻一下)?"
    r"(?:将|把|让|使|使其|将其|到|至|变为|翻到|转成|调到){0,2}(?:其|它的)?(?:刻字|带字|有字|宽|窄|长|短|尖|平|钝|弯|卡口|孔口|管口|螺纹|钩部|直|大|小|缺口|正|背|反|开口|槽口|凹槽口|圆|空|带孔|有孔|标签|印字|光滑|光|毛|粗|亮|凸|凹|平|倒角|粗糙)?"
    r"(?:的)?(?:面|端|方向|头|一面|一端|朝向|孔|侧面|边|那面|这面|这头|一头|一边)?(?:翻|转|翻到|转到|转向|调转至|朝|向){1,3}(?:正)?(?:左|右|上|下|内|外|前|后)(?:方|侧|面|边|放)?(?:的姿势|的方向|的状态)?"
)
_ORIENT_FOR = re.compile(
    r"(?:小幅|稍微|稍|略微|轻轻|顺手|略|顺势|微微|向[左右上下]|再){0,3}(?:转动|转|调转|转腕|旋转|翻转|旋动|调整|调整方向)(?:一下|角度|方向|位置)?(?:它|该件)?(?:来|以|去|为了|是为|便于|以便|使其|让它|让其|使)$"
)
_STRETCH = re.compile(
    r"(?:再|然后|随着|接着|继续|在|先|将其|把它|直接|缓慢|向[左右前后上下]|往[左右前后上下]|一边){0,3}"
    r"(?:移|送|挪|伸|靠|移送|移动|伸手|探|运|靠近|提|举)(?:向|去|往|至|近|到|到达)"
    r"[^，。；]{1,14}(?:的过程中|的途中|过程中|同时|时|途中|的同时|上方|下方|旁边|旁|附近|前方|后侧|外侧|里侧|前侧|侧面|面前|跟前|正上方|正前方)"
)
_ROTATE_AT = re.compile(
    r"(?:(?:趁|在|先|正|一边|边|随|一面)?(?:朝|向|往)?[上下前后左右内外]?(?:移|移动|平移|送|运送|提起|移送)(?:的)?(?:途中|过程中|时候|同时|时|一边|边|一面|中)|随移动|移动时|沿途|途中|悬空|在空中|送往途中|(?:一边|边)伸向[^，。]{1,10}?(?:一边|边))(.+)"
)
_ARRIVE = re.compile(
    r"^(?:(?:等到|到了?|走到|抵达|到达|行至)(?:[\w-]{0,10}?(?:台|工位|架|桌|垫|车|区|线|架子|箱|货架|料车|目的地|地点|位置|处|位|地方|柜|座|车间|站|边|旁))(?:上|旁|边|前|处)?(?:以后|后|时|之后)?|抵达后|到达后|走完后|走到后|到位后|走到那里后|刚到|到那儿|到了以后)(?:紧接着|随即|才|就|顺手|直接|便|随后|再){0,2}"
)
_SCOPE = re.compile(
    r"另(?:一|取|外|拿|抓|移|用)|第二|下一个(?!操作[工员者]|工人|员工|同事|作业员|工位|人)|复查|触发|新目标|换手|移回|返回|归还|拧|松手后|交接(?!区|位|点|台|单|卡|表|处|站|架|单据)|回到原|再次|重新|转交|先放下|暂存|暂放|中断|停顿|暂停|放下后|计次|独立操作|再拿|又拿|再取|再去|松开后|取回|装卸|换上|同时用|再按|接手|再做"
)
_TOUCH = re.compile(
    r"^(?:[左右双]手|左|右|手)?(?:继续|始终|仍|一直|依然|原位|还)(?:(?:抓|轻按|扶|握|压|按|搭|贴|贴靠|靠|夹|托)(?:着|在|于)|接触(?:着|在|于)?)([\w-]{1,10}?)(?:上|的外侧|边)?(?:不动)?$"
)


def _subject(s):
    return _CLASS.sub("", s).strip("的").removesuffix("子")


def same_item(name, other):
    if not other or refers(other):
        return True
    a, b = _subject(name), _subject(other)
    if not a or not b:
        return False
    if a == b:
        return True
    if (
        b[:1] in "筐框桶盒袋箱盘"
        and len(b) > 1
        and re.match(rf"^(?:{NUM})(?:小|大|整|满)?{re.escape(b)}$", name)
    ):
        return True
    if (
        len(b) == 1
        and b in "箱筐篮袋包捆盒桶瓶卷"
        and re.match(rf"^(?:{NUM})(?:小|大|整|满)?{b}[^，。；]+$", name)
    ):
        return True
    if re.search(r"另|[0-9A-Z]|[左右]侧|[红黄绿灰蓝黑白]|[大小]号|新|旧", b):
        return False
    # A reduced noun must be the head, not an arbitrary substring.
    return (
        alias(a, b)
        or a.endswith(b)
        and (
            len(b) >= 2
            or re.fullmatch(
                "箱|筐|盒|袋|轴|棒|管|盖|板|盘|框|篮|壳|笔|布|瓶|架|桶|纸|片|环|杆|单|杯",
                b,
            )
        )
    )


# A location above an entrance is an approach, not a final landing.
# Only keep it open while a terminal and compatible custody are in view.
_NEAR = re.compile(
    r"(?:上方|下方|正前方|正上方|附近|上空|近旁|跟前|入口处?|孔口|口部|槽口|正对面)(?:处|前)?$"
)
_APPROACH = re.compile(
    r"(?:[左右]手|先|再|用同一只手|直接|向前|继续|然后|接着|同时|顺势){0,3}"
    r"(?:把|将)?[\w-]{0,12}?(?:朝|向|往)[\w-]{1,12}?(?:移去|送去|移近|靠近|伸去|移过去|送过去)$"
)
_TRAVEL = re.compile(
    r"(?:先|直接|向前|向后|向左|向右|向上|向下|往左|往右|接着|继续){0,2}(?:移送|平移|移动|横移|送出|伸出|运送|位移)"
    rf"(?:约|大约|了)?\s*{NUM}\s*(?:厘米|毫米|cm|mm)(?:后|之后)?(?:随手|顺手|顺势|直接|接着)?",
    re.I,
)
_COMPLETED_SITE = re.compile(
    r"独立|另行|暂停|暂放|暂存|新目标|重新|第二|第一|转交|停下|搁置|松开|放在|放到|搁在|搁下|放下|暂时|停在|单独|落在|已对好|已定位|完成定位|定位完"
)


def _open_approach(a, x):
    if not a["target"] or _COMPLETED_SITE.search(x):
        return False
    return bool(
        (
            a["target"] in ("眼前", "视野内", "面前")
            and re.search("移至|移到|举到|提到|送到|拿到|拿至", x)
        )
        or (_NEAR.search(a["target"]) and re.search("移|送|举|提|伸|靠|搬|拿|端|递", x))
        or (a.get("heldConfirmed") and re.search(r"(?:朝|向|往)[\w-]{1,12}$", x))
        or re.search(r"(?:移向|送往|送向|伸向|朝向|移近|靠近|移至.{1,14}上方)", x)
    )


_VIA = re.compile(
    rf"(?:再|随即|直接)?(?:经|经过|通过)?(?:一段|约|大约)?{NUM}\s*(?:厘米|毫米|cm|mm)(?:的)?(?:横移|平移|移送|移动|上移|下移|前移|右移|左移)(?:后)?|"
    r"(?:从|经|途经|经过|通过)[\w-]{1,12}(?:上方|前方|上空|下方)(?:经过|通过|掠过)?",
    re.I,
)
_ORIENT_WITHOUT_NEW_GOAL = re.compile(
    r"(?:中途|在空中|移动时|移动中|顺势|随手|用手|稍微|稍稍|顺便|翻腕|轻轻|略微){0,3}(?:转|翻|旋转|翻转|转动|转动了|调转|调整)"
    r"(?:了|一下|个方向|方向|一下方向|角度){0,2}(?:使|让|以便|使得|让其|使其|把|将)"
    r"(?:其|它的)?(?:刻度|正面|反面|印字面|开口|标签|缺口|有字的面|平面|凹面|凸面|头部|接头|插脚|箭头)(?:朝向?|向)[上下左右内外前后](?:方|侧)?|"
    r"(?:途中|中途|随手|移动时|拿起后|随即|再|顺手|在空中)?(?:转|翻|调转|调整|旋转)(?:至|成|到|为)(?:头部|尾部|正面|开口|反面|长边|短边|缺口|印字面|尖端|上端|底面|背面|平面|标记面|箭头)(?:朝|向)[左右上下里外前后](?:方|侧)?|"
    r"(?:在移动中|移动中|途中|中途|悬空|在空中|斜着|顺势|略微|轻轻|顺手|同时|稍微|稍|再|小幅|一面|一边|边移动边){0,3}"
    r"(?:微调|调整|改变|校正|调转|转动|转正|调|调换|转|翻)(?:它|一下|个|一个|好|一下它的)?(?:方向|朝向|姿态|角度)"
)
_ORIENT_THEN = re.compile(
    r"(?P<adjust>[^，。；]{1,18}?)(?:之后|以后|后|，)(?P<landing>(?:再|便|就|顺势|随即|继续|直接)?(?:放|插|搁|送|装|移|贴|靠|摆|套|安放|挂|推|递|压|置|落|铺)[^，。；]{1,18})"
)


def phase(q):
    """Return the role of a non-terminal clause, or the empty string."""
    if len(q) > 58 or _SCOPE.search(q):
        return ""
    if _HOLD.fullmatch(q) or _CARRY_WAIT.fullmatch(q):
        return "control"
    if re.match(
        r"^(?:将|把)[^，。；]{1,10}?(?:举|移|送|靠|伸|提|端)(?:动|送)?(?:到|至)", q
    ) and _NEAR.search(q):
        return "approach"
    if _ORIENT_WITHOUT_NEW_GOAL.fullmatch(q):
        return "orientation"
    if _VIA.fullmatch(q):
        return "approach"
    if _ORIENT_FOR.fullmatch(q):
        return "before alignment"
    m = _ROTATE_AT.fullmatch(q.replace("，", ""))
    if (
        _DIRECTION.fullmatch(m[1] if m else q)
        or (m or q.startswith("一面"))
        and re.fullmatch(
            r"(?:稍微|稍|略微|小幅)?(?:微调|调整|改变|校正|调转|转动)(?:方向|角度|朝向|姿态)",
            m[1] if m else q[2:],
        )
    ):
        return "orientation"
    if re.fullmatch(
        r"(?:举|拿|提|伸|转|送|移|挪)(?:向|至|到)(?:自己|本人)?(?:眼前|面前|胸前|跟前)",
        q,
    ):
        return "approach"
    if re.fullmatch(
        r"(?:中途|途中|随手|顺势|向[内外上下左右]|朝[内外上下左右]){0,2}(?:转动|转过|翻转|转|调转|旋转)(?:半圈|一下|方向|朝向|姿态|角度)?"
        r"(?:以便|为了|来|使其|为)(?:对齐|对准|贴合|对正|找正)(?!另一|第二|新)[\w-]{1,10}",
        q,
    ):
        return "orientation"
    if re.fullmatch(
        r"(?:直接|再|随即|慢慢)?(?:送向|移向|靠近|靠拢|移近|伸向|送往)(?!另|新|第)[\w-]{1,14}",
        q,
    ):
        return "approach"
    if _STRETCH.fullmatch(q) or _TRAVEL.fullmatch(q) or _APPROACH.fullmatch(q):
        return "approach"
    return ""


_HELD_ITEM = re.compile(
    r"(?:一路|全程|中途|途中|保持|仍然?|始终|继续|一直|双手|[左右]手|紧紧|牢牢){0,4}"
    r"(?:拿着|提着|捧着|端着|抱着|拎着|握着|夹着|攥着|托着|持握|抓着|抱住|夹住|捏着)([^，。；]{1,16}?)(?:不放|不松手)?"
)
_NO_INTERVENTION = re.compile(
    r"(?:期间|其间|中途|途中|仍然?|没有|并|一直|未曾|全程){0,3}(?:未|不|没有|没|无需|未曾|不用|不必|从未)"
    r"(?:单独|做|进行|作|独立|再|去|另行|任何|其他|另外|目视){0,3}(?:检查|确认|判断|核实|操作|目检|核对|复查|检验|松手|放手|换手|停顿|中断)(?:就|便|过)?"
)


def _continued(q, name):
    from .process_scope import passive_wait

    from .process_scope import non_work_context

    if (
        phase(q) == "control"
        or _NO_INTERVENTION.fullmatch(q)
        or (
            "手" in q
            and re.search(r"(?:拿|握|夹|提|抓|捏)在[左右双]?手", q)
            and non_work_context(q)
        )
    ):
        return True
    if passive_wait(q) and not re.search("换手|转交|放下|松手|离开|取出|递给", q):
        return True
    named = _HELD_ITEM.fullmatch(q)
    return bool(named and name and same_item(name, named[1]))


def _edge(a, b, order, ledger, ids, name, paired=()):
    from .scope import visual_guidance

    i = order[a["segmentIds"][-1]]
    j = order[b["segmentIds"][0]]
    if a["actionFamily"] == "K" and j < i:
        i = order[a["segmentIds"][0]]
    if j < i or j > i + 3 or not compatible(a, b):
        return False
    if a.get("actor") and b.get("actor") and a["actor"] != b["actor"]:
        return False
    for sid in ids[i + 1 : j]:
        segment = ledger.segments[sid]
        if segment.get("boundary"):
            return False
        # Paired rises have already been assigned to their own K unit. They
        # may sit between the load and the walk without ending custody.
        if sid in paired or visual_guidance(segment["text"]):
            continue
        if not _continued(segment["text"], name):
            return False
    return True


def _target(name, q):
    # Ignore the destination when resolving a named patient.
    m = re.search(
        r"(?:把|将)([\w-]{1,16}?)(?=随手|连同|紧接着|慢慢|直接|小心|稳稳|一起|轻轻|准确|倒放|(?:移|送|放|摆|塞|挂|安|装|插|搁|递|落|推|安放|摆放|放置|移送|铺|套|交)(?:至|到|在|入|进|于|上|下|好|稳|平|回|给))",
        q,
    )
    return not m or same_item(name, m[1])


_AT_SITE = re.compile(
    r"(?:直接|顺势|最后|接着|随即|并|轻轻|缓慢|慢慢|继续|一直){0,3}"
    r"(?:在|于)([^，。；]{1,14}?)(?:里面|上面|底部|内|里|中|上|边|处|旁|表面)(?:稳稳)?"
    r"(?:平放|放稳|放平|放好|放下|搁好|摆稳|摆好|摆平|落稳|定位|落下|松手|松开手)"
    r"(?:了|后|才|并松手|后松手)?"
)
_TO_STOP = re.compile(
    r"(?:继续|一直|直到|向前|紧接着|顺势|接着|再|刚好|直接|最后){0,3}"
    r"(?:靠紧|靠住|贴紧|抵到|贴合|贴靠|抵住|贴住|靠到)([^，。；]{1,12}?)(?:之后|后|才|并松手|为止)?"
)
_FIRST_LOCATION = re.compile(
    r"(?:[左右双]手|立即|并|随后|直接|随即|首先|先|接着|再|紧接着|就|然后|一同|把它|将它|将其|把它们){0,3}"
    r"(?:放|放置|送|搁|摆|移|移动|搬|装|安放|插)(?:在|至|到|入|进|于)"
    r"([^，。；]{1,16}?)(?:并|进行|完成)?(?:一次)?(?:独立|单独)(?:定位|放置|就位)(?:完成|完毕)?"
)


def endpoint(a, b, x, y):
    """A grip note or same-site settling does not establish a new goal."""
    from .handling import _RELEASE, _DEST, _ACTIVE, _LIFT

    if a["actionFamily"] not in ("A", "P") or _RELEASE.search(x):
        return False
    if a.get("actor") and b.get("actor") and a["actor"] != b["actor"]:
        return False
    # Aligning over a receptacle and seating the same held part is one
    # placement if there is no separate destination or change in control.
    if (
        b["actionFamily"] == "P"
        and re.search(r"(?:对准|对齐|对正|正对|瞄准)[\w-]{1,10}$", x)
        and not _COMPLETED_SITE.search(x)
        and not re.search(
            r"放入|装入|插入|装到|摆入|塞入|贴到|压入|靠住|插到|到位|完全|独立|准确定位|维持|停住",
            x,
        )
        and re.fullmatch(
            r"(?:然后|随后|顺势|接着|直接|轻轻|对正后|慢慢|将其|把它|将它|紧接着|再){0,3}"
            r"(?:插|套|装|放|送|塞|滑|穿|挂|卡)(?:进|到|入|在|上|进去)[\w-]{1,12}",
            y,
        )
        and not re.search(
            "另|不同|新|切换|第二|另一|更换|取出|移走|然后再|之后再|回原|加力|拧|锁紧",
            y,
        )
        and not distinct_sites(a["target"], b["target"])
    ):
        combine(a, b)
        a["linkBasis"] = "对准后顺势装入，未见新的独立落点"
        return True
    # 'until contact with the stop' specifies the end of the same travel.
    # Never reinterpret a fresh force, controller operation or second goal.
    if y.startswith(("直至", "直到")):
        from .handling import _STOP_AT

        if (
            _STOP_AT.fullmatch(y)
            and (_DEST.search(x) or a["target"])
            and b["actionFamily"] in ("", "P", "A")
            and not _ACTIVE.search(y)
        ):
            _merge(a, b, False)
            a["linkBasis"] = "触及机械止点界定原移程的结束，无新目标"
            return True
    if not a["target"]:
        if (
            a["actionFamily"] == "A"
            and b["actionFamily"] == "P"
            and not _DEST.search(x)
            and (m := _FIRST_LOCATION.fullmatch(y))
            and not _ACTIVE.search(y)
            and not _LIFT.search(y)
            and not _SCOPE.search(m[1])
        ):
            combine(a, b)
            a["target"] = m[1]
            a["linkBasis"] = "取得物件后的首个落点，之后更换位置另行判断"
            return True
        return False
    if (
        b["actionFamily"] in ("P", "")
        and not b["target"]
        and re.fullmatch(
            r"(?:接着|顺势|轻轻|稳稳|并|随即)?(?:放稳|放平|放好|放下|搁稳|摆稳|放妥)(?:并|后|再|才)?(?:，)?(?:松开|放开|松手|松开手|撒手|释放)",
            y,
        )
        and not re.search("另一|再拿|放稳后|中止|中断|换手", x)
    ):
        _merge(a, b, False)
        a["linkBasis"] = "当前落点放稳并释放，未另述目标"
        return True
    if (
        b["actionFamily"] in ("P", "")
        and b["target"] in ("", "稳", "好", "平", "下")
        and re.fullmatch(
            r"(?:轻轻|顺势|随即|接着)?(?:贴靠|靠住|贴住|贴紧)?(?:放稳|放妥|放好|搁稳|放平|落稳|放下|摆好)",
            y,
        )
        and (
            re.search(r"(?:移|送|搬|摆|放|搁)(?:动|送)?(?:至|到|在|入)", x)
            or _MEASURED_MOVE.fullmatch(a["fragments"][-1][1])
        )
        and not _SCOPE.search(y)
    ):
        _merge(a, b, False)
        a["linkBasis"] = "在同一目标放稳，未见另行施力或定位"
        return True
    if m := _TOUCH.fullmatch(y):
        if not a["object"] or not same_item(a["object"], m[1]):
            return False
        why = "原位保持同一物件的接触，没有另行施力或移位"
    else:
        m = _AT_SITE.fullmatch(y) or _TO_STOP.fullmatch(y)
        if (
            not m
            or b["actionFamily"] not in ("P", "")
            or _SCOPE.search(y)
            or _ACTIVE.search(y)
        ):
            return False
        target = re.sub(r"(?:内|上|中|里|旁|边|处|底部|上面|里面)$", "", a["target"])
        if not target or not target.endswith(m[1]):
            return False
        why = "同一目的地的贴靠、落稳或释放，没有第二个落点"
    _merge(a, b, False)
    a["linkBasis"] = why
    return True


_GRIP_SOURCE = re.compile(
    r"(?:[左右双]手|先|伸手|用手|小心){0,2}(?:从|在|由)[\w-]{1,20}?(?:内|上|里|中|之间|里面|下面|底部)"
    r"(?:费劲地?|用力|轻松地?|小心地?|吃力地?|很难|艰难地?|好不容易)?(?:捏住|抓住|握住|抓牢|夹住|捏牢)"
)
_MEASURED_MOVE = re.compile(
    r"(?:把它|将它|把其|将其|随后|再|直接|朝前|向前|往前|平稳|向[左右上下]|轻轻|水平方向){0,3}"
    r"(?:(?:朝着?|向着?|往)(?P<site>[\w-]{1,12}?))?(?:移动|移送|平移|搬运|送出|移|挪动|搬|送|抬)(?:了|约|大约)?"
    rf"{NUM}\s*(?:cm|厘米|毫米|mm)(?:距离|远)?(?:以后|之后|后|，)?(?:随意|直接|轻轻|慢慢|准确|随手|顺势|稳稳|小心|大致|再|就|，){{0,3}}"
    r"(?:(?:放到|放在|放入|摆到|挂到|搁在|贴到|搁到|放进|放至|送到|插入|移到|装入|放下|搁下|放稳)(?P<goal>[\w-]{0,14}))?",
    re.I,
)
_LANDING = re.compile(
    r"(?:平稳|直接|慢慢|顺势|随即|轻轻|稳稳|先)?(?:放稳在|放置在|放平在|摆好在|平放在|平铺在|铺平在|倒放到|倒放在)([\w-]{1,14})|"
    r"(?:转|拿|移|举|送|提|递)(?:至|到)(眼前|面前|胸前|视野内)"
)


def _transfer_qualifiers(actions, order):
    """Attach a documented grip source or measured path to one acquisition."""
    from .handling import _ACTIVE, _LIFT
    from .scope import state

    out = []
    for i, b in enumerate(actions):
        p = out[-1] if out else None
        if (
            not p
            or not compatible(p, b)
            or not 0 <= order[b["segmentIds"][0]] - order[p["segmentIds"][-1]] <= 1
            or p["actor"]
            and b["actor"]
            and p["actor"] != b["actor"]
        ):
            out.append(b)
            continue
        x, y = text(p), text(b)
        if (
            b["actionFamily"] == "A"
            and p["actionFamily"] in ("", "A")
            and not p["target"]
            and _GRIP_SOURCE.fullmatch(x)
            and re.match(
                r"^(?:再|并|接着|顺势|然后|随即|慢慢|轻轻){0,2}(?:抓|拿|抽|捏|夹|提|捞|挑|拣|取)(?:起|出|下|走)",
                y,
            )
            and not re.search(
                r"另一|第二|再次|换手|重新|松开|取出|拿起|另取|检查|按下|一手|同时|夹紧|再从",
                x + y,
            )
            and state(x) == state(y) == "完成"
        ):
            _merge(b, p, False)
            b["fragments"].sort(
                key=lambda pair: (order[pair[0]], 0 if pair in p["fragments"] else 1)
            )
            b["segmentIds"].sort(key=order.get)
            b["origin"] = b["origin"] or p["origin"]
            apply_facts(b, x)
            b["linkBasis"] = "取出前先在来源处抓稳，保留抓取条件，未另取第二件"
            out[-1] = b
            continue
        if (
            p["actionFamily"] == "A"
            and not p["target"]
            and p["object"]
            and b["actionFamily"] in ("A", "P", "", "Z")
            and not _LIFT.search(y)
            and not re.search(
                r"中断|另一个|松开|松手|换手|另放|掉落|放下|新目标|另取|另拿|不同|交换|再从|前先|单独|独立",
                x,
            )
            and state(x) == state(y) == "完成"
            and not re.search(
                r"再拿|换手|另一个|另外|另放|重新|再从|用力|施力|定位后|调整|压紧|锁紧|再次|旋转|核对|检查|取出|放下后|手柄|操纵|开关|触发|按压",
                y,
            )
        ):
            move = _MEASURED_MOVE.fullmatch(y)
            landing = _LANDING.fullmatch(y)
            # "Into view" may be a waypoint. Only fix it as the endpoint
            # when an actual inspection interrupts the carry or it ends here.
            # Let the ordinary path resolver handle a negated inspection.
            if (
                landing
                and landing[2]
                and i + 1 < len(actions)
                and actions[i + 1]["actionFamily"] != "VA"
            ):
                landing = None
            if (move and not _ACTIVE.search(y)) or landing:
                if move:
                    site = move["goal"] or move["site"] or b["target"]
                else:
                    site = landing[1] or landing[2]
                if not site or not re.search(
                    r"到|入|拿|抓|再|移动|提起|然后|随后|放稳后|确认", site
                ):
                    _merge(p, b, False)
                    p.update(target=site, verb="移放" if site else p["verb"])
                    apply_facts(p, y)
                    p["linkBasis"] = (
                        "同一取物之后的移程或第一落点，距离沿用原文，不再计取物"
                    )
                    continue
        out.append(b)
    return out


def close(actions, ledger, order):
    """Return original actions for any incomplete or ambiguous sequence."""
    from .handling import (
        _LIFT,
        _DEST,
        _RELEASE,
        _ACTIVE,
        _ALIGN,
        _ALIGNMENT_ONLY,
        _HELD,
        _SOURCE,
        _SEIZE,
        _remove_note,
        _LOCATION_NP,
    )

    actions = _transfer_qualifiers(actions, order)
    ids = tuple(ledger.segments)
    paired = {
        p["segmentIds"][-1]
        for p in actions
        if p["actionFamily"] == "K"
        and p["parameters"].get("类型") == BEND
        and len(p["segmentIds"]) == 2
        and re.fullmatch(
            r"(?:再|随即|接着|随后|然后)?(?:起身|站直身体|站直|直起身子?|直起身体|直腰|起立|挺直腰身|直起腰|直身)(?:后|时)?",
            ledger.segments[p["segmentIds"][-1]]["text"],
        )
    }
    consumed = set()
    for i, a in enumerate(actions):
        if (
            i in consumed
            or a["actionFamily"] not in ("A", "P")
            or a.get("manualFields")
            or a.get("parallelGroup")
            or a.get("boundary")
        ):
            continue
        x = _remove_note(text(a))
        # A named item passed to the other hand within the same manual
        # transport does not by itself establish a second source.
        if (
            a["actionFamily"] == "A"
            and a["object"]
            and not a["target"]
            and _LIFT.search(x)
            and not _RELEASE.search(x)
            and i + 1 < len(actions)
        ):
            handoff = actions[i + 1]
            if (
                i + 1 not in consumed
                and compatible(a, handoff)
                and a["segmentIds"][-1] == handoff["segmentIds"][0]
                and handoff["actionFamily"] == "A"
                and handoff["target"]
                and (
                    transfer := re.fullmatch(
                        r"(?:随后|再)?([左右]手)(?:接过|接住|接下)([\w-]{1,12})，(.+)",
                        text(handoff),
                    )
                )
                and (not a["hand"] or a["hand"] != transfer[1])
                and same_item(a["object"], transfer[2])
                and _DEST.search(transfer[3])
                and not re.search(
                    "同事|对方|另一人|另外|他人|前工位|交接员|工作人员",
                    x + text(handoff),
                )
            ):
                combine(a, handoff)
                consumed.add(i + 1)
                a["hand"] = "双手"
                a["linkBasis"] = "同一操作者在取放途中换手，未出现新的取物点"
                a["assumptions"].append("请核实接物者是否为同一人，及两手控制要求")
                continue
        # A named recipient may be described both as the destination of
        # a carry and the recipient of the hand-off. Require equality, not
        # an arbitrary shared suffix. The intervening walk remains timed.
        if (
            a["target"]
            and re.search(r"(?:带|送|拿|搬|拎)(?:到|往|至|去)", x)
            and not _RELEASE.search(x)
            and not _ACTIVE.search(
                re.sub(r"^操作(?:开始)?前|装配(?=员|工人|人员|工[旁边手跟面])", "", x)
            )
            and not re.search(r"暂放|放下|放到|置于|搁下|放在|放入|定位", x)
        ):
            prev = a
            for k in range(i + 1, min(len(actions), i + 3)):
                b = actions[k]
                if (
                    k in consumed
                    or not _edge(prev, b, order, ledger, ids, a["object"])
                    or not compatible(a, b)
                ):
                    break
                if b["actionFamily"] == "K" and b["verb"] == "行走":
                    prev = b
                    continue
                if (
                    b["actionFamily"] == "P"
                    and (
                        hand_off := re.fullmatch(
                            r"(?:到达后|随即|直接|然后|到达|接着|后|便|把它|将它|将其){0,3}(?:递给|交给|交到|递到|交予)([\w-]{1,12}?)(?:手里|手中)?",
                            text(b),
                        )
                    )
                    and hand_off[1]
                    == re.sub(r"(?:身边|面前|跟前|那儿|处|那里)$", "", a["target"])
                ):
                    combine(a, b)
                    a["linkBasis"] = "同一收件人，递交是连续移送的终点，保留身体动作"
                    consumed.add(k)
                break
        approach = _open_approach(a, x)
        held_move = (
            a["actionFamily"] == "P"
            and approach
            and (
                _HELD.search(x)
                or a.get("heldConfirmed")
                or re.search("手中|拿着|握着|抱着|夹持", x)
            )
        )
        if a["target"] and not approach or a["actionFamily"] == "P" and not held_move:
            continue
        if (
            a["origin"]
            and (lift := _LIFT.search(x))
            and _LOCATION_NP.fullmatch(x, lift.end())
        ):
            x = x[: lift.end()]
        if (
            not x
            or _DEST.search(
                re.sub(
                    r"((?:从|由)[^，。；]{0,12}架)上(?=.{0,6}(?:取|提|拿|抱|夹|捏|捡|拾|搬|抓|摘|拎))",
                    r"\1",
                    x,
                ).replace("拿到", "")
            )
            and not approach
            or _RELEASE.search(x)
            or not (
                _LIFT.search(x)
                or _SEIZE.search(x)
                or held_move
                or re.search("拿到", x)
                or re.search(r"接过|接到|接住|接下|接来|接取|接收", x)
            )
        ):
            continue
        name = a["object"]
        prior = a
        path = []
        walking = False
        continued = False
        for j in range(i + 1, min(i + 8, len(actions))):
            b = actions[j]
            y = _remove_note(text(b))
            if not y and (_TRAVEL.fullmatch(text(b)) or _VIA.fullmatch(text(b))):
                y = text(b)
            if (
                j in consumed
                or not _edge(prior, b, order, ledger, ids, name, paired)
                or not compatible(a, b)
            ):
                break
            continued = continued or any(
                _continued(ledger.segments[sid]["text"], name)
                for sid in ids[
                    order[prior["segmentIds"][-1]] + 1 : order[b["segmentIds"][0]]
                ]
            )
            # A different destination after a walk is not a second patient.
            scoped = y
            if walking and b["actionFamily"] == "P":
                scoped = re.sub(
                    r"((?:移|放|送|摆|搁|递)(?:到|至|在|往|入|上))另(?:一[个张台只座层]?|外一[个张台只座层]?)(?=[\w-]{0,8}(?:架|桌|工位|台|货车|料箱|托盘|小车|线边|工作站))",
                    r"\1",
                    y,
                    count=1,
                )
            if (
                not y
                or _SCOPE.search(scoped)
                or re.search(
                    r"拿起|重新取|取出|另外|按下|取下|扳动|压下|核实|确认|目检|拧紧|目视|核对|独立检查|视觉判断|开动|拿走|放弃|检查(?:是否|其|有无)",
                    scoped,
                )
            ):
                break
            if b["actionFamily"] == "K" and (
                b["verb"] in ("行走", "站起", "直起", "站直")
                or b["parameters"].get("类型") == BEND
            ):
                if re.search("往返|来回|停下|检查|换手", y):
                    break
                walking = True
                prior = b
                continue
            if b["actionFamily"] in ("B", "VA", "K", "H", "PROC"):
                break
            method = phase(y)
            if not method and b["actionFamily"] in ("", "P") and _continued(y, name):
                method = "control"
            if method == "approach" and (
                not _target(name, y)
                or _COMPLETED_SITE.search(y)
                or _LIFT.search(y)
                or _RELEASE.search(y)
            ):
                break
            align = re.fullmatch(
                r"(?:轻轻|仔细|顺势|先|再|最后)?(?:对准|对齐|对正|对好)([\w-]{1,9})", y
            )
            if method or (
                (path or approach)
                and not re.fullmatch(
                    r"(?:稳稳|顺势|轻轻|慢慢|小心)?(?:放稳|放平|放妥|放好|就位|放下)", y
                )
                and (
                    _ALIGNMENT_ONLY.fullmatch(y)
                    or (
                        align
                        and not _ACTIVE.search(y)
                        and not _LIFT.search(y)
                        and not _DEST.search(y)
                        and j + 1 < len(actions)
                    )
                )
            ):
                if method == "before alignment" and not (
                    j + 1 < len(actions) and _ALIGN.search(text(actions[j + 1]))
                ):
                    break
                if method == "orientation" and re.search(
                    "另|换|旋紧|翻开|[0-9]|拧|几次|重复|用力", y
                ):
                    break
                if (
                    method == "orientation"
                    and "角度" in y
                    and not re.search("一面|一边|途中|移动中|过程中|随移动|边移动边", y)
                ):
                    break
                path.append(j)
                prior = b
                continue
            # An earlier parser may have bound the orientation to its
            # landing. Reuse the latter as a terminal, never as a new lift.
            orientation, sep, landing = y.partition("，")
            if (
                not sep
                and (chain := _ORIENT_THEN.fullmatch(y))
                and _ORIENT_WITHOUT_NEW_GOAL.fullmatch(chain["adjust"])
            ):
                orientation, sep, landing = chain["adjust"], "后", chain["landing"]
            bound = bool(
                sep
                and phase(orientation) in ("orientation", "approach")
                and _target(name, orientation)
                and _DEST.search(landing)
                and not _LIFT.search(orientation)
            )
            if (
                sep
                and phase(orientation) == "control"
                and _DEST.search(landing)
                and not _SCOPE.search(landing)
            ):
                bound = True
            if bound and b["actionFamily"] in ("P", "A") and not _LIFT.search(y):
                y = landing
            elif not (path or walking or approach or continued) or b[
                "actionFamily"
            ] not in (
                "P",
                "",
            ):
                break
            terminal = _ARRIVE.sub("", y) if walking else y
            mating = (
                re.fullmatch(
                    r"(?:与|和)([^，。；]{1,12}?)(?:完全)?(?:贴合|对合|靠紧|对齐|接合)",
                    terminal,
                )
                if path
                else None
            )
            if approach and _COMPLETED_SITE.search(
                re.sub("放在|放到|搁在|搁下|放下|落在", "", terminal)
            ):
                break
            settle = bool(
                path
                and re.fullmatch(
                    r"(?:稳稳|顺势|轻轻|慢慢|小心)?(?:放好|放下|放稳|放平|就位|落稳|装好|放妥|放到底|插到底|推到底)",
                    terminal,
                )
            )
            if (
                _LIFT.search(terminal)
                or _ACTIVE.search(terminal)
                or _SOURCE.search(terminal)
                or (
                    _HELD.search(terminal)
                    and not re.search(
                        r"(?:递给|交给|递到|交到|送交|交予|转交给)(?![左右双]手)[\w-]{1,10}手(?:里|中|上)$",
                        terminal,
                    )
                )
                or not (
                    _DEST.search(terminal)
                    or mating
                    or settle
                    or path
                    and re.fullmatch(
                        r"(?:[朝向对]着?[\w-]{1,8})?铺(?:下去|上去|下|开|平)", terminal
                    )
                )
                or not _target(name, terminal)
                or not mating
                and not re.match(
                    r"^(?:[左右双]手|顺手|顺势|沿|先|直接|然后|慢慢|就|再|接着|把|将|轻轻|最后|紧接|朝|用|向|平稳|稳稳|在.{1,9}(?:附近|旁|前|处|上|边)(?=放|交给|递给|搁)|一面|大约|大致|松弛配合|紧密配合|一起|一直|随手|随即|对准|对着|小心|放|移|送|搬|靠|挂|插|摆|递|交给|交到|塞|搁|装|贴|套|落|铺|推|压|安|卡|滑|嵌|丢|扔|投|置)",
                    terminal,
                )
            ):
                break
            if any(
                distinct_sites(actions[k]["target"], b["target"]) for k in (i, *path)
            ):
                break
            if (
                b.get("frequency")
                and a.get("frequency")
                and a["frequency"] != b["frequency"]
            ):
                break
            for k in path:
                other = actions[k]
                _merge(a, other, False)
                a["method"] = "、".join(filter(None, (a["method"], text(other))))
                apply_facts(a, text(other))
            if bound:
                a["method"] = "、".join(filter(None, (a["method"], orientation)))
            if mating:
                b["target"] = mating[1]
                b["verb"] = "贴合"
            if (
                b["target"] in ("位", "底")
                and a["target"]
                and terminal.endswith(("到位", "到底"))
            ):
                # 到位 and 到底 are results, not the name of an object.
                site = _NEAR.sub("", a["target"]).rstrip("的")
                if site:
                    b["target"] = site
                    a["method"] = "、".join(filter(None, (a["method"], terminal)))
            if settle and not b["target"]:
                if a["target"] and _NEAR.search(a["target"]):
                    b["target"] = _NEAR.sub("", a["target"]).rstrip("的")
                else:
                    for k in reversed(path):
                        if aligned := re.fullmatch(
                            r"(?:轻轻|仔细|顺势|先|再|最后)?(?:对准|对齐|对正|对好)([\w-]{1,9})",
                            text(actions[k]),
                        ):
                            b["target"] = aligned[1]
                            break
            combine(a, b)
            if not a["object"] and name:
                a["object"] = name
            a["linkBasis"] = (
                "按连续控制同一物件，途中调姿或行走服务于同一落点，身体动作另计"
            )
            consumed.update([*path, j])
            break
    return ordered([a for i, a in enumerate(actions) if i not in consumed], order)
