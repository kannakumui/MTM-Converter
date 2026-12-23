"""Local semantic boundaries, with half-open Python code-point offsets.

A child is a piece of context for the existing ledger. It may contain several
predicates (for example a pickup and its destination or two concurrent hands).
A punctuation mark introduced on the working copy owns no source characters.
"""
from __future__ import annotations

from . import patterns as re
from bisect import bisect_left
from typing import NamedTuple

from . import lexicon, bps
from .distribution import count_changes
from .physical import _ACQUIRE, _POSITION, _DEFORM, _SEPARATE
from .roles import GRIP, LINK, MEASURE, nominal_context, result_end
from .scope import CONDITION, implied_continuation, retracted, state
from .semantic import (
    ACTOR, BODY, CHECK, CONTROL, HAND, PICK, PLACE, PRESS, REPOSITION, SCAN,
    WAIT, Z, _META, _MISSING_FIELD,
)
from .semantic_facts import NUM


class _Part(NamedTuple):
    start: int
    end: int
    kind: str
    reason: str
    uncertain: bool = False


# Longest, role-specific heads go first. The industrial trie supplies additional
# verbs and protects equipment names, control names, tools and compounds.
_HEAD = re.compile(
    rf"(?P<inspect>{CHECK}|核对|核验|检视|复查|检验|查验)"
    rf"|(?P<process>{WAIT}|自动运行|自动启动)"
    rf"|(?P<body>{BODY}|站起身?|直起|起身|直腰)"
    rf"|(?P<link>{LINK})"
    rf"|(?P<release>松手|放开手|松开(?:手指|[左右双]手)(?!中)|松开(?=$))"
    rf"|(?P<hold>{GRIP}|扶着|扶持|握紧|支撑)"
    rf"|(?P<pick>{PICK}|{_ACQUIRE})"
    rf"|(?P<place>{PLACE}|移向|对准|对齐|对正|留在)"
    rf"|(?P<orient>{REPOSITION}|{_POSITION}|转向|调姿)"
    rf"|(?P<work>{SCAN}|{PRESS}|{Z}|{_DEFORM}|{_SEPARATE}|测量|组装|安装|拆卸|剪切|施压|施力)"
)
_CONCEPT = {
    'acquire': 'pick', 'hold': 'hold', 'release': 'release', 'transfer': 'link',
    'assemble': 'place', 'move': 'place', 'place': 'place', 'orient': 'orient',
    'force': 'work', 'deform': 'work', 'control': 'work', 'tool': 'work',
    'inspect': 'inspect', 'body': 'body', 'process': 'process',
}
_HAND = re.compile(HAND)
_SUBJECT = re.compile(rf"{ACTOR}|{HAND}")
_SEQ = r"然后|随后|接下来|紧接着|接着|最后|再接着|之后|过后|继而|随即|但(?:是)?|然而|却|同时|同步|一边|另一边|再|又|并且|并|且|后(?!退)"
_MODAL = (
    r"并没有|没有|还没(?:有)?|没(?:有)?(?:能|再)?|并未|尚未|仍未|还未|未(?:能|曾)?|不能|无法|"
    r"不要|不再|不需要|不必|不用|不曾|不|无需|准备|打算|计划|想要|试图|尝试|正在|可能|似乎|疑似|"
    r"如果|假如|若(?!干)|一旦|否则|将要|即将"
)
_MODIFIER = (
    rf"{_SEQ}|{ACTOR}|{HAND}|{_MODAL}|只(?:是)?|仅(?:仅)?|已经?|实际(?:上)?|确实|"
    r"按顺序|按要求|按次序|完成后|仍然?|也|都|还|去|又|先|再次|另行|另外|重新|单独|独立|继续|一起|直接|"
    r"逐(?:个|件|颗|一|片|根|条)|各自|分别|依次|连续|重复|缓慢|用力|小心|轻轻|"
    r"迅速|准确|精确|紧密|松弛|大约|粗略|往复|单向|手动|进行|向[上下左右前后]|而是|设备|机器|一次性?|一把|其后"
)
# Match a finite suffix by reading modifiers backwards. Avoid ambiguous nested
# repetition on long transcripts (e.g. many consecutive 再/又).
_PRE = re.compile(rf"(?:{_MODIFIER})$")
_ARGUMENT = re.compile(r"(?:把(?!手)|将(?!要)|从|由|使用|借助|(?<![专使通常备待留适试选])用(?!力|于|的))[^，；。！？]{1,28}$")
_PROPERTY = re.compile(r"是否|有无|有没有|能否|可否|有没|是不是|未发现|没发现|没有发现")
_RESULT = re.compile(r"到位|合格|正常|熄灭|点亮|亮起|完好|关闭|松动|缺陷|异常|破损|磨损|完毕|完成|结束|成功|牢固|平整|一致")
_NOUN = re.compile(r"(?:工位|工装|区域|装置|方向|状态|精度|难度|工具|机构|台|区|位|枪|器|夹具|机头)(?:[内外中上下处旁前后边里]|$|[，；。]|取|拿|抓|放|将|把)")
_PURPOSE = re.compile(r"以便|为了|用来|用于|从而|确保|直至|直到|使其|让其")
_TAIL = re.compile(rf"(?:其余|余下|剩余|剩下|还剩|另外(?={NUM})|余(?={NUM}))")
_OUTCOME = re.compile(
    r"(?:但(?:是)?|而|随后|结果)?(?:设备|机器|电机|指示灯|信号灯|红灯|绿灯|显示屏|系统)"
    r"(?:仍然?|依然|并|却|还|尚)?(?:没(?:有)?|未|不)"
    r"(?:动作|运行|启动|响应|反应|报警|亮起?|点亮|熄灭|复位|转动|停止|显示|变化|改变)"
)
_HARD = re.compile(r"[。！？；\n]|(?<![a-zA-Z])\.(?![\da-zA-Z])")
_BREAK = re.compile(r"[，。！？；\n]+|(?<![a-zA-Z])\.(?![\da-zA-Z])")
_TIME = r"(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,，]\d{1,3})?"
_LABEL = re.compile(
    rf"(?<![A-Za-z0-9.])(?:[\[【(]?{_TIME}(?:(?:-->|[-~至–—]){_TIME})?[\]】)]?|"
    r"(?:第?步骤)?(?:\(\d+(?:\.\d+)*\)|\d+(?:\.\d+)*[、.)]|第[一二三四五六七八九十\d]+步|[一二三四五六七八九十]+、))"
    r"(?=[\u3400-\u9fff])"
)
_PARENS = {"(": ")", "[": "]", "【": "】", "《": "》", "「": "」", "“": "”", "{": "}"}
_WIDTH = str.maketrans({
    **{i: i - 0xFEE0 for i in range(0xFF01, 0xFF5F)},
    **{ord(c): v for c, v in zip(",;?!，；？！｡", "，；？！，；？！。")},
})


