"""Two independent gates surrounding ZEN. Rebuild expectations from source on every edit."""

import hashlib
import json
import re
from collections import Counter, defaultdict

from .policy import card_row, policy
from .professional import evidence_text
from .scope import state
from .semantic import BODY, CHECK, CONTROL, HAND, PICK, PLACE, PRESS, WAIT, WALK, Z
from .semantic_facts import apply_facts, number

PASS = "已通过审核"
MISSING = "缺少必要参数"
AMBIG = "语义存在歧义"
RULE = "规则冲突"
CATEGORY = "类别冲突"
HUMAN = "需要人工审核"
CONFIRMED = "已人工确认"


def fingerprint(data):
    # Browser JSON serialization normalizes integer-valued floats (e.g. 2.0 to 2).
    def canonical(value):
        if isinstance(value, dict):
            return {k: canonical(v) for k, v in value.items()}
        if isinstance(value, (tuple, list)):
            return [canonical(v) for v in value]
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value

    return hashlib.sha256(
        json.dumps(canonical(data), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def signature(a):
    return tuple(a["segmentIds"]), tuple(map(tuple, a["fragments"])), a.get("repeatRole", "")


class EvidenceIndex:
    def __init__(self, refs, actions, traces, excluded):
        self.exact = {}
        self.sources = defaultdict(list)
        self.excluded = defaultdict(list)
        self.counts = Counter()
        self.pairs = defaultdict(list)
        for x in excluded:
            self.excluded[x["segmentId"]].append(x)
        for ref in refs:
            self.exact[signature(ref)] = ref
            self.sources[tuple(ref["segmentIds"])].append(ref)
        for a, trace in zip(actions, traces):
            ids = tuple(e["id"] for e in trace["events"])
            if ids and a["segmentIds"]:
                self.counts[ids, a["repeatRole"]] += 1
            if a["repeatRole"]:
                self.pairs[signature(a)[:2]].append(a)

    def lookup(self, a, trace):
        key = signature(a)
        expected = self.exact.get(key)
        # Manual split operations may lose fragment boundaries. Never assume there
        # was only one goal when a source admits several.
        if expected is None:
            matches = self.sources[key[0]]
            if len(matches) == 1:
                expected = matches[0]
        ids = tuple(e["id"] for e in trace["events"])
        duplicate = self.counts[ids, a["repeatRole"]] > 1
        forbidden = any(
            e["start"] < x["end"] and x["start"] < e["end"]
            for e in trace["events"]
            for x in self.excluded[e["segmentId"]]
        )
        return expected, duplicate, forbidden


def phrase_family(text):
    if re.search(WAIT, text) and not re.search(PICK + "|" + PRESS, text):
        return {"PROC"}
    if (
        re.search(PICK, text)
        and re.search(r"放回|归位|归还", text)
        and re.search("使用|对准|扳手|刀|枪|锤|工具|钳|钻", text)
    ):
        return {"H", "A"}
    if re.search(PICK, text):
        return {"A"}
    if re.search(PRESS, text) and re.search(CONTROL, text):
        return {"B", "Z"}
    if re.search(BODY, text):
        return {"K"}
    if re.search(CHECK, text):
        return {"VA"}
    if re.search(PLACE, text):
        return {"P"}
    if re.search(Z, text):
        return {"Z"}
    if re.search("撕开|拆袋|剥离", text):
        return {"A"}
    return set()


def expected_fields(a):
    f, p = a["actionFamily"], a["parameters"]
    required = []
    if f in ("A", "P", "H", "B") or (f == "Z" and p.get("类型") != "固定或松开"):
        if "距离cm" not in p:
            required.append("距离档")
    if f == "A":
        if "重量kg" not in p:
            required.append("重量档")
        if p.get("重量档", "轻") == "轻" and p.get("重量kg", 0) <= 1:
            required.append("抓取")
    if f in ("A", "P", "H"):
        required.append("放置")
    if f in ("K", "B", "Z", "VA"):
        required.append("类型")
    missing = [k for k in required if k not in p]
    if f and f != "PROC":
        if a["quantity"] is None:
            missing.append("数量")
        if a["frequency"] is None:
            missing.append("频率")
    return missing


def before(a, desc, trace, index, rules, defaults, manual_ref=None):
    issues = []

    def block(kind, msg):
        if msg and not any(r["message"] == msg for r in issues):
            issues.append(dict(stage="编码前", status=kind, message=msg))

    ref, duplicate, forbidden = index.lookup(a, trace) if a["segmentIds"] else (manual_ref, False, False)
    f, p = a["actionFamily"], a["parameters"]
    src = evidence_text(ref or a)
    claimed = phrase_family(desc)
    if f and (
        (claimed and f not in claimed) or (ref and ref["actionFamily"] and f != ref["actionFamily"])
    ):
        block(CATEGORY, "原文、标准动作与所选类别不一致，请核实类别")
    if not a["sourceText"].strip() or not desc.strip(" 。") or not trace["events"]:
        block(MISSING, "缺少原始动作证据或有效描述")
    if forbidden or state(src) not in ("完成", "不确定") or state(desc) not in ("完成", "不确定"):
        block(RULE, "N01 否定、未完成、条件或附带动作不可计码")
    if not ref:
        block(HUMAN, "原文不支持当前拆合边界，需核对动作来源、顺序和独立目的")
    elif ref.get("repeatRole", "") != a["repeatRole"]:
        block(RULE, "B01 重复动作必须保留首次和后续两行")
    if duplicate:
        block(RULE, "同一原文证据重复计码，请核对拆分和数量")
    if a["analysisSource"].startswith("AI") and any(o["completion"] != "完成" for o in a["observations"]):
        block(HUMAN, "模型未证实完成，请对照原文核实动作状态")
    if not f:
        block(AMBIG, "缺少可独立判定的动作类别")
    if (
        f
        and not claimed
        and a["standardDescription"]
        and ref
        and not any(v and v in desc for v in (ref["verb"], src))
    ):
        block(AMBIG, "标准动作与原文动作缺少可核对的对应关系")
    if a["evidence"] != "explicit" or state(desc) == "不确定" or (ref and ref["evidence"] != "explicit"):
        block(AMBIG, "动作发生情况、对象或必要条件尚未证实")
    if ref:
        if ref["actor"] and ref["actor"] != a["actor"]:
            block(RULE, "动作主体与原文不一致")
        if ref["hand"] and a["hand"] != ref["hand"]:
            block(RULE, "动作手别与原文不一致")
        if (
            f not in ("VA", "K", "PROC")
            and a["hand"]
            and (hand := re.search(HAND, desc))
            and hand[0].replace("两手", "双手") != a["hand"].replace("两手", "双手")
        ):
            block(RULE, "标准动作手别与原文不一致")
        for key, label in (("object", "对象"), ("origin", "起点"), ("target", "目标"), ("tool", "工具")):
            value = ref[key]
            if value and (
                a[key] != value
                or (
                    key != "origin"
                    and value not in desc
                    and f not in ("PROC", "")
                    and value not in (ref["method"],)
                )
            ):
                block(RULE, f"{label}与原文不一致或在标准动作中丢失，请核实“{value}”")
            if a[key] and a[key] != value and a[key] not in src:
                block(RULE, f"原文中无法核实{label}")
        if ref["parallelGroup"] != a["parallelGroup"]:
            block(RULE, "并行关系发生变化，请重新核对控制条件")
        for k, v in ref["parameters"].items():
            if p.get(k) != v:
                block(RULE, f"{k}与原文或专业规则不一致")
        for k, label in (("quantity", "数量"), ("frequency", "频率")):
            if ref[k] is not None and a[k] != ref[k]:
                block(RULE, label + "与原始次数、分摊或动作规则不一致")
    check_conditions(a, ref, index, rules, defaults, block)
    if a["standardDescription"] and f:
        check_description(a, ref, src, desc, rules, block)
    for issue in dict.fromkeys([a["issue"], ref["issue"] if ref else ""]):
        for msg in filter(None, issue.split("；")):
            if (
                msg in ("需要实际行走米数", "核实台阶步数")
                and f == "K"
                and a["quantity"]
                and a["quantity"] > 0
            ):
                continue
            block(RULE if "冲突" in msg else MISSING if "需要实际" in msg else HUMAN, msg)
    return issues, ref


def check_conditions(a, ref, index, rules, defaults, block):
    f, p = a["actionFamily"], a["parameters"]
    if f in ("A", "P", "B", "H") and not (a["object"] or a["tool"] or "L02" in a["ruleHints"]):
        block(MISSING, "缺少可核对的动作对象或工具")
    if f == "A" and not a["target"] and (not ref or not set(ref["ruleHints"]) & {"P01", "L02"}):
        block(MISSING, "请明确取物后的目标位置或独立目的")
    if f == "P" and not a["target"]:
        block(MISSING, "请明确已持物的独立放置目标")
    if f == "H" and not re.search("放回|归位|归还", evidence_text(ref or a)):
        block(RULE, "H01 缺少工具放回证据")
    if f == "VA" and not a["object"]:
        block(MISSING, "缺少独立判断对象")
    if f == "K" and p.get("类型") == WALK and a["quantity"] is None:
        block(MISSING, "请填写行走米数、独立转身次数或台阶数")
    if f in ("K", "Z") and not p.get("类型"):
        block(
            MISSING, policy(rules)["B01"]["未明"] if a["repeatRole"] == "following" else "缺少必要动作类型"
        )
    config = policy(rules)
    extra = set(p) - set(config["参数字段"].get(f, []))
    if extra or (p.get("类型") == "固定或松开" and ("距离档" in p or "距离cm" in p)):
        block(RULE, "存在当前类别不适用的参数")
    if f and f != "PROC":
        for k, v in p.items():
            if k in ("重量档", "距离档", "抓取", "放置"):
                allowed = (
                    {1, 2, 3}
                    if k == "距离档"
                    else {c["条件"][k] for c in rules["编码"]["条件表"] if k in c["条件"]}
                )
                if v not in allowed:
                    block(RULE, k + "不符合工序卡")
    if f == "B" and (a["quantity"] if a["quantity"] is not None else defaults["数量"]) != 1:
        block(RULE, "B01 首次启动只计一次，重复执行需单独判 Z")
    if a["repeatRole"]:
        pair = index.pairs[signature(a)[:2]]
        expected = index.exact.get((*signature(a)[:2], "following"))
        if (
            [(k["repeatRole"], k["actionFamily"]) for k in pair] != [("first", "B"), ("following", "Z")]
            or not expected
            or pair[0]["quantity"] != 1
            or pair[1]["quantity"] != expected["quantity"]
            or (pair[0]["frequency"] or defaults["频率"]) != (pair[1]["frequency"] or defaults["频率"])
        ):
            block(RULE, "B01 首次和后续行缺失、顺序、类别、数量或分摊不一致")
        if f == "Z" and p.get("类型") and p["类型"] not in {r["类型"] for r in config["B01"]["后续"]}:
            block(RULE, "Z01 控制件重复操作缺少工具移回或施力固定的依据")
    for k in ("quantity", "frequency"):
        if a[k] is not None and a[k] <= 0:
            block(RULE, "数量和频率须为正数")
    if f and f != "PROC":
        for field, ranges, band in (("重量kg", "重量公斤", "重量档"), ("距离cm", "距离厘米", "距离档")):
            if field in p:
                level = next((val for lo, hi, val in rules["参数"][ranges] if 0 <= p[field] <= hi), None)
                if level is None or p.get(band, level) != level:
                    block(RULE, f"{field}超出范围或与{band}矛盾")
        if p.get("类型") and not any(
            row["类别"] == f and row["条件"].get("类型") == p["类型"] for row in rules["编码"]["条件表"]
        ):
            block(RULE, "类型与工序卡不符")


def check_description(a, ref, src, desc, rules, block):
    f, p = a["actionFamily"], a["parameters"]
    config = policy(rules)
    if ref and f in ("A", "P", "B", "Z", "VA"):
        if ref["origin"] and ref["origin"] not in desc:
            block(RULE, "标准动作缺少原文中的来源位置")
        if f == "A" and ref["target"] and not re.search(PLACE, desc):
            block(RULE, "标准动作缺少明确的放置关系")
        if f in ("B", "Z") and ref["verb"] and ref["verb"] not in desc:
            block(RULE, "执行方式与原文不同")

    if (
        f in ("B", "Z")
        and re.search(CONTROL, desc)
        and a["object"]
        and not re.search(
            r"(?:按下|按动|按压|按|踩下|踩踏|扳动|转动|旋转|触发|拉动|拨动|推动|松开)"
            + re.escape(a["object"]),
            desc,
        )
    ):
        block(RULE, "控制件名称或操作方式与原文不一致")
    if f == "B" and any(w in desc for w in config["B01"]["组合信号"]) and p.get("类型") != "组合":
        block(RULE, "描述中的组合启动条件与类型不符")
    if f == "Z" and a["repeatRole"] == "following":
        if re.search("往复|双向|按下并松开", desc) and p.get("类型") != "动作次序":
            block(RULE, "双向动作与所选周期类型不符")
    if f == "K":
        if (
            ref
            and ref["verb"]
            and ref["verb"] not in desc
            and not (ref["verb"] == "行走" and re.search("走|步行", desc))
        ):
            block(RULE, "身体动作与原文不一致")
    if (
        f in ("A", "P", "H")
        and re.search("拧紧|按下|检查|等待", desc)
        and not re.search("拧紧|按下|检查|等待", src)
    ):
        block(RULE, "标准描述新增了未证实的独立目的")
    verify = dict(actionFamily=f, parameters={}, ruleHints=[], issue="", quantity=None, frequency=None)
    apply_facts(verify, desc)
    for k, v in verify["parameters"].items():
        if p.get(k) != v:
            block(RULE, f"标准描述中的{k}与参数不一致")
    if verify["quantity"] is not None and verify["quantity"] != a["quantity"]:
        block(RULE, "标准描述与动作次数不一致")
    if verify["issue"]:
        block(RULE, verify["issue"])
    if f == "K" and (m := re.search(r"行走(\d+(?:\.\d+)?)米", desc)) and number(m[1]) != a["quantity"]:
        block(RULE, "标准描述的行走米数与数量不一致")


def after(a, desc, d, rules, defaults):
    """Check the actual ZEN output via an independent inverse table lookup."""
    code = d["code"]
    f = a["actionFamily"]
    if f == "PROC" and not code:
        return []

    def error(msg):
        return [dict(stage="编码后", status=RULE, message=msg)]

    if not code:
        return error(d["reviewReason"] or "未唯一匹配允许的工序码")
    if code not in rules["编码"]["允许清单"] or a["evidence"] != "explicit" or state(desc) != "完成":
        return error("动作状态或代码不符合工序卡")
    matched = [r for r in rules["编码"]["条件表"] if r["基础码"] == code[:2]]
    if (
        len(matched) != 1
        or matched[0]["类别"] != f
        or (phrase_family(desc) and f not in phrase_family(desc))
    ):
        return error("代码与标准动作或工序类别不一致")
    row = matched[0]
    original = card_row(code[:2])
    if (
        not original
        or row["条件"] != original["条件"]
        or row["类别"] != original["类别"]
        or row["需距离后缀"] != original["需距离后缀"]
    ):
        return error("决策表与 P1 工序卡的定义不一致")
    params = d["parameters"]
    if row["需距离后缀"] and "距离档" not in params:
        return error("缺少实际距离档")
    for key, measure, ranges in (("重量档", "重量kg", "重量公斤"), ("距离档", "距离cm", "距离厘米")):
        if key not in params:
            continue
        level = a["parameters"].get(key, defaults[key])
        if measure in a["parameters"]:
            level = next(
                (grade for _, upper, grade in rules["参数"][ranges] if a["parameters"][measure] <= upper),
                None,
            )
        if key == "重量档" and a["parameters"].get("难搬"):
            level = {"轻": "中", "中": "重"}.get(level)
        if level != params[key]:
            return error(key + "与原始实测值或适用规则不一致")
    if any(params.get(k) != v for k, v in row["条件"].items()):
        return error("代码条件与实际参数不一致")
    if code[2:] != (str(params.get("距离档")) if row["需距离后缀"] else ""):
        return error("距离后缀与选用档位不一致")
    for k, label in (("quantity", "数量"), ("frequency", "频率")):
        if d[k] != (a[k] if a[k] is not None else defaults[label]) or d[k] <= 0:
            return error("编码后的数量或频率已改变")
    if f == "B" and d["quantity"] != 1 or (a["repeatRole"] == "following" and f != "Z"):
        return error("重复操作违反 B01")
    if (
        f == "Z"
        and a["repeatRole"] == "following"
        and code[:2] not in {r["基础码"] for r in policy(rules)["B01"]["后续"]}
    ):
        return error("后续动作类型与 B01 不符")
    for k, val in params.items():
        if k == "重量档" and params.get("难搬"):
            continue
        if k in ("距离档", "重量档") and ("距离cm" if k == "距离档" else "重量kg") in a["parameters"]:
            continue
        default_key = "B类型" if k == "类型" and f == "B" else k
        if val != a["parameters"].get(k, defaults.get(default_key)):
            return error(f"{k}未按原文或允许的默认值处理")
    return []
