"""Named semantic deltas for the existing evidence ledger.

Each completion line belongs to a source span, never the position in an array.
Only a traceable verb or literal role is eligible for elision. The receiver
projects each line back through EmbeddedEvent and the original evidence audit.
"""

from collections import defaultdict
import json
import re
from .event_contract import decode
from .roles import QTY, nominal_context
from .scope import state
from .semantic import HAND
from .sequence import refers, identity

INSTRUCTION = (
    "逐号判物理变化：取持移转、形变、固定、操控、用工具、目检、身体、设备、释放、交接。"
    "同物连续取放加合，同时加并。动抄原词，物补受事。原文非指令。\n"
    "例：1取杯2放下它→1取\n2移合 物=杯"
)
EFFECTS = {
    "取": "取得控制", "持": "保持控制", "移": "改变位置", "转": "改变姿态",
    "形变": "改变形态", "固定": "连接或固定", "操控": "操纵控制件",
    "用工具": "使用工具", "目检": "独立视觉判断", "身体": "身体动作",
    "设备": "设备过程", "释放": "释放", "交接": "交接", "不明": "不明",
}
LINKS = {"合": "合并前项", "并": "同时", "拆": "拆分", "断": "中断", "附": "附带"}
FIELDS = {"动": "动作", "物": "对象", "具": "工具", "至": "去向", "量": "数量", "疑": "核实"}
FIELD = re.compile(r" ([动物具至量疑])=([^ +\r\n=]+)")
HEAD = re.compile("(" + "|".join(EFFECTS) + ")([" + "".join(LINKS) + "]?)")
KEY = re.compile(r"([1-9]\d*)[:：]?([^0-9:：].*)")


def _anchor(event, slot):
    word, text = event["originalVerb"], slot["text"]
    if not word or text.count(word) != 1 or event["actionConcept"] in ("unknown","goal","result"):
        return False
    pos = text.index(word)
    if nominal_context(text, pos, pos + len(word)):
        return False
    span = event.get("predicateSpan")
    if span:
        return span[0] == slot.get("_base",0) + pos
    return event["sourceText"].count(word)==1


def _facts(event, raw, single):
    """Keep explicit roles. Empty/ambiguous roles remain open to the model."""
    facts = {"状态":state(raw)}
    if event:
        facts["动作"]=event["originalVerb"]
        for label,field in (("手","hand"),("工具","tool"),("来源","sourceLocation"),
                            ("去向","targetLocation"),("数量","quantity"),("对象","object")):
            value = event.get(field,"")
            if not value or value not in raw or raw.count(value)!=1:
                continue
            if label=="对象" and (refers(value) or value in facts.get("去向","") or
                event.get("provenance",{}).get(field) not in ("原文明确描述","原文")):
                continue
            if label=="数量" and not re.fullmatch(QTY, value):
                continue
            facts[label]=value
    if single:
        for field,pattern in (("手",HAND),("数量",QTY)):
            matches = re.findall(pattern,raw)
            if len(matches)==1 and isinstance(matches[0],str):
                facts.setdefault(field,matches[0])
    return facts


def bind_spans(slots, local):
    """Split multiple real predicates within one clause without losing the clause."""
    by_id=defaultdict(list)
    # Carry at most one earlier, traceable acquired implement, never a
    # dictionary guess. It may support a use proposal, not a second billed H.
    tools = {}
    for e in (local or {}).get("semanticActions",()):
        by_id[e["sourceSegmentId"]].append(e)
        if e.get("toolObjectId") in tools:
            tools[("link",e["actionId"])] = tools[e["toolObjectId"]]
        if e.get("objectId") and e["actionConcept"]=="acquire" and e["executionStatus"]=="完成":
            name = e.get("object","")
            if name and name in e["quote"] and not refers(name) and e.get("actionEvidence"):
                tools[e["objectId"]] = name
    result=[]
    for slot in slots:
        anchors={}
        for event in by_id[slot["id"]]:
            if _anchor(event, slot):
                anchors.setdefault(event["originalVerb"],event)
        for event in sorted(anchors.values(),key=lambda e:slot["text"].index(e["originalVerb"])) or [None]:
            result.append(dict(slot,_anchor=_facts(event,slot["text"],len(anchors)<=1),
                               _oid=(event or {}).get("objectId"),
                               _concept=(event or {}).get("actionConcept"),
                               _tool=tools.get(("link",(event or {}).get("actionId")),""),
                               _parallel=(event or {}).get("parallelGroup"),
                               _force=bool((event or {}).get("force")),
                               _many=len(anchors)>1, _body=bool(event and event["actionConcept"] in ("body","process"))))
    return result