def _protected(text):
    """Mask only balanced ranges. A missing bracket cannot hide the tail."""
    chars = list(text)
    stack = []
    for i, c in enumerate(text):
        if c in _PARENS:
            stack.append((i, _PARENS[c]))
        elif stack and stack[-1][1] == c:
            start, _ = stack.pop()
            if not stack:
                chars[start:i + 1] = "＿" * (i + 1 - start)
    return "".join(chars)


def _normalize(source):
    chars, at, pauses = [], [], set()
    previous = -1
    for i, c in enumerate(source.translate(_WIDTH)):
        if c.isspace() or c in "\u200b\ufeff":
            continue
        if chars and i != previous + 1:
            pauses.add(len(chars))
            if chars[-1].isascii() and chars[-1].isalnum() and c.isascii() and c.isalnum():
                # Do not fuse two model tokens or adjacent independent numbers.
                chars.append(" ")
                at.append(previous + 1)
        chars.append(c)
        at.append(i)
        previous = i
    at.append(previous + 1)
    masked = _protected("".join(chars))
    for i, c in enumerate(chars):
        if masked[i] == "＿" and c in "，；。！？":
            chars[i] = "、"
        if c == "，" and 0 < i < len(chars) - 1 and chars[i-1].isdigit() and chars[i+1].isdigit():
            chars[i] = ","
    return "".join(chars), at, pauses


