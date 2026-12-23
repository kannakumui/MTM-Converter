"""A material count is evidence, not automatically a cycle count."""

import re
from .semantic_facts import NUM, COUNT, number, review, put
from .roles import MEASURE

PIECES = re.compile(rf"(?<![第每首\d])({NUM})\s*({MEASURE})")
EACH = re.compile(r"逐[个件颗一片条根块只枚支张箱盘台组袋]|分别|依次|轮流|一一|顺次")
BULK = re.compile(
    r"一把|满把|整把|整批|一次(?:性|拿|取|抓)|成批|一起(?:取|抓|拿)|同时(?:取|抓|拿)"
)


# A per-item measurement can separate the count from the noun. Match
# only its immediate noun phrase, never a count in a destination.
_UNIT_MASS = re.compile(
    rf"^(?:各|每只|每个|每件)(?:净)?重(?:量)?(?:为|约|是)?\s*{NUM}\s*(?:公斤|千克|kg|克|g)"
    r"(?:[、且并]?(?:很|比较|较)?(?:容易|困难|易于|难以|难|好)(?:抓取|取出|拿取|夹取|抓|拿|捏))?(?:的)?",
    re.I,
)


def identifies(tail, obj):
    if tail.lstrip(" 的").startswith(obj):
        return True
    if not (m := _UNIT_MASS.match(tail)):
        return False
    head = re.sub(r"^(?:各|每只|每个|每件)[、且的]*", "", obj)
    return bool(head and tail[m.end() :].startswith(head))


def material(text, obj=""):
    data = [
        (number(m[1]), m[2])
        for m in PIECES.finditer(text)
        if not obj or identifies(text[m.end() :], obj)
    ]
    return data[0] if data and len(set(data)) == 1 else (None, "")


def distribute(held, placement):
    raw = "".join(q for _, q in held["fragments"] + placement["fragments"])
    total, _ = material(raw, held["object"])
    if EACH.search(raw) and total is None and not BULK.search(raw):
        held["assumptions"].append(
            "逐件操作的实际件数和抓取批次待确认，暂按一个计码单元"
        )
    if not EACH.search(raw):
        return True
    # An explicit bulk pickup is incompatible with a repeated acquisition.
    if BULK.search(raw):
        placement["object"] = placement["object"] or held["object"]
        if total:
            put(placement, "quantity", total)
        for a in (held, placement):
            a["assumptions"].append("整批拿取与逐件放置分开，核实分配方式和次数")
        return False
    return True


def apply_distribution(a):
    family = a["actionFamily"]
    if family not in ("A", "P", "Z") or not a["object"]:
        return
    text = "".join(q for _, q in a["fragments"])
    n, unit = material(text, a["object"])
    if n is None:
        return
    if n <= 0 or not n.is_integer():
        review(a, "物料数量必须为正整数，请核对原文")
        return
    if n <= 1 or BULK.search(text):
        return
    if family == "Z" and (
        re.search(COUNT, text)
        or a["parameters"].get("类型") == "固定或松开"
        or not EACH.search(text)
    ):
        return  # professional.py owns fixation points and simultaneous fixtures
    if EACH.search(text):
        # Distinguish positive evidence of separate pickups from a count
        # mentioned only on the placement side of a transfer.
        piece = next(
            (
                p
                for p in PIECES.finditer(text)
                if identifies(text[p.end() :], a["object"])
            ),
            None,
        )
        if family == "A" and piece and a["target"]:
            from .semantic import PICK, PLACE

            before = text[: piece.start()]
            after = text[piece.end() + len(a["object"]) :]
            deliberate = EACH.search(before)
            if (
                deliberate
                and re.search(PICK, before)
                and EACH.search(after)
                and re.search(PLACE, after)
            ):
                # No implicit transfer of the target count to the workpieces.
                # Conflicting destinations require a check even for an
                # otherwise entirely specified repetition.
                dest, _ = material(after, a["target"])
                if dest is not None and dest != n:
                    # The workpieces still have a supported quantity. Multiple
                    # pieces may share a position, so never invent a 1:1 map.
                    a["assumptions"].append(
                        f"物料 {int(n)} {unit}，目标 {dest:g} 处。暂按逐件取放 {int(n)} 次，请核实各位置的分配与次数"
                    )
                    a["evidence"] = "inferred"
                put(a, "quantity", n)
                return
        put(a, "quantity", n)
        if family == "A" and a["target"]:
            a["assumptions"].append(
                f"原文 {int(n)} {unit}，暂按逐件连续取放。请确认抓取批次，若整批拿取再分配，应拆为一次取物和逐件放置"
            )
        else:
            a["assumptions"].append(f"按每{unit}操作一次，核实实际次数与共同操作情况")
    else:
        a["assumptions"].append(
            f"物料 {int(n)} {unit}，未明确抓取和放置批次，核实是否整批操作"
        )


