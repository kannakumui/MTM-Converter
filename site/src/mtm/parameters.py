"""Parameter precedence. Never persist resolved context or defaults as manual worksheet input."""

from collections import defaultdict

from .policy import policy

COUNTS = {"quantity": "数量", "frequency": "频率"}
BANDS = {"重量kg": "重量档", "距离cm": "距离档"}
PAIRS = {**BANDS, **{v: k for k, v in BANDS.items()}}
FIELDS = {
    "重量档",
    "重量kg",
    "距离档",
    "距离cm",
    "抓取",
    "放置",
    "B类型",
    "数量",
    "频率",
}
SOURCES = {"工站", "物料", "设备"}


def configured(rules, overrides=None):
    """Single entry point to application defaults, including older v1 libraries."""
    return {**rules["参数"]["默认值"], **(overrides or {})}


def validate_profiles(profiles, rules):
    from .engine import validate_defaults

    if not isinstance(profiles, list) or len(profiles) > 2000:
        raise ValueError("已确认参数应为列表，最多 2000 项")
    seen = set()
    clean = []
    for item in profiles:
        if not isinstance(item, dict) or set(item) != {
            "scope",
            "name",
            "field",
            "value",
        }:
            raise ValueError("请完整填写已确认参数")
        scope, name, key, val = (item[k] for k in ("scope", "name", "field", "value"))
        if (
            scope not in SOURCES
            or not isinstance(name, str)
            or not name.strip()
            or len(name) > 200
            or key not in FIELDS
        ):
            raise ValueError("请核对已确认参数的作用范围、名称和字段")
        name = name.strip()
        identity = (scope, name, BANDS.get(key, key))
        if identity in seen:
            raise ValueError(f"{scope}「{name}」的{identity[-1]}已设置，请合并重复条件")
        seen.add(identity)
        if key in BANDS:
            ranges = "重量公斤" if key == "重量kg" else "距离厘米"
            if (
                type(val) not in (int, float)
                or not 0 <= val <= rules["参数"][ranges][-1][1]
            ):
                raise ValueError(f"{name} 的{key}不在工序卡范围内")
        else:
            validate_defaults(configured(rules, {key: val}))
        clean.append(dict(scope=scope, name=name, field=key, value=val))
    return clean


def _matches(a, segments, profiles, rules, aliases=()):
    keys = {
        "工站": {a["station"]},
        "物料": {a["object"], *aliases},
        "设备": {a["tool"], a["origin"], a["target"]},
    }
    family = a["actionFamily"]
    if family in ("B", "Z", "H"):
        keys["设备"].add(a["object"])
    for sid in a["segmentIds"]:
        keys["物料"].add(segments[sid].get("material", ""))
        keys["设备"].add(segments[sid].get("equipment", ""))
    applicable = set(policy(rules)["参数字段"].get(family, []))
    if not family or family == "PROC":
        return
    applicable.add("frequency")
    if (
        not (
            family == "K"
            and a["parameters"].get("类型") == "行走或符合条件的转身及台阶"
        )
        and family != "B"
        and not a["repeatRole"]
    ):
        applicable.add("quantity")
    if a["parameters"].get("类型") == "固定或松开":
        applicable -= {"距离cm", "距离档"}
    for item in profiles:
        scope, name, key = item["scope"], item["name"], item["field"]
        if name not in keys[scope]:
            continue
        if key == "B类型" and family != "B":
            continue
        field = {"数量": "quantity", "频率": "frequency", "B类型": "类型"}.get(key, key)
        if field in applicable:
            yield field, item["value"], f"已确认{scope} · {name}"


def flat(a):
    if not a:
        return {}
    return {**a["parameters"], **{k: a[k] for k in COUNTS if a[k] is not None}}


def shared_weights(actions, index, traces):
    """A physical object attribute, never a movement path or a value copied from defaults."""
    records = defaultdict(lambda: defaultdict(set))
    for a, trace in zip(actions, traces):
        oid = a["objectId"]
        if not oid or a["actionFamily"] != "A" or a["boundary"]:
            continue
        ref, dup, forbidden = index.lookup(a, trace)
        if (
            not ref
            or dup
            or forbidden
            or ref["evidence"] != "explicit"
            or ref["issue"]
            or ref["actionFamily"] != "A"
        ):
            continue
        if "重量kg" in a["manualFields"] and "重量kg" in a["parameters"]:
            records[oid]["人工"].add(a["parameters"]["重量kg"])
        elif "重量kg" in ref["parameters"]:
            records[oid]["原文"].add(ref["parameters"]["重量kg"])
    return records