def _heads(text):
    """Combine lexical slots and productive Chinese result complements in order."""
    nouns = set()
    words = {}
    for h in lexicon.match(text):
        if not h["primary"]:
            continue
        i, j = h["start"], h["end"]
        if h["slot"] in ("OBJ", "TOOL", "SRC", "DST", "EQP", "ATTR"):
            nouns.update(range(i, j))
        elif h["slot"] in ("VERB", "PROC") and h["concepts"]:
            j = result_end(text, i, j, h["concepts"])
            if j == i + 1:
                prefix = text[max(0, i-32):i]
                if not (_PRE.search(prefix) or _ARGUMENT.search(prefix)):
                    continue
            kind = _CONCEPT.get(h["concepts"][0])
            if kind:
                words.setdefault(i, (j, kind))
    for m in _HEAD.finditer(text):
        # A short cue must not split a longer phrase or a tool name.
        existing = words.get(m.start())
        if not existing or existing[0] <= m.end():
            words[m.start()] = (m.end(), m.lastgroup)
    previous = -1
    for i in sorted(words):
        end, kind = words[i]
        if i < previous or bps.MODIFIER.match(text, i):
            continue
        verb = text[i:end]
        if i in nouns and end - 1 in nouns and kind not in ("place", "process", "body"):
            continue
        # Local windows are for disambiguation only. The returned span is never
        # cut by a window edge, including on continuous transcripts.
        left = text[max(0, i - 48):i]
        right = text[end:end + 48]
        # An attributive grip, control label or travel measurement is not
        # another action head. Keep these words in their governing phrase.
        if (verb in ("抓", "拿", "握", "抓取", "拿取") and left.endswith(("好","难","容易","费劲","便于","不易"))
                and (right.startswith("的") or not right)):
            continue
        if (right.startswith("键") and re.search("按|点|触|推|拨", left)
                or verb == "走" and re.search(r"(?:手[指臂腕]?|指尖|行程|每转|回程|各|归位|放回).{0,7}$", left)
                and re.match(rf"了?{NUM}(?:厘米|毫米|cm|mm)", right, re.IGNORECASE)):
            continue
        if nominal_context(left + verb + right, len(left), len(left) + len(verb)):
            continue
        if ((kind in ("inspect", "work", "orient") and _NOUN.match(right))
                or (re.match(CONTROL, right) and verb in ("启动", "复位", "确认", "停止", "检测", "急停"))
                or (verb in ("取", "拿", "放置", "抓取") and re.match("消|难度|精度|困难|容易", right))
                or (verb in ("拧", "手拧") and left.endswith("扳") and right.startswith("紧"))):
            continue
        previous = end
        yield i, end, kind


def _onset(text, floor, pos, kind):
    """Attach the actor, modality, instrument and source to the next predicate."""
    border = max(floor, pos - 64)
    while pos > border:
        prefix = text[border:pos]
        cue = _PRE.search(prefix)
        if not cue and kind=="inspect":
            cue = re.search(
                r"(?:在|于)(?:[\w-]{0,7}?(?:灯光?|光源|光线|亮光|照明|背光|强光|自然光|阳光|台灯|日光|放大镜)(?:下方?|旁|之下)|"
                r"[\w-]{0,7}?(?:窗口|视窗|铭牌|表盘|看板|屏幕|显示器|镜头|探头|仪器)(?:旁|处|前|上|里|前面))$",prefix
            )
        if not cue and kind in ("work","process","orient"):
            cue = re.search(r"(?:来回|反复|往复|往返|单向|双向|短程|一再|连续)$",prefix)
        if cue and cue[0] == "只" and re.search(rf"{NUM}$", prefix[:cue.start()]):
            break
        if not cue:
            cue = _ARGUMENT.search(prefix)
            if cue and cue[0].startswith("把") and re.search(rf"{NUM}$",prefix[:cue.start()]):
                # The handle classifier (一把刷子) belongs to the previous noun.
                cue = None
            if cue and cue[0].startswith(("从", "由")) and kind != "pick":
                cue = None
        if not cue:
            break
        pos = border + cue.start()
    return pos


def _attribute(prev, prefix, bridge, tail):
    if prev != "inspect":
        return False
    # A property predicate (检查阀门是否关闭) is not a second operation.
    if _SUBJECT.search(bridge) or re.search(r"然后|随后|接着|最后|再|但|另外|并将", bridge):
        return False
    if re.search(r"未|没|不|已", bridge):
        # 检查开关未按下, as opposed to 检查灯未按下开关.
        return bool(not tail or re.match(rf"到位|到底|成功|完成|正常|{_SEQ}|{HAND}|{_MODAL}", tail))
    if _PROPERTY.search(prefix) and not _RESULT.search(prefix) and len(prefix.rsplit("是否", 1)[-1]) < 3:
        return True
    return False