# Evidence after a nominal total can restrict one operation, even when the
# speaker omits its verb. Read the assertion separately from denied remnants.
_UNIT = rf"(?:次|遍|处|圈|下|{MEASURE})"
_OP = (
    r"完成|执行|操作|做完|做|处理|加工|进行|安装|装配|装好|装入|装|放入|放置|放|插入|插|"
    r"检查|目检|检验|检|拧紧|拧|锁紧|锁|紧固|按下|按压|按|踩下|踩|取出|拿起|拿取|取|拿|抓取|抓"
)
ACTUAL = re.compile(
    rf"(?:但(?:是)?|其中|实际上?|本次|最后|最终|结果|总共|共计|一共|合计|已(?:经)?|只|仅仅?|才){{0,5}}"
    rf"(?P<denied>并未|尚未|还未|还没(?:有)?|没(?:有)?|未(?:能)?|计划|打算|准备|不(?:再)?|无法)?"
    rf"(?P<op>{_OP})(?:了|过|好)?(?:其中)?(?:的)?(?P<n>{NUM})\s*(?P<unit>{_UNIT})"
)
REMAINING = re.compile(
    rf"(?P<rest>其中|其余|剩余|剩下|余下|余|还有|尚有|另有|另外|另|还剩|剩了?|另外还有|剩余的|其余的)?"
    rf"(?P<n>{NUM})\s*(?P<unit>{_UNIT})(?(rest)(?P<item>[^，。；！？未没]{{0,9}}?))"
    rf"(?:还|仍|都|尚|并|暂时|暂|也|均|全部){{0,2}}"
    rf"(?:没有|没|未|不再|待)(?:能|再|被|实际|进行)?(?P<op>{_OP})?"
)
_OPERATION = (
    ("拿|取|抓", "A"),
    ("按|踩", "B"),
    ("检查|检验|目检|检", "VA"),
    ("拧|锁|紧固", "Z"),
    ("放|插|装", "AP"),
)


def count_changes(text):
    """Yield only amendments with an explicit completion or denial cue."""
    for m in ACTUAL.finditer(text):
        # 只 following a numeral is a classifier, never a limiting adverb.
        if re.search(
            "实际|只|仅|才|总共|合计|共计|一共", text[m.start() : m.start("op")]
        ) or m["op"] in ("完成", "做完", "执行", "处理"):
            yield m
    for m in REMAINING.finditer(text):
        if (
            m["rest"]
            or not m.start()
            or not re.search(
                rf"(?:{_OP}|每|第|共|共计|一共|总共)$",
                text[max(0, m.start() - 8) : m.start()],
            )
        ):
            yield m


def count_target(previous, match, text):
    """Bind abbreviated counts only to a compatible local unit."""
    op = match["op"] or ""
    family = next((f for pat, f in _OPERATION if re.match(pat, op)), "")
    patient = text[match.end() :].strip("，。了的 ")
    if match.re is REMAINING:
        patient = (match["item"] or "").strip("的")
    for a in reversed(previous):
        if family and (not a["actionFamily"] or a["actionFamily"] not in family):
            continue
        if family == "AP" and a["actionFamily"] == "A" and not a["target"]:
            continue
        if (
            patient
            and patient != a["object"]
            and patient not in (a["object"] + "了", "而已")
        ):
            continue
        if not a["actionFamily"] or a["actionFamily"] in ("K", "PROC"):
            return None
        return a
    return None


def amend_quantity(sequence, segment, text, hand):
    """Attach a positive local amendment as evidence, preserving the old total."""
    m = ACTUAL.match(text)
    if not m or m["denied"] or not any(x.start() == 0 for x in count_changes(text)):
        return False
    from .semantic import _merge, _new, _set

    held = sequence.held
    if (
        held
        and sequence.rows
        and held is sequence.rows[-1]
        and not held["target"]
        and held["actionFamily"] == "A"
        and held["object"]
        and re.match("放|装|插", m["op"])
        and m.end() == len(text)
        and not (hand and held["hand"] and hand != held["hand"])
    ):
        # 取五枚，其中只放入三枚: preserving the full pickup is essential.
        a = _new(segment, text, hand or held["hand"])
        _set(a, "P", m["op"], "P01", object=held["object"])
        a["linkBasis"] = "根据前序取物和实际完成量识别部分放置"
        a["assumptions"].append(f"只放置 {m['n']}{m['unit']}，请核实放置批次")
        review(a, "部分放置的目标位置未说明")
        sequence.interrupted = True
        sequence._add(a)
        return True
    target = count_target(sequence.rows[-6:], m, text)
    if not target or (hand and target["hand"] and hand != target["hand"]):
        return False
    _merge(target, _new(segment, text, hand), False)
    return True