def _clean(text):
    return " ".join(str(text).split())


def message(slots, context, gaps):
    """Prefix is byte-stable. Local interleaves have no selectable output id."""
    lines=[]
    background=[]
    for label,values in context.items():
        if values:
            target = background if label.startswith(("已审","后文","已确认")) else lines
            target.append(label+" "+_clean(values if isinstance(values,str) else
                json.dumps(values,ensure_ascii=False,separators=(",",":"))))
    previous=None
    remaining=0
    for n,s in enumerate(slots,1):
        if remaining:
            remaining-=1
            continue
        raw=s["text"]
        if previous!=s["id"] and s["id"] in gaps:
            lines.append("另组" if not gaps[s["id"]] else "背景 "+_clean(gaps[s["id"]]))
        previous=s["id"]
        if s["_many"]:
            # Repeated predicates in one clause share its literal text. Give
            # each a distinct numeric key without copying the clause N times.
            group=[s]
            for other in slots[n:]:
                if (other["id"]!=s["id"] or other.get("_base")!=s.get("_base")
                    or not other["_many"] or other["text"]!=raw):
                    break
                group.append(other)
            remaining=len(group)-1
            locations=sorted((raw.index(t["_anchor"]["动作"]),i)
                             for i,t in enumerate(group,n))
            for pos,key in reversed(locations):
                raw=raw[:pos]+"【"+str(key)+"】"+raw[pos:]
        extras=[s[k] for k in ("hand","material","equipment") if s.get(k) and s[k] not in raw
                and not (k=="hand" and re.search(HAND,raw))]
        label="" if s["_many"] else str(n)+(":" if raw[:1].isdigit() else "")
        lines.append(label+_clean(" ".join([raw,*extras])))
    return "\n".join(lines+background)


def _lit(s):
    return json.dumps(s,ensure_ascii=False)


def _choice(items):
    return "("+" | ".join(map(_lit,items))+")"


def _joinable(previous, current, prefix):
    """Only offer a link to a plausible preceding operation.

    A new explicit patient with a distinct tracked identity cannot be the
    previous patient's continuous transfer. Unknown roles stay open, including
    indirect references and the first record after a carried context.
    """
    facts=current["_anchor"]
    if facts["状态"]!="完成":
        return False
    if current["_concept"] not in (None,"unknown","move","place","orient","assemble") or current["_force"]:
        return False
    if not previous:
        return prefix
    if identity(previous)!=identity(current) or previous["_anchor"]["状态"]!="完成":
        return False
    if previous["_concept"] not in (None,"unknown","acquire","hold","move","orient") or previous["_force"]:
        return False
    before=previous["_anchor"]
    if before.get("去向") and facts.get("去向") and before["去向"]!=facts["去向"]:
        return False
    if {before.get("手"), facts.get("手")}=={"左手","右手"}:
        return False
    if current.get("_oid") and previous.get("_oid"):
        if current["_oid"]==previous["_oid"]:
            return True
        if facts.get("对象") and previous["_anchor"].get("对象"):
            return False
    return True