def _atoms(text, start, end, pauses):
    """Locate semantic events inside a punctuation-free stretch."""
    phrase = text[start:end]
    from .control_evidence import single_operation
    from .intent import intent
    from .posture import _END, _START
    from .qualifiers import kind as qualifier
    from .scope import unseen, guided_operation, result_boundary, visual_guidance
    from .process_scope import mechanical, passive_wait, operator_return, holding_interval, embedded_wait, non_work_context
    from .cycle_note import condition as cycle_condition
    from .purpose import read as purpose
    frame = purpose(phrase)
    if frame and frame.goal not in ("调整","放置"):
        yield _Part(start,end,"note" if frame.goal=="伴随撤手" else "body" if frame.goal=="行走" else "work",frame.basis)
        return
    if cycle_condition(phrase):
        yield _Part(start,end,"note","工作循环的回程或计次条件")
        return
    if note := non_work_context(phrase):
        yield _Part(start,end,"note",note)
        return
    if unseen(phrase):
        yield _Part(start,end,"note","未观察到人员执行")
        return
    if visual_guidance(phrase):
        yield _Part(start,end,"note","目视仅引导定位")
        return
    # Split an arrival complement before a separate control operation.
    # Keep the entire equipment name on the arrival side (e.g. 按钮旁).
    if m := re.match(
        r"^(?:到达?|走至|走到|抵达|来到|行至)[^，。；]{1,14}?(?:前面?|旁边?|边|处|跟前|面前|一侧)(?:后|时)?"
        r"(?=(?:就|随即|再|用手|伸手|轻轻?|直接|马上){0,3}(?:按(?!钮|键)|点(?:击|一下)|扳动|拨动|踩[下动]|触碰|触摸|转动)[^，。；]{0,10}?(?:键|开关|按钮|拨杆|手柄|踏板|旋钮))",phrase
    ):
        cut=start+m.end()
        yield _Part(start,cut,"body","行走的终点")
        yield from _atoms(text,cut,end,pauses)
        return
    if (result_endpos:=result_boundary(phrase)):
        cut=start+result_endpos
        yield _Part(start,cut,"inspect","判断结论，保留随后的操作")
        yield from _atoms(text,cut,end,pauses)
        return
    if (guidance:=guided_operation(phrase)):
        cut=start+guidance
        yield _Part(start,cut,"note","辅助视线与后续动作相连")
        yield from _atoms(text,cut,end,pauses)
        return
    if (interval:=embedded_wait(phrase)):
        left,right=start+interval[0],start+interval[1]
        yield from _atoms(text,start,left,pauses)
        yield _Part(left,right,"process","人工操作之间的等待")
        yield from _atoms(text,right,end,pauses)
        return
    if (wait_start:=holding_interval(phrase)):
        cut=start+wait_start
        yield _Part(start,cut,"hold","等待前的持有状态")
        yield _Part(cut,end,"process","等待设备动作")
        return
    if (transition:=operator_return(phrase)):
        cut=start+transition
        yield _Part(start,cut,"process","设备动作结束，转回人工操作")
        yield from _atoms(text,cut,end,pauses)
        return
    # A completed automatic interval can end inside a punctuation-free
    # clause. Do not attach the worker's following check to the interval.
    if (m:=re.match(
        r"(?P<interval>.{0,24}?(?:完成|结束|完毕|到位|停止|停稳|静止|复位|亮起|熄灭|凝固|冷却|固化|关闭|打开|门开|门关|就绪|到达|停转)(?:以|之)?后)"
        r"(?=(?:[左右]手|再|随即|随后|立即|先|由工人|操作员|操作者|工人|接着|开始){0,3}"
        r"(?:核对|检查|目检|查看|看|确认|判读|审视|读取|辨认|判断|拿|取|松开|移|搬|按|将|把|抓|抬|扳|提|转身|步行|行走|走|握|拧|拉|点|踩|推|塞|摆|放|安放|挂|取下|插入))",
        phrase
    )) and (passive_wait(m[1]) or mechanical(m[1]) or re.fullmatch(r"(?:检测|测试|试验|扫码|读码|扫描|检漏|压合|测量|校准)(?:完成|结束|完毕)后",m[1])):
        cut=start+m.end()
        yield _Part(start,cut,"process","过程结束条件")
        yield from _atoms(text,cut,end,pauses)
        return
    if mechanical(phrase) or passive_wait(phrase):
        yield _Part(start,end,"process","设备运行或等待")
        return
    if qualifier(phrase) in ('visual','continuity','size','mass','grip','scene','fit','tool','stroke','reach','path','batch'):
        yield _Part(start,end,'note','参数或上下文说明')
        return
    from .actuation import _REQUIREMENT, _FOLLOW, _DIRECTION_NOTE, direct_consequence, combined_selection, separate_selection, _EACH_ONCE
    if _EACH_ONCE.fullmatch(phrase):
        yield _Part(start,end,"note","不同控制件分别计次")
        return
    if cut:=separate_selection(phrase):
        yield from _atoms(text,start,start+cut,pauses)
        yield from _atoms(text,start+cut,end,pauses)
        return
    if combined_selection(phrase):
        yield _Part(start,end,"work","同一控制件的组合选位")
        return
    if _DIRECTION_NOTE.fullmatch(phrase) and phrase.startswith(("每次","每一下","后续")):
        yield _Part(start,end,"note","重复操作的单向行程说明")
        return
    if _FOLLOW.fullmatch(phrase) and re.search("[握抓][稳紧住]不放",phrase):
        yield _Part(start,end,"work","维持握持并选位")
        return
    if direct_consequence(phrase):
        yield _Part(start,end,"work","控制件操纵及设备响应")
        return
    from .professional import _MANUAL_REPEAT, _RETURN_CONDITION
    if _MANUAL_REPEAT.fullmatch(phrase) or _RETURN_CONDITION.fullmatch(phrase):
        yield _Part(start,end,"note","单次行程及控制件回位条件")
        return
    if _REQUIREMENT.fullmatch(phrase):
        yield _Part(start,end,"note","控制件附加施力要求")
        return
    from .handling import _IN_TRANSIT, manual_return
    if "回" in phrase and (ret := manual_return(phrase)) and re.match(
        r"(?:然?后|之后|再|接着|随后|并)(?=拿|取|提|抓|按|踩|检查|确认|查看|观察|读|扳|搬|把|将|[左右双]手|操作员|走|步行)",phrase[ret.end():]
    ):
        cut=start+ret.end()
        yield _Part(start,cut,"place","原位置与后续动作分开")
        yield from _atoms(text,cut,end,pauses)
        return
    from .carry_path import phase as carry_phase
    if _IN_TRANSIT.fullmatch(phrase) or carry_phase(phrase) == "orientation":
        yield _Part(start,end,"orient","移动中的朝向变化，核对持物关系")
        return
    from .strokes import point_work
    if pair := point_work(phrase):
        cut=start+pair.start("work")
        yield _Part(start,cut,"place","移动至明确使用点")
        yield _Part(cut,end,"work","在该点独立加工")
        return
    if parsed := intent(phrase):
        yield _Part(start, end, parsed[0], "单一谓词及其受事或目标")
        return
    if _END.fullmatch(phrase) or _START.fullmatch(phrase) or re.fullmatch(
        r"(?:工人|操作者|操作员)?(?:俯身弯腰|弯腰俯身|弯腰俯下身|屈膝下蹲|蹲下身子?|直起腰来|站起身来|挺直腰身?)",phrase
    ):
        yield _Part(start, end, "body", "完整姿态变化")
        return
    if (released := re.match(r"(?:[左右双]手)?(?:放手|松手|松开手|放开手)后",phrase)) and single_operation(phrase[released.end():]):
        cut=start+released.end()
        yield _Part(start,cut,"release","解除持物")
        yield _Part(cut,end,"work","放手后独立执行")
        return
    if single_operation(phrase):
        yield _Part(start, end, "work", "单一操作目的")
        return
    from .semantic_facts import batch_offset
    prefix = batch_offset(phrase)
    if prefix == len(phrase):
        yield _Part(start, end, "", "按批分摊条件")
        return
    from .scope import attribute_spans
    # A non-executed condition modifying the patient belongs inside its
    # noun phrase. The normalized mask has identical source indices.
    mask=list("＿"*prefix + phrase[prefix:])
    for x,y in attribute_spans(phrase):
        mask[x:y]="＿"*(y-x)
    tokens = list(_heads("".join(mask)))
    cuts = {0: ("", "原文起点")}
    last = None
    for i, (pos, stop, kind) in enumerate(tokens):
        if not last:
            # A new independent inspection / actor may follow an operation
            # whose verb has no lexicon entry. Keep that prefix for review.
            bound = _onset(phrase, 0, pos, kind)
            lead = phrase[:bound]
            new_actor = _SUBJECT.search(phrase[bound:pos])
            distinct = (kind in ("inspect", "body") or new_actor or
                        re.search(_SEQ, phrase[bound:pos]))
            if (distinct and len(lead)>=5 and not _PURPOSE.search(lead) and
                re.search(rf"{ACTOR}|{HAND}|从|由|把|将", lead) and
                re.search(r"(?:从|由).{1,20}?(?:中|内|里|上).{3,}$|.{2,}(?:后|完毕|完成)$", lead)
                and not re.search(r"用|借助|利用|为了|准备用|以便", lead)):
                cuts[bound] = (kind, "独立动作前有待核范围")
            else:
                cuts[0] = (kind, "原文起点")
            last = (pos, stop, kind)
            continue
        begin, floor, prev = last
        bound = _onset(phrase, floor, pos, kind)
        gap = phrase[floor:bound]
        bridge = phrase[bound:pos]
        after = phrase[stop:tokens[i+1][0] if i + 1 < len(tokens) else stop + 32]
        if _attribute(prev, phrase[begin:pos], bridge, after):
            continue
        # A tool or action purpose, a shared patient and an equipment outcome
        # are part of the same assertion. They do not take new scope.
        if (_PURPOSE.search(gap) and not _SUBJECT.search(bridge) and not re.search(
            rf"{_SEQ}|{_MODAL}", bridge
        )) or (
            prev == "process" and (kind == "process" or re.search(r"设备|机器|自动", gap))
            and not re.search(r"完成|结束|完毕|随后|然后", gap + bridge)
        ):
            continue
        if not gap and not _SUBJECT.search(bridge) and not re.search(_MODAL, bridge) and not re.search("随后|然后|接着|最后|而是|但是?", bridge):
            if prev not in ("body", "release", "link") and kind not in ("body", "release"):
                if not (prev == "place" and kind in ("place", "work") and bridge) and not (
                    prev == "work" and kind == "inspect"
                ):
                    continue
        if (kind == prev == "work" and re.match(SCAN, phrase[pos:])
            and re.search(r"(?:扳机|触发键|扫码键|启动键)(?:来|进行|以便|以|完成)?$", phrase[floor:pos])):
            # The scan is the purpose of the trigger, not a second stroke.
            continue
        if kind in ("work", "release") and prev == "work" and re.match("松开|释放", phrase[pos:]) and re.search(CONTROL, gap):
            continue
        if prev == "work" and kind == "orient" and not re.search(rf"{_SEQ}|{HAND}|{_MODAL}", bridge):
            continue
        if prev == "link" and _HAND.match(gap) and not _SUBJECT.search(bridge):
            bound = floor + _HAND.match(gap).end()
        # Keep the receiving hand with the handover, not the next operation.
        if prev == "link" and (m := _HAND.match(phrase, floor)):
            bound = max(bound, m.end())
        if re.fullmatch(r"(?:先|再|随后|接着|然后)?(?:将|把|从|在|由|向|对|用|借助|手持)", phrase[:bound]):
            continue
        if bound <= 0 or bound >= len(phrase):
            continue
        reason = (
            "执行状态变化" if re.search(_MODAL, bridge) else
            "手别或执行者变化" if _SUBJECT.search(bridge) else
            "顺序或转折" if re.search(_SEQ, bridge) else
            "停顿后独立动作" if start + bound in pauses else
            "控制权变化" if kind in ("pick", "link", "hold", "release") else
            "独立检查" if kind == "inspect" else "动作或目标变化"
        )
        cuts[bound] = (kind, reason)
        last = (pos, stop, kind)

    # Actual and remaining quantities have their own scope, even if the new
    # clause has no verb (其余两件未做). Never cut inside an object model.
    notes = [(m, "count", "实际完成量或余量") for m in count_changes("".join(mask))]
    for m in _OUTCOME.finditer("".join(mask)):
        index = bisect_left(tokens, (m.start(),))
        if not index or tokens[index-1][2] != "inspect":
            notes.append((m, "process", "设备响应与人工操作分开"))
    for m, kind, reason in notes:
        p = m.start()
        for x in range(p + 1, m.end()):
            cuts.pop(x, None)
        cuts[p] = (kind, reason)
        if not p or kind == "process":
            index = bisect_left(tokens, (m.end(),))
            if index < len(tokens):
                next_head = tokens[index]
                idx = _onset(phrase, m.end(), next_head[0], next_head[2])
                cuts.setdefault(idx, (next_head[2], "补充说明后另起动作"))
    # Do not detach a directional verb from its preposition or a result
    # from its governing action even when other verbs share the same line.
    for cut in tuple(cuts):
        if cut and re.match(r"移动|移开|移走|走动|行走|步行|走去|撤回|收回",phrase[cut:]) and re.search(
            r"(?:向|往|朝)(?:[一-龥]{0,9})?[上下左右前后内外](?:侧|方|面|边)?$",phrase[max(0,cut-15):cut]
        ):
            cuts.pop(cut,None)
        elif cut and re.match("对齐|重合|对正|齐平",phrase[cut:]) and re.search(
            r"(?:转动|翻转|调整|旋转|挪动|移动|推入).{0,14}使(?:(?!随后|然后|接着|检查|确认|再).){1,25}$",phrase[max(0,cut-45):cut]
        ):
            cuts.pop(cut,None)
    points = sorted(cuts) + [len(phrase)]
    for x, y in zip(points, points[1:]):
        if x >= y:
            continue
        k, reason = cuts[x]
        q = phrase[x:y]
        if x and (pair:=point_work(q)):
            cut=start+x+pair.start("work")
            yield _Part(start+x,cut,"place","移动至明确使用点")
            yield _Part(cut,start+y,"work","在该点独立加工")
            continue
        uncertain = (not k and not _META.match(q)) or state(q) == "不确定"
        yield _Part(start + x, start + y, k, reason, uncertain)