def limit_executions(actions, ledger, excluded):
    """Revise only the addressed unit. An object count alone is not a cycle count."""
    from collections import defaultdict
    from .sequence import identity

    residuals = defaultdict(list)
    current = 0
    for exc in excluded:
        if exc["completion"] not in ("否定", "计划", "进行中"):
            continue
        q = exc["quote"]
        r = REMAINING.search(q)
        if not r:
            continue
        sid = exc["segmentId"]
        pos = ledger.order[sid]
        while current < len(actions):
            first = actions[current]["segmentIds"][0]
            if ledger.order[first] > pos:
                break
            current += 1
        prior = [
            a
            for a in actions[max(0, current - 6) : current]
            if identity(a) == identity(ledger.segments[sid])
            and (
                a["segmentIds"][0] != sid
                or ledger.segments[sid]["text"].find(a["fragments"][0][1])
                < exc["start"]
            )
        ]
        a = count_target(prior, r, q)
        if a:
            residuals[id(a)].append((number(r["n"]), r["unit"], r["rest"]))

    for a in actions:
        fragments = a["fragments"]
        actual = []
        raw = []
        for i, (_, q) in enumerate(fragments):
            m = ACTUAL.match(q)
            if (
                i
                and m
                and not m["denied"]
                # 每次只… is the method of a cycle, not a correction to
                # the total completed count of the operation.
                and not re.search(
                    r"(?:每次|每回|每一下|每一回|每个循环)(?:都|均|手指|指尖|拇指|食指|脚|脚尖|手)?$",
                    fragments[i - 1][1],
                )
                and any(x.start() == 0 for x in count_changes(q))
            ):
                actual.append((number(m["n"]), m["unit"]))
            else:
                raw.append(q)
        remaining = residuals.get(id(a), [])
        if not actual and not remaining:
            continue
        source = "".join(raw)
        done, unit = actual[-1] if actual else (None, remaining[0][1])
        rest = remaining[0][0] if remaining else None
        total, _ = material(source, a["object"]) if a["object"] else (None, "")
        if unit in ("次", "遍", "处", "圈", "下") or total is None:
            total = a["quantity"]
        # “实际按了三次，还有两次没按” already reports the completed
        # number. Subtracting from that number would count the denial twice.
        if (
            not actual
            and remaining
            and remaining[0][2] not in ("其中", None)
            and re.search(r"已(?:经)?|实际|只(?:有)?|仅(?:仅)?|做完|完成了", source)
            and not re.search(r"总共|合计|共计|一共", source)
        ):
            done, total = total, None
        if (
            len(set(actual)) > 1
            or len({r[:2] for r in remaining}) > 1
            or (remaining and remaining[0][1] != unit)
            or (total is not None and done is not None and done > total)
            or (total is not None and rest is not None and rest > total)
            or (
                total is not None
                and done is not None
                and rest is not None
                and done + rest != total
            )
        ):
            review(a, "该操作的总数、实际完成数或未执行数存在冲突")
            continue
        if done is None:
            if total is None:
                a["assumptions"].append(
                    "只说明未执行余量，缺少可核实的总数，不能据此推定次数"
                )
                continue
            done = total - rest
        if done <= 0 or not float(done).is_integer():
            review(a, "该操作实际完成量非正整数，请确认是否实际执行")
            continue
        evidence = f"总量 {total:g}{unit}，" if total is not None else ""
        evidence += f"实际完成 {done:g}{unit}"
        if rest is not None:
            evidence += f"，未执行 {rest:g}{unit}"
        cycles = unit in ("次", "遍", "处", "圈", "下")
        per_item = (
            EACH.search(source)
            or a["parameters"].get("类型") == "固定或松开"
            or any("整批拿取与逐件放置" in note for note in a["assumptions"])
        )
        if cycles or (per_item and not BULK.search(source)):
            a["quantity"] = done
            a["assumptions"] = [
                note
                for note in a["assumptions"]
                if "暂按逐件连续取放" not in note and not note.startswith("按每")
            ]
            if not cycles:
                evidence += "，按逐件操作核实次数"
        else:
            evidence += "，批量不等于动作次数"
        a["assumptions"].append(evidence)