def resolve(a, ref, segments, profiles, rules, shared=None, aliases=()):
    """Return an ephemeral action, provenance and unresolved same-rank conflicts."""
    raw = flat(a)
    original = flat(ref) if ref and ref["actionFamily"] == a["actionFamily"] else {}
    manual = set(a.get("manualFields", [])) & raw.keys()
    values = {}
    sources = {}
    problems = []
    for key in dict.fromkeys([*original, *raw]):
        # A corrected measure replaces a lower-priority grade for the same property and vice versa.
        paired = PAIRS.get(key)
        if (
            paired in manual
            and key not in manual
            and key in original
            and raw.get(key, original[key]) == original[key]
        ):
            continue
        if key in manual:
            values[key], sources[key] = raw[key], "人工"
        elif key in original:
            if key in raw and original[key] != raw[key]:
                problems.append(f"{COUNTS.get(key, key)}与原文不一致，请明确手动修正")
            values[key], sources[key] = original[key], "原文"
            if key == "quantity" and any(
                (
                    x.startswith(("按紧固点逐个", "按每"))
                    or "暂按逐件连续取放" in x
                    or "整批拿取与逐件放置" in x
                )
                for x in ref.get("assumptions", ())
            ):
                sources[key] = "语义假设"
        elif key in raw:
            values[key], sources[key] = raw[key], "人工"
    grouped = defaultdict(list)
    if (
        shared
        and a["actionFamily"] == "A"
        and a.get("objectId")
        and not a.get("boundary")
    ):
        oid = a["objectId"]
        data = shared.get(oid, {})
        masses = data.get("人工") or data.get("原文") or set()
        if len(masses) > 1:
            problems.append("同一物料的实测重量相互矛盾，请核对对象或统一重量")
        elif masses and not ({"重量档", "重量kg"} & values.keys()):
            mass = next(iter(masses))
            if 0 <= mass <= rules["参数"]["重量公斤"][-1][1]:
                values["重量kg"] = mass
                sources["重量kg"] = (
                    ("人工共享" if data.get("人工") else "原文共享") + " · " + oid
                )
        elif (
            masses
            and data.get("人工")
            and "重量kg" in values
            and values["重量kg"] not in masses
        ):
            problems.append("该对象的人工重量与本行明确重量不一致，请核对")
    for k, v, label in _matches(a, segments, profiles, rules, aliases):
        if k not in values and PAIRS.get(k) not in values:
            grouped[BANDS.get(k, k)].append((k, v, label))
    for group, items in grouped.items():
        if group in BANDS.values() and any(k in BANDS for k, _, _ in items):
            measured = [i for i in items if i[0] in BANDS]
            ranges = "重量公斤" if group == "重量档" else "距离厘米"
            grade = next(
                g for _, hi, g in rules["参数"][ranges] if measured[0][1] <= hi
            )
            if all(k in BANDS or v == grade for k, v, _ in items):
                items = measured
        if len({(k, v) for k, v, _ in items}) > 1:
            problems.append(
                f"{COUNTS.get(group, group)}的已确认条件存在冲突，请手动指定或核对设置"
            )
            continue
        key, value, _ = items[0]
        values[key] = value
        sources[key] = "、".join(item[2] for item in items)
    # An inferred hand path cannot supersede a measured/profiled path.
    if (
        ref and ref["actionFamily"] == a["actionFamily"] and "D01" in ref["ruleHints"]
        and not problems and not {"距离档", "距离cm"}.intersection(values)
        and values.get("类型") != "固定或松开"
        and any(r["id"] == "D01" for r in rules["拆分与例外"])
    ):
        values["距离档"] = 1
        sources["距离档"] = "D01 · 身体动作后仅动手指或手腕"
    effective = {
        **a,
        "parameters": {k: v for k, v in values.items() if k not in COUNTS},
    }
    for k in COUNTS:
        effective[k] = values.get(k)
    return effective, sources, problems


def provenance(a, d, sources):
    labels = {}
    for key in flat(d):
        label = sources.get(key)
        if key in BANDS.values() and PAIRS[key] in sources:
            label = label or (sources[PAIRS[key]] + "分档")
        if (
            (key == "类型" and a["actionFamily"] == "VA")
            or (key == "quantity" and a["actionFamily"] == "B")
        ) and not label:
            label = "工序卡"
        if key == "重量档" and d["parameters"].get("难搬"):
            label = (label or "默认") + " · 难搬上调"
        labels[COUNTS.get(key, key)] = label or "默认"
    return labels


def adopt(row, defaults):
    """Only called after a fresh, fingerprint-checked approval. Pin the actual inputs,
    never the derived grades or the post-A02 adjusted weight."""
    item = row["input"]
    manual = set(item["manualFields"])
    for key, value in flat(row).items():
        source = row["parameterSources"][COUNTS.get(key, key)]
        if source.endswith("分档") or (
            key in BANDS.values() and PAIRS[key] in row["parameters"]
        ):
            continue
        if not source.startswith(("默认", "已确认")):
            continue
        if source.startswith("默认"):
            default_key = "B类型" if key == "类型" else COUNTS.get(key, key)
            value = defaults[default_key]
        elif key == "重量档" and row["parameters"].get("难搬"):
            value = {"中": "轻", "重": "中"}[value]
        if key in COUNTS:
            item[key] = value
        else:
            item["parameters"][key] = value
        manual.add(key)
    item["manualFields"] = sorted(manual)
    item["confirmation"] = ""