def _labels(text, masked):
    for m in _LABEL.finditer(text):
        i, j = m.span()
        if masked[i] == "＿" and masked[j-1] != "＿":
            continue
        if i and text[i-1] == ":":
            continue
        if re.match(rf"(?:{_MODIFIER}|从|将|把|使用|用|借助|向|伸手|[左右双]手)", text[j:j+16]) or _HEAD.match(text, j):
            yield i, j


def _pieces(text, pauses):
    masked = _protected(text)
    labels = list(_labels(text, masked))
    stops = [(*m.span(), "句末标点" if _HARD.search(m[0]) else "标点停顿") for m in _BREAK.finditer(masked)]
    stops += [(i, j, "编号或时间戳") for i, j in labels]
    start, reason = 0, "原文起点"
    ordered = sorted(stops) + [(len(text), len(text), "")]
    for pos,(end, after, why) in enumerate(ordered):
        if why=="标点停顿" and re.match(r"(?:并)?(?:使|向|往|朝|对位|调整方向|整理)",text[after:after+6]):
            from .purpose import read
            if read(text[start:ordered[pos+1][0]]):
                continue
        if start > end:
            continue
        if end > start:
            for k, p in enumerate(_atoms(masked, start, end, pauses)):
                yield p if k else p._replace(reason=reason)
        start = after
        reason = why


