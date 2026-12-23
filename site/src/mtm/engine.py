"""MTM-UAS decision table. All inputs are facts, never model-generated codes."""

from __future__ import annotations

import json
import math
from functools import lru_cache

from . import zen_table as _JDM

from .policy import policy, validate_policy
from .parameters import configured

# Independent P1 boundary. An imported whitelist may narrow the card, never extend it.
_DISTANCE_BASES = {
    "A": ("AA", "AB", "AC", "AD", "AE", "AF", "AG", "AH", "AJ", "AK", "AL", "AM", "AN"),
    "P": ("PA", "PB", "PC"),
    "H": ("HA", "HB", "HC"),
    "B": ("BA", "BB"),
    "Z": ("ZA", "ZB", "ZC"),
}
_FIXED_BASES = {"Z": ("ZD",), "K": ("KA", "KB", "KC"), "VA": ("VA",)}
_PPT_CODES = {base + str(i) for col in _DISTANCE_BASES.values() for base in col for i in (1, 2, 3)}
_PPT_CODES.update(base for col in _FIXED_BASES.values() for base in col)
_TYPES = {
    "B": ("单一", "组合"),
    "Z": ("一个动作", "动作次序", "移回和一个动作", "固定或松开"),
    "K": ("行走或符合条件的转身及台阶", "弯腰、蹲下或跪下含直起", "坐下和站起"),
    "VA": ("独立视力控制",),
}
_OPTIONS = {
    "重量档": ("轻", "中", "重"),
    "抓取": ("容易", "困难", "满手"),
    "放置": ("大约", "松弛", "紧密"),
    "B类型": _TYPES["B"],
    "距离档": (1, 2, 3),
}
_COLUMNS = {"类别": "family", "重量档": "weight", "抓取": "grip", "放置": "precision", "类型": "kind"}


def _number(x):
    return type(x) is int or (type(x) is float and math.isfinite(x))


def _option(key, value):
    return value in _OPTIONS[key] and (key != "距离档" or type(value) is int)


def validate_defaults(defaults: dict) -> None:
    if not isinstance(defaults, dict):
        raise ValueError("默认参数应为对象")
    for key in _OPTIONS:
        if not _option(key, defaults.get(key)):
            raise ValueError(f"默认参数 {key} 缺失或超出范围")
    for key in ("数量", "频率"):
        if not _number(defaults.get(key)) or defaults[key] <= 0:
            raise ValueError(f"默认{key}必须是正数")


def _validate_row(row, index):
    family, base = row["类别"], row["基础码"]
    if type(row["需距离后缀"]) is not bool:
        raise ValueError(f"编码条件第 {index} 行的距离后缀标记无效")
    bases = _DISTANCE_BASES if row["需距离后缀"] else _FIXED_BASES
    if base not in bases.get(family, ()):
        raise ValueError(f"编码条件第 {index} 行的类别、基础码或距离后缀与工序卡不符")
    cond = row["条件"]
    if family == "A":
        keys = {"重量档", "放置"}
        if cond.get("重量档") == "轻":
            keys.add("抓取")
    elif family in ("H", "P"):
        keys = {"放置"}
    else:
        keys = {"类型"}
    if set(cond) != keys:
        raise ValueError(f"编码条件第 {index} 行的条件字段与类别不符")
    for key, value in cond.items():
        choices = _TYPES[family] if key == "类型" else _OPTIONS[key]
        if value not in choices:
            raise ValueError(f"编码条件第 {index} 行的{key}值无效")
    if family == "Z" and (base == "ZD") != (cond["类型"] == _TYPES["Z"][3]):
        raise ValueError("ZD 仅适用于固定或松开")


def _string_list(value):
    return isinstance(value, list) and all(isinstance(x, str) and x.strip() for x in value)


def validate_rules(rules: dict) -> None:
    """Check an imported rule library before activation, never load a supplied JDM."""
    try:
        _validate_library(rules)
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
        raise ValueError("规则库缺少必要字段，或字段类型与 v1.0 格式不符") from exc