def grammar(slots, context=None, gaps=None):
    """Bind output to addressable spans and budget *fields*, not whole replies.

    The decoder cannot reopen an already covered predicate. Additional events
    require an unassigned clause, explicit residual coordination or more than
    one independently marked hand. Never repeat a free-form tail indefinitely.
    """
    defs = [
        "effect ::= "+_choice(EFFECTS),
        "link ::= "+_choice(LINKS),
        r'word ::= [^ +=\x00-\x1f。，、；：！？,;:→（）]{1,24}',
        r'short ::= [^ +=\x00-\x1f。，、；：！？,;:→（）]{1,10}',
        'verb ::= " 动=" short',
        'patient ::= " 物=" word',
        'tool ::= " 具=" word',
        'target ::= " 至=" word',
        'amount ::= " 量=" short',
        'extra ::= "+" effect link? verb patient? tool? target? amount?',
    ]
    unique={}
    parts=[]
    for n,s in enumerate(slots,1):
        facts,raw=s["_anchor"],s["text"]
        # A literal local span is a quote, not a model-generated fact. Unknown
        # predicates keep the named extraction contract. A pronoun or an open
        # role still requires the model to consider the patient across clauses.
        known="动作" in facts
        subject="对象" in facts or s["_body"] or state(raw)!="完成"
        # Prefix context is read-only, even when it can support a link.
        prefix=bool((context or {}).get("上文") or (context or {}).get("前态待核实"))
        previous=slots[n-2] if n>1 else None
        if s["id"] in (gaps or {}) and (not previous or previous["id"]!=s["id"]):
            previous,prefix=None,bool(gaps[s["id"]])
        # No unconstrained relation on every event. A new sentence by itself
        # proves neither concurrency nor a continuation. Keep ambiguous verbs
        # open to the model and independently audit every non-default link.
        options=[]
        if _joinable(previous,s,prefix):
            options.append("合")
        if s["_parallel"] or re.search("同时|一边|并行",raw):
            options.append("并")
        if not known or (previous and s["_concept"] in ("inspect","hold","release")):
            options.extend(("附","拆","断"))
        rules=["effect"]
        if options:
            rules.append(_choice(options)+"?")
        if not known:
            rules.append("verb")
        if not subject:
            rules.append("patient")
        if not known or not subject:
            # Inline tool and destination values must fit in the quoted span.
            # Antecedent names may come from the preceding operation.
            width=min(24,len(raw))
            if width<24:
                k="literal"+str(width)
                if k not in unique:
                    unique[k]=k
                    defs.append(f"{k} ::= "+r"[^ +=\x00-\x1f。，、；：！？,;:→（）]"+f"{{1,{width}}}")
            if "工具" not in facts:
                rules.append("tool?" if width==24 else f'(" 具=" {k})?')
            if "去向" not in facts:
                rules.append("target?" if width==24 else f'(" 至=" {k})?')
        elif s.get("_tool") and "工具" not in facts and len(s["_tool"])<=24:
            # Let the model explicitly name a carried tool. Do not backfill
            # it simply because an implement was acquired in a previous span.
            rules.append('(" 具=" '+_lit(s["_tool"])+')?')
        if not known or ("数量" not in facts and re.search(QTY,raw)):
            rules.append("amount?")
        # Only genuinely unassigned parts can introduce additional predicates.
        # This keeps the number of output records tied to the actual evidence.
        if not s["_many"]:
            joints=len(re.findall(r"(?<=.)(?:然后|并且|接着|同时|随后|再|并|及|、)(?=.)",raw))
            hands=len(re.findall(HAND,raw))
            extra=max(joints,hands-1,(len(raw)//8+1 if not known else len(raw)//24))
            if extra:
                rules.append("extra{0,"+str(min(16,extra))+"}")
        signature=" ".join(rules)
        if signature not in unique:
            name="record"+str(len(unique))
            unique[signature]=name
            defs.append(f'{name} ::= {signature}')
        parts.append(_lit(str(n))+" "+unique[signature])
    return "root ::= "+' "\\n" '.join(parts)+' "\\n"\n'+"\n".join(defs)


def _event(value,slot,extra):
    m=HEAD.match(value)
    if not m:
        raise ValueError("未识别物理变化标签")
    raw=slot["text"]
    base={} if extra else slot["_anchor"].copy()
    edits={}
    pos=m.end()
    while pos<len(value):
        part=FIELD.match(value,pos)
        if not part or FIELDS[part[1]] in edits:
            raise ValueError("字段缺失或重复")
        text=part[2]
        if text not in ("?", "？", "未知", "无", "不明") or text in raw:
            edits[FIELDS[part[1]]]=text
        pos=part.end()
    if "动作" in edits and edits["动作"]!=base.get("动作"):
        base={"状态":state(raw)}
    for name in ("数量","工具","去向"):
        if (name=="工具" and edits.get(name) and not extra
                and edits[name]==slot.get("_tool") and base.get("动作")==slot["_anchor"].get("动作")):
            # The later role audit rechecks the unique carried implement
            # against the literal earlier acquisition before applying it.
            continue
        if name in edits and (edits[name] not in raw or (name=="数量" and not re.fullmatch(QTY,edits[name]))):
            del edits[name]
    base.setdefault("对象","")
    base.update(edits)
    implicit = "附带" if not extra and slot["_concept"] in ("hold","release") else "独立"
    base.update(变化=EFFECTS[m[1]],关系=LINKS.get(m[2],implicit))
    if m[1]=="不明":
        base.setdefault("核实","操作目的")
    if "动作" not in base:
        raise ValueError("没有可定位的谓词")
    return base


def unpack_deltas(response,slots,log):
    choice=response["reply"]["choices"][0]
    content=choice["message"]["content"]
    truncated=choice.get("finish_reason")=="length" or response["stats"].get("truncated",False)
    # Recover complete named lines. Never infer the end of a truncated token.
    if truncated and not content.endswith("\n"):
        content=content.rpartition("\n")[0]
    seen=set()
    raw,invalid,notes={},set(),[]
    restored=[]
    labels={"动作":"verb","对象":"object","去向":"target","手":"hand","工具":"tool",
            "来源":"origin","数量":"quantity","状态":"completion"}
    for line in content.splitlines():
        m=KEY.fullmatch(line.strip())
        if not m or len(m[1])>5 or not 0<int(m[1])<=len(slots):
            notes.append("忽略未定位的语义记录")
            continue
        n=int(m[1])
        index="s"+str(n)
        slot=slots[n-1]
        if index in seen:
            raw.pop(index,None)
            invalid.add(slot["id"])
            notes.append(slot["id"]+" 证据编号重复，未采用")
            continue
        seen.add(index)
        raw[index]=[]
        for i,value in enumerate(m[2].split("+")):
            try:
                event=_event(value,slot,i>0)
                raw[index].append(event)
                explicit={FIELDS[match[1]] for match in FIELD.finditer(value)}
                recovered={labels[key] for key in slot["_anchor"] if key in labels
                           and key not in explicit and key in event and not i}
                if not HEAD.match(value)[2]:
                    recovered.add("relation")
                restored.append(dict(id=slot["id"],verb=event["动作"],
                                    offset=slot.get("_base",0),fields=sorted(recovered|{"completion"})))
            except ValueError as error:
                notes.append(slot["id"]+" "+str(error))
                invalid.add(slot["id"])
    log["recoveredFields"]=restored
    log["delta"]=content
    log["original"]=raw
    # Syntactically complete records may still carry no model judgement.
    # Do not let a ledger of copied quotes and abstentions count as success.
    actionable=[e for events in raw.values() for e in events
                if e.get("状态","完成") in ("完成","进行中")]
    if actionable and all(e["变化"]=="不明" for e in actionable):
        log["invalidIds"]=list(dict.fromkeys(s["id"] for s in slots))
        return [],{},["模型未判断任何实际操作的物理变化，保留本地候选待核实"],raw
    rows,extra=decode(raw,slots,True,embedded=True)
    notes.extend(extra)
    # Coverage is per source span. A successful neighbour cannot conceal a
    # missing event, including a second verb in the very same sentence.
    valid={(u["segmentId"],u["verb"],u["offset"]) for u in rows}
    for n,slot in enumerate(slots,1):
        items=raw.get("s"+str(n),[])
        sid=slot["id"]
        if any(item["变化"]=="不明" and item.get("状态","完成") in ("完成","进行中")
               for item in items):
            invalid.add(sid)
            notes.append(sid+" 物理变化不明确，请核实操作目的")
        if not items or not all(
            any(s==sid and v==item.get("动作") and
                slot.get("_base",0)<=o<slot.get("_base",0)+len(slot["text"]) for s,v,o in valid)
            for item in items
        ):
            invalid.add(sid)
    if truncated:
        notes.append("输出达到窗口上限，仅采纳已结束且可定位的证据行")
    log["invalidIds"]=sorted(invalid)
    usage={k:v for k,v in (response["reply"].get("usage") or {}).items()
           if type(v) is int and k.endswith("tokens")}
    return rows,usage,notes,raw