def _linked(left, right, a, b):
    """Related clauses remain addressable events within one context segment."""
    if b.reason != "编号或时间戳" and (
        re.fullmatch(r"(?:随后|然后|为了|按顺序|按要求|依次|分别|(?:再|先|随后|然后|接着)?(?:将其|将|把它|把)|完成后|从.{1,24}[上中里内](?:再|又)?)", left)
        or re.fullmatch(r"(?:达到|到达)(?:指定|目标)?位置", right)
    ):
        return True
    if b.reason != "编号或时间戳" and right.upper().startswith("PT"):
        from .purpose import read
        annotation=read(left+"；"+right)
        if annotation and annotation.goal=="过程标注":
            return True
    if b.reason in ("句末标点", "编号或时间戳"):
        return False
    if re.match(r"(?:并)?(?:使|向|往|朝|对位|调整方向|整理)",right):
        from .purpose import read
        if read(left+'，'+right):
            return True
    if retracted(left, right) or re.match("同时|同步|一边|另一边", right):
        return True
    if (a.kind == 'note' or b.kind == 'note'):
        return False
    if _META.match(right) or _MISSING_FIELD.fullmatch(right):
        return True
    from .semantic_facts import batch_offset
    if left and batch_offset(left)==len(left):
        return True
    if b.kind == "count":
        return False
    if re.search(r"^每.+|^重复.+|^画面遮挡$|^看不清$|^可能$|^疑似$", left) and not a.kind:
        return True
    if a.kind == "body" and re.match("到达|抵达|直起|起身|站起", right):
        return True
    if a.kind == "inspect" and re.match("确认|判定|判断|核实|未发现|没发现|没有发现|未见|未检出|未检测到|无异常|没有异常|无明显", right):
        return True
    if a.kind == "hold" and _SUBJECT.search(right) and not re.search("随后|然后|接着|依次", right):
        return True
    status = state(left)
    if implied_continuation(left, right, status):
        return True
    if status != "完成" or state(right) != "完成":
        return False
    if re.search("同时|一边|同步", left) and re.match("然后|随后|接着|再", right):
        return False
    if a.kind in ("pick", "place", "orient", "hold", "link") and b.kind in ("place", "orient", "release", "link"):
        return True
    if re.match("以便|使其|让其|直至|直到|从而|确保", right):
        return True
    return False


