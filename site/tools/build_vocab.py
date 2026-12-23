"""Compile data for the local language layer. The commercial code table is not imported."""

import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "src" / "industrial"
TOOL_SLOTS = {
    "工装夹具": "DST",
    "物流容器": "SRC",
    "设备": "EQP",
    "手工具": "TOOL",
    "防护耗材": "OBJ",
    "量具检具": "TOOL",
}
POS = {
    "VERB": "动词",
    "OBJ": "名词",
    "SRC": "名词",
    "TOOL": "名词",
    "EQP": "名词",
    "DST": "名词",
    "REL": "关系词",
    "DIR": "方位词",
    "QTY": "量词",
    "ATTR": "属性词",
}


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def norm(term):
    return " ".join(unicodedata.normalize("NFKC", term).casefold().split())


def freq_rows(path):
    """Read only the three totals; department tabs and their totals are not additive."""
    import openpyxl

    book = openpyxl.load_workbook(path, read_only=True, data_only=False, keep_links=False)
    try:
        tab = book["4_动词_按部门"]
        labels = {
            r[1]: [v for v in r[2:5] if isinstance(v,str) and v.strip() and not v.lstrip().startswith("=")]
            for r in tab.iter_rows(min_row=2, values_only=True)
        }
        for sheet, role, column in (
            ("5_名词总表", "OBJ", 2),
            ("6_动词总表", "VERB", 2),
            ("7_工具总表", "TOOL", 3),
        ):
            for i, row in enumerate(
                book[sheet].iter_rows(min_row=2, values_only=True), 2
            ):
                if not isinstance(row[1],str) or not row[1].strip() or row[1].lstrip().startswith("=") or type(row[column]) not in (float,int):
                    continue
                category = row[2] if role == "TOOL" and isinstance(row[2],str) and not row[2].lstrip().startswith("=") else POS.get(role,"工具")
                yield {
                    "name": row[1],
                    "slot": TOOL_SLOTS.get(category, role),
                    "type": category,
                    "frequency": int(row[column]),
                    "source": f"BPS6/{sheet}#{i}",
                    "tags": labels.get(row[1], []),
                }
    finally:
        book.close()