def _validate_library(rules):
    if not isinstance(rules["版本"], str) or not rules["版本"].strip():
        raise ValueError("请填写规则库版本")
    if not rules["来源"] or not isinstance(rules["来源"], dict):
        raise ValueError("请提供规则库来源")
    for family in ("A", "P", "H", "B", "Z", "K", "VA", "PROC"):
        template = rules["句型"][family]
        if not _string_list([template[k] for k in ("名称", "句型", "进入条件", "距离依据")]):
            raise ValueError(f"句型 {family} 不完整")
    vocabulary = rules["词汇"]
    if not isinstance(vocabulary["补充词"], dict) or not all(
        _string_list(words) for words in vocabulary["补充词"].values()
    ):
        raise ValueError("补充词应按类别列出文本数组")
    for name, records in (("词条", vocabulary["词条"]), ("拆分与例外", rules["拆分与例外"])):
        ids = [record["id"] for record in records]
        if not ids or not _string_list(ids) or len(ids) != len(set(ids)):
            raise ValueError(f"{name}的编号缺失或重复")
    for entry in vocabulary["词条"]:
        if not entry["词"] or not all(
            _string_list(entry.get(k, [])) for k in ("词", "同义候选", "角色提示")
        ):
            raise ValueError(f"词条 {entry['id']} 的词或同义候选无效")
    for rule in rules["拆分与例外"]:
        if not _string_list([rule[k] for k in ("依据", "当", "处理")]):
            raise ValueError(f"规则 {rule['id']} 缺少条件、处理或依据")

    params = rules["参数"]
    validate_defaults(params["默认值"])
    for field, key, ceiling in (("距离厘米", "距离档", 80), ("重量公斤", "重量档", 22)):
        rows = params[field]
        prev = 0
        if len(rows) != 3:
            raise ValueError(f"{field}需包含三档")
        for (low, high, output), expected in zip(rows, _OPTIONS[key]):
            if not (
                _number(low)
                and _number(high)
                and low == prev < high <= ceiling
                and _option(key, output)
                and output == expected
            ):
                raise ValueError(f"{field}分档需从零开始，连续且不超出工序卡范围")
            prev = high
    allowed = rules["编码"]["允许清单"]
    if not allowed or not _string_list(allowed) or not set(allowed) <= _PPT_CODES:
        raise ValueError("允许清单为空或存在工序卡以外的代码")
    if len(allowed) != len(set(allowed)):
        raise ValueError("允许清单存在重复代码")
    rows = rules["编码"]["条件表"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("编码条件表为空")
    seen = set()
    for index, row in enumerate(rows, 1):
        _validate_row(row, index)
        signature = (row["类别"], tuple(sorted(row["条件"].items())))
        if signature in seen:
            raise ValueError(f"编码条件第 {index} 行与其他行冲突，请检查重复条件")
        seen.add(signature)
    validate_policy(rules)
    _decision(_table_key(rows))


def _table_key(rows):
    # Cache the compact table only. Station examples and production data never enter ZEN.
    return json.dumps(rows, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


@lru_cache(maxsize=16)
def _decision(table_key):
    rows = json.loads(table_key)
    jdm_rows = []
    for index, row in enumerate(rows):
        _validate_row(row, index + 1)
        facts = {"类别": row["类别"], **row["条件"]}
        # Only closed-enum strings, engine-owned column names and row indices become expressions.
        cells = {_COLUMNS[k]: json.dumps(v, ensure_ascii=False) for k, v in facts.items()}
        jdm_rows.append({"_id": f"row{index}", **cells, "rowIndex": str(index)})
    table = {
        "hitPolicy": "collect",
        "inputs": [{"id": col, "field": col, "name": name} for name, col in _COLUMNS.items()],
        "outputs": [{"id": "rowIndex", "field": "rowIndex", "name": "rowIndex"}],
        "rules": jdm_rows,
    }
    graph = {
        "nodes": [
            {"type": "inputNode", "id": "input", "name": "工序事实"},
            {"type": "decisionTableNode", "id": "codes", "name": "工序卡", "content": table},
            {"type": "outputNode", "id": "output", "name": "匹配条件"},
        ],
        "edges": [
            {"id": "in", "type": "edge", "sourceId": "input", "targetId": "codes"},
            {"id": "out", "type": "edge", "sourceId": "codes", "targetId": "output"},
        ],
    }
    return _JDM.create_decision(json.dumps(graph, ensure_ascii=False))


def _bucket(value, rows):
    if _number(value) and value >= 0:
        for _, high, level in rows:
            if value <= high:
                return level
    return None


def _parameters(family, given, config, defaults, assumptions, errors, rule_ids):
    """Resolve fields for this family only. A supplied invalid value never triggers a default."""
    resolved = {}

    def field(key, default_key=None):
        default_key = default_key or key
        value = given.get(key)
        if value is None:
            value = defaults[default_key]
            assumptions.append(f"{key}={value}（默认）")
        if not _option(default_key, value):
            errors.append(f"{key}取值无效")
        else:
            resolved[key] = value

    def level(key, measure, ranges):
        value = given.get(measure)
        if value is None:
            field(key)
            return
        resolved[measure] = value
        calculated = _bucket(value, config[ranges])
        if calculated is None:
            errors.append(f"{measure}超出分档范围或单位有误")
        elif given.get(key) is not None and (not _option(key, given[key]) or given[key] != calculated):
            errors.append(f"{measure}与{key}冲突")
        else:
            resolved[key] = calculated

    if family == "A":
        level("重量档", "重量kg", "重量公斤")
        if given.get("难搬") is not None:
            if type(given["难搬"]) is not bool:
                errors.append("难搬标记无效")
            elif given["难搬"] and "重量档" in resolved:
                rule_ids.append("A02")
                resolved["难搬"] = True
                weight = resolved["重量档"]
                if weight == "重":
                    errors.append("难搬上调后超出重量档范围")
                else:
                    resolved["重量档"] = "中" if weight == "轻" else "重"
        if resolved.get("重量档") == "轻":
            field("抓取")
    if family in ("A", "P", "H"):
        field("放置")
    elif family == "B":
        field("类型", "B类型")
    elif family in ("Z", "K", "VA"):
        kind = given.get("类型")
        if kind not in _TYPES[family]:
            errors.append(f"请核实 {family} 的动作类型")
        else:
            resolved["类型"] = kind
    if family in ("A", "P", "H", "B") or (family == "Z" and resolved.get("类型") in _TYPES["Z"][:3]):
        level("距离档", "距离cm", "距离厘米")
    return resolved


def encode(action: dict, defaults: dict, rules: dict) -> dict:
    """Encode facts only. A model-supplied code, status or candidate list is never used."""
    family = action.get("actionFamily", "")
    evidence = action.get("evidence", "explicit")
    issue = (action.get("issue") or "").strip()
    hints = list(action.get("ruleHints") or [])
    assumptions, errors = [], []
    output = dict(
        code="",
        quantity=action.get("quantity"),
        frequency=action.get("frequency"),
        parameters={},
        status="需核实",
        assumptions=assumptions,
        ruleIds=hints,
        reviewReason="",
        candidates=[],
    )

    if evidence == "negated":
        hints.append("N01")
        output["reviewReason"] = issue or "原文否定了该动作"
    elif evidence not in ("explicit", "inferred") or (issue and evidence != "inferred"):
        output["reviewReason"] = issue or "动作发生情况或类别待核实"
    elif family == "PROC":
        hints.append("L05")
        output.update(
            status="确认" if evidence == "explicit" else "待确认-补全",
            reviewReason=issue or "过程活动单列，交由下游处理",
        )
    elif family not in _DISTANCE_BASES and family not in _FIXED_BASES:
        output["reviewReason"] = issue or "请确认动作类别和实际发生情况"
    if output["reviewReason"]:
        output["ruleIds"] = list(dict.fromkeys(hints))
        return output

    config = rules["参数"]
    settings = configured(rules, defaults)
    validate_defaults(settings)
    params = _parameters(
        family, action.get("parameters") or {}, config, settings, assumptions, errors, hints
    )
    output["parameters"] = params
    for attr, key in (("quantity", "数量"), ("frequency", "频率")):
        value = output[attr]
        if value is None:
            if key == "数量" and family == "K" and params.get("类型") == _TYPES["K"][0]:
                errors.append("请确认行走米数、独立转身次数或台阶数")
                continue
            if key == "数量" and family == "B":
                value = policy(rules)["B01"]["首次数量"]
            else:
                value = settings[key]
                assumptions.append(f"{key}={value}（默认）")
            output[attr] = value
        if not _number(value) or value <= 0:
            errors.append(f"{key}必须是正数")

    if family == "B" and output["quantity"] != 1:
        errors.append("B01 首次启动只计一次，后续动作须单独判定")
    if not errors:
        codes = match_card(family, params, rules, hints, errors)
        if evidence == "inferred" or errors:
            output["candidates"] = sorted(set(codes))
        else:
            output["code"] = codes[0]
    if not errors:
        if evidence == "inferred":
            output["status"] = "待确认-补全"
            if not issue:
                errors.append("该动作由上下文推断，请核实是否发生")
        else:
            output["status"] = "待确认-假设" if assumptions else "确认"
            if assumptions:
                errors.append("请核对默认参数")
    if issue:
        errors.insert(0, issue)
    output["ruleIds"] = list(dict.fromkeys(hints))
    output["reviewReason"] = "；".join(dict.fromkeys(errors))
    return output


@lru_cache(maxsize=512)
def _matched_rows(table_key, facts):
    # Only closed card inputs. A changed table or normalized parameter value
    # has a different identity. Allowlist, suffix and audit are still checked.
    values = _decision(table_key).evaluate(dict(facts))["result"]
    return tuple(m["rowIndex"] for m in values)


def match_card(family, params, rules, hints, errors):
    """Run only the card. This can identify a conditional base without inventing a count."""
    rows = rules["编码"]["条件表"]
    allowed = _PPT_CODES.intersection(rules["编码"]["允许清单"])
    facts = {col: params.get(name) for name, col in _COLUMNS.items()}
    facts["family"] = family
    matches = _matched_rows(_table_key(rows), tuple(facts.items()))
    codes = []
    for match in matches:
        row = rows[match]
        base = row["基础码"]
        code = base + (str(params["距离档"]) if row["需距离后缀"] else "")
        hints.append(f"P1:{base}")
        if code in allowed:
            codes.append(code)
        else:
            errors.append("编码结果超出允许清单")
    if not matches:
        errors.append("现有条件表无匹配，请核实动作参数")
    elif len(matches) > 1:
        errors.append("同时命中多条编码条件，请检查冲突")
    return codes