def _groups(text, pauses, manual):
    parts = list(_pieces(text, pauses))
    if not parts:
        return
    start = 0
    conditional = False
    for i, p in enumerate(parts):
        q = text[p.start:p.end]
        if p.reason in ("句末标点", "编号或时间戳") or re.search("实际|事实上|已经|确实", q):
            conditional = False
        if i and not manual and not conditional:
            old = parts[i-1]
            prev = text[old.start:old.end]
            if not _linked(prev, q, old, p):
                yield parts[start:i]
                start = i
        if CONDITION.search(q):
            conditional = True
    yield parts[start:]


def _copy_group(source, text, at, group, base):
    """Emit the working text and a monotone boundary map back into the parent."""
    chars, mapping = [], []
    last = None
    for part in group:
        if last is not None:
            # Leave literal punctuation intact if present. A synthetic pause
            # borrows the boundary only and is never a predicate or object.
            gap = text[last:part.start]
            chars.append("；" if _HARD.search(gap) else "，")
            mapping.append(at[last-1] + 1)
        chars.extend(text[part.start:part.end])
        mapping.extend(at[part.start:part.end])
        last = part.end
    if text[last:last+1] == "？":
        chars.append("？")
        mapping.append(at[last])
        last += 1
    mapping.append(at[last-1] + 1)
    first, end = mapping[0], mapping[-1]
    original = source[first:end]
    if not original.strip():
        return
    offsets = None if end - first == len(chars) and all(i == first + j for j, i in enumerate(mapping)) else [base + i for i in mapping]
    return "".join(chars), base + first, base + end, offsets