def compile_data(bosch_path, workbook):
    supplied = load(bosch_path)
    relations = load(DATA / "relations.json")
    ontology = load(DATA / "ontology.json")
    senses = {}
    for ids, words in relations["forms"].items():
        for form in words.split():
            assert norm(form) not in senses, form
            senses[norm(form)] = ids.split()
    terms, conflicts, gaps = {}, [], []
    index, original = defaultdict(list), set()

    def record(kind, form, ids, reason):
        conflicts.append(
            {"kind": kind, "form": form, "ids": list(ids), "reason": reason}
        )

    def add(
        uid,
        name,
        aliases,
        slot,
        typ,
        concepts,
        status,
        source,
        version,
        context,
        exclude,
        priority,
        also=None,
        **extra,
    ):
        if uid in terms:
            raise ValueError(f"重复词条标识 {uid}")
        forms = [name, *aliases]
        unique = {}
        for form in forms:
            key = norm(form)
            if not key or key in unique:
                continue
            unique[key] = form
            index[key].append(uid)
        terms[uid] = dict(
            id=uid,
            name=name,
            aliases=list(unique.values())[1:],
            slot=slot,
            also=also or [],
            type=typ,
            pos=POS[slot],
            concepts=concepts,
            status=status,
            frequency=0,
            source=source,
            version=version,
            context=context,
            exclude=exclude,
            priority=priority,
            enabled=True,
            **extra,
        )
        if slot == "VERB":
            terms[uid]["senses"] = {
                k: senses[k] for k in unique if k in senses and senses[k] != concepts
            }
        return terms[uid]

    source = supplied["entries"]
    assert len({x["id"] for x in source}) == len(source)
    orig_verbs = {}
    overlap = 0
    for item in source:
        uid = item["id"]
        slot, typ, name = item["slot"], item["semantic_type"], item["standard"]
        if slot == "VERB":
            concepts = relations["verbs"][uid]
            orig_verbs[uid] = item["uas_family"]
        else:
            concepts = relations["entities"][typ]
        scope = (item.get("scope") or {}).get("region") or supplied["slots"][slot]
        entry = add(
            uid,
            name,
            item["aliases"],
            slot,
            typ,
            concepts.split(),
            item["status"],
            f"Bosch/{item['source']}",
            supplied["meta"]["version"],
            scope,
            "仅按原句角色使用，不继承编码、参数或频次",
            80 if item["status"] == "已锁定" else 60,
            item["slot_also"],
            v5Frequency=item.get("freq"),
            bps6=[],
        )
        if item.get("template"):
            entry["collocation"] = re.sub(
                r"（[^）]*[0-9][^）]*）", "", item["template"]
            )
        forms = [name, *item["aliases"]]
        original.update(forms)
        overlap += len(forms) - len(set(map(norm, forms)))
        # A/P only. H's second character is not a universal fit test.
        declared = item.get("v5_declared", {}).get("uas_code", "") or ""
        fit = item.get("default_props", {}).get("fit", "")
        if (
            len(declared) >= 2
            and declared[0] in "AP"
            and declared[1] in "ABC"
            and fit in ("大约", "松弛", "紧密")
        ) and {"A": "大约", "B": "松弛", "C": "紧密"}[declared[1]] != fit:
            record(
                "精度",
                name,
                [uid],
                f"来源的声明码 {declared} 与同条精度“{fit}”不符，二者均不用于计码",
            )
    raw_index = supplied["alias_index"]
    if set(raw_index) != original or any(
        uid not in index[norm(s)] for s, uid in raw_index.items()
    ):
        raise ValueError("来源索引与词形不一致，请复核输入版本")
    bosch = {k: list(v) for k, v in index.items()}
    for form, ids in bosch.items():
        if len(ids) > 1:
            record("同形", form, ids, "原始条目存在多个解释，保留各自证据")
    counts = {
        "boschEntries": len(source),
        "boschVerbs": len(orig_verbs),
        "boschNouns": len(source) - len(orig_verbs),
        "boschPending": sum(t["status"] == "待确认" for t in source),
        "rawForms": len(original),
        "normalizedForms": len(bosch),
        "boschDuplicateIds": len(source) - len(terms),
        "normalizedDuplicates": overlap,
        "reportedIssues": len(supplied.get("issues", [])),
        "ignoredTimeEntries": len(supplied["code_tmu"]),
    }
    grammar = {}
    for slot, typ, words, concepts, context in relations["grammar"]:
        for word in words.split():
            grammar[norm(word)] = (slot, typ, concepts.split(), context)
    seen = set()
    coverage = defaultdict(Counter)
    for row in freq_rows(workbook):
        key = norm(row["name"])
        if key in seen:
            raise ValueError(f"词频总表重复 {key}，须先检查统计范围")
        seen.add(key)
        summary = coverage[row["source"].split("/")[1].split("#")[0]]
        summary.update(total=1, frequency=row["frequency"])
        if key in bosch:
            summary.update(covered=1, coveredFrequency=row["frequency"])
            for uid in bosch[key]:
                t = terms[uid]
                t["bps6"].append({k: row[k] for k in ("name", "source", "frequency")})
                t["frequency"] += row["frequency"]
                if (t["slot"] == "VERB") != (row["slot"] == "VERB"):
                    record(
                        "词性",
                        row["name"],
                        [uid],
                        f"{row['source']} 标作{row['type']}，与词库{t['pos']}不同",
                    )
                elif (
                    uid in orig_verbs
                    and row["tags"]
                    and orig_verbs[uid] not in row["tags"]
                ):
                    record(
                        "类别",
                        row["name"],
                        [uid],
                        f"{row['source']} 标作{'/'.join(row['tags'])}，与词库 {orig_verbs[uid]} 不一致，只作参考",
                    )
        else:
            gaps.append({k: row[k] for k in ("name", "frequency", "slot", "source")})
            if key in grammar:
                continue
            slot = row["slot"]
            concepts = (
                senses.get(key, [])
                if slot == "VERB"
                else {"TOOL": ["tool"], "DST": ["place"], "SRC": ["acquire"]}.get(
                    slot, []
                )
            )
            uid = "BPS-" + hashlib.sha256(key.encode()).hexdigest()[:12]
            t = add(
                uid,
                row["name"],
                [],
                slot,
                row["type"],
                concepts,
                "待确认",
                row["source"],
                "BPS6",
                "统计词形，尚未归入标准词",
                "不可仅凭出现频率认定为动作",
                30,
            )
            t["frequency"] = row["frequency"]
    for key, (slot, typ, concepts, context) in grammar.items():
        if key in bosch:
            continue
        uid = "GRAM-" + hashlib.sha256(key.encode()).hexdigest()[:12]
        t = add(
            uid,
            key,
            [],
            slot,
            typ,
            concepts,
            "已锁定",
            "语义角色语法",
            "1.4",
            context,
            "不作为独立工序",
            50,
        )
        corresponding = next((g for g in gaps if norm(g["name"]) == key), None)
        if corresponding:
            t["status"] = "待确认"
            t["bps6"] = [corresponding]
            t["frequency"] = corresponding["frequency"]
            record(
                "语法", key, [uid], f"{corresponding['source']} 收录，需按{typ}语境区分"
            )
    for issue in conflicts:
        for uid in issue["ids"]:
            terms[uid].setdefault("attention", []).append(
                issue["kind"] + "：" + issue["form"]
            )
    for t in terms.values():
        refs = t["concepts"] + [c for v in t.get("senses", {}).values() for c in v]
        if not set(refs) <= set(ontology):
            raise ValueError(f"{t['id']} 引用了未知概念")
    counts.update(
        bps6Words=len(seen),
        bps6Covered=len(seen & bosch.keys()),
        bps6Gaps=len(gaps),
        grammar=sum(uid.startswith("GRAM-") for uid in terms),
        terms=len(terms),
        forms=len(index),
        concepts=len(ontology),
        conflicts=len(conflicts),
        byKind=dict(Counter(c["kind"] for c in conflicts)),
    )
    stats = {
        "counts": counts,
        "coverage": dict(coverage),
        "conflicts": conflicts,
        "sourceIssues": supplied.get("issues", []),
        "gaps": sorted(gaps, key=lambda g: -g["frequency"]),
        "inputs": {
            "Bosch": hashlib.sha256(bosch_path.read_bytes()).hexdigest(),
            "BPS6": hashlib.sha256(workbook.read_bytes()).hexdigest(),
        },
    }
    return {
        "schema": 1,
        "version": "1.4",
        "entries": list(terms.values()),
        "stats": stats,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("bosch", type=Path)
    cli.add_argument("bps6", type=Path)
    cli.add_argument("--out", type=Path, default=DATA / "vocabulary.json")
    args = cli.parse_args()
    payload = compile_data(args.bosch, args.bps6)
    print(json.dumps(payload["stats"]["counts"], ensure_ascii=False))
    print(payload["stats"]["coverage"])
    args.out.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf8",
    )
