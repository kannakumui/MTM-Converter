"""Versioned declarations. An older v1 dictionary inherits the bundled safety gates."""

import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def _card():
    lib = json.loads((Path(__file__).resolve().parents[1] / "rules/mtm-uas.json").read_text("utf-8"))
    return lib["执行策略"], {r["基础码"]: r for r in lib["编码"]["条件表"]}


def bundled():
    return _card()[0]


def card_row(base):
    return _card()[1].get(base)


def policy(rules):
    return rules.get("执行策略", bundled())


def contains(text, words):
    return any(w in text for w in words)


def validate_policy(rules):
    table = policy(rules)
    original = bundled()
    for row in rules["编码"]["条件表"]:
        reference = card_row(row["基础码"])
        if not reference or any(reference[k] != row[k] for k in ("类别", "条件", "需距离后缀")):
            raise ValueError("基础码与 P1 原始工序卡冲突")
    for rule in rules["拆分与例外"]:
        if "优先级" in rule and (type(rule["优先级"]) is not int or rule["优先级"] not in (1, 2, 3, 4)):
            raise ValueError("例外规则优先级无效")
        if "关联基础码" in rule and any(not card_row(c) for c in rule["关联基础码"]):
            raise ValueError("例外规则关联的基础码无效")
    if table["参数字段"] != original["参数字段"] or table["B01"]["首次数量"] != 1:
        raise ValueError("参数适用范围或首次操作数量违反工序卡")
    # No expressions from an imported dictionary are executed.
    options = table["B01"]["后续"]
    if [(r["类型"], r["基础码"]) for r in options] != [
        (r["类型"], r["基础码"]) for r in original["B01"]["后续"]
    ]:
        raise ValueError("B01 后续执行类型与工序卡不一致")
    if set(table["Z01"]) != set(original["Z01"]):
        raise ValueError("Z01 动作类型不完整")
    if not isinstance(table["B01"]["未明"], str) or not table["B01"]["未明"]:
        raise ValueError("B01 缺少审核提示")
    for words in [
        table["B01"]["组合信号"],
        table["B01"]["直接信号"],
        *[r["触发"] for r in options],
        *table["Z01"].values(),
        *table["检索"].values(),
    ]:
        if (
            not isinstance(words, list)
            or not words
            or not all(isinstance(x, str) and x.strip() for x in words)
        ):
            raise ValueError("执行策略只接受非空文本词组")
    ids = {r["id"] for r in rules["拆分与例外"]}
    if not (set(table["检索"]) | {"B01", "Z01", "N01", "N02"}) <= ids:
        raise ValueError("执行策略引用了缺失的规则")