def split_segments(segments, *, cuts=None):
    """Return legal Segment dictionaries and a trace keyed by collision-free IDs."""
    used = {s["id"] for s in segments}
    children, trace = [], {}
    for segment in segments:
        sid, raw = segment["id"], segment["text"]
        manual = cuts is not None and sid in cuts
        indices = cuts[sid] if manual else []
        if not isinstance(indices, (tuple, list)) or any(type(i) is not int or not 0 <= i <= len(raw) for i in indices):
            raise ValueError("断句位置应为原文片段内的字符偏移")
        bounds = sorted({0, len(raw), *indices})
        chunks = []
        for i, j in zip(bounds, bounds[1:]):
            source = raw[i:j]
            text, at, pauses = _normalize(source)
            for group in _groups(text, pauses, manual):
                copied = _copy_group(source, text, at, group, i)
                if copied:
                    chunks.append((*copied, "手动调整" if manual else group[0].reason,
                                   any(p.uncertain for p in group)))
        if not chunks and raw.strip():
            chunks.append((raw, 0, len(raw), None, "未识别有效动作", True))
        explicit = segment.get("hand", "")
        inherited = "" if explicit and explicit in raw[:8] else explicit
        for no, (text, start, end, mapping, reason, uncertain) in enumerate(chunks, 1):
            child = sid
            if len(chunks) > 1:
                child = f"{sid}~{no}"
                while child in used:
                    child += "~"
                used.add(child)
            actor = _HAND.search(text.split("，", 1)[0])
            hand = actor[0] if actor and not re.search(LINK, text[:actor.start()]) else inherited
            children.append(dict(segment, id=child, text=text, hand=hand))
            trace[child] = dict(parentId=sid, start=start, end=end, reason=reason,
                                ambiguous=uncertain, map=mapping)
    return children, trace


def join_lines(left: str, right: str) -> bool:
    """A physical line break is weak evidence inside an unfinished argument."""
    if not left or not right:
        return False
    l = re.sub(r"\s+", "", left[-96:].translate(_WIDTH))
    r = re.sub(r"\s+", "", right[:96].translate(_WIDTH))
    if not l or not r or _HARD.search(l[-1:]) or _LABEL.match(r):
        return False
    if any(l.count(opener) > l.count(closer) for opener, closer in _PARENS.items()):
        return True
    l = l.rstrip("，")
    if re.search(rf"(?:{_SEQ}|{_MODAL}|{HAND}|将|把|从|由|向|其|它|用|使用|借助|是否|有无|每|逐个|逐件|一边|以便|为了)$", l):
        return True
    if re.match("同时|另一边|一边|且|并|是否|有无|有没有|到位|方向|的|厘米|毫米|公斤|千克|[ckm]m|kg", r, re.I):
        return True
    head = next(_heads(r), None)
    if (head and head[2] in ("inspect", "body") and _onset(r,0,head[0],head[2])==0 and
            not re.search(r"(?:借助|使用|用)[^，；。！？]{1,20}$", l)):
        return False
    if re.search(r"(?:从|由|把|将|使用|借助|用)[^，；。！？]{1,22}$", l) and not list(_heads(re.split("从|由|把|将|使用|借助|用", l)[-1])):
        return True
    if re.search(rf"(?:{PICK}|{PLACE}|{CHECK}|{PRESS}|{REPOSITION}|{Z}|{SCAN}|{NUM}{MEASURE})$", l):
        return not _SUBJECT.match(r)
    bridge = l[-10:] + r[:10]
    edge = min(len(l), 10)
    if any(m.start() < edge < m.end() for m in _HEAD.finditer(bridge)):
        return True
    # A noun, model or unit may wrap after any character. Do not join a new
    # action solely because the preceding line omitted terminal punctuation.
    right_head = head
    if (not next(_heads(l), None) or _META.match(r) or _SUBJECT.match(r)
            or _TAIL.match(r) or next(count_changes(r), None)):
        return False
    if not right_head:
        return True
    return _onset(r, 0, right_head[0], right_head[2]) > 0
