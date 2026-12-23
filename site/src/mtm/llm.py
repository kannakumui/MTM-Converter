"""Schema-constrained semantic analysis. A suggested code never enters ZEN."""

from __future__ import annotations
import json
import re
from urllib.parse import urlsplit
from pydantic import ValidationError
from .models import Unit
from .proposal import Staged
from .motion import Brief
from .patches import Patch, GUIDE as PATCH_GUIDE, contract
from .prompt import GUIDE, COMPACT_GUIDE, TUPLE_GUIDE, request_data
from .event_contract import schema, decode


def is_small(conf):
    if conf.analysisProfile != "auto":
        return conf.analysisProfile == "compact"
    match = re.search(r"(?<![0-9.])(\d+(?:\.\d+)?)\s*b(?:\b|_)", conf.model, re.I)
    if match:
        return float(match[1]) <= 8
    return conf.protocol in ("llama", "ollama")


def compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def payload(
    conf,
    segments,
    knowledge,
    context,
    profiles,
    lookahead,
    defaults,
    version,
    mode,
    review=None,
):
    local = is_small(conf)
    data = None
    if review:
        # Only send issues, affected facts, active objects and relevant boundaries.
        data = dict(
            mode=mode,
            currentActions=[dict(segmentId=s["id"], text=s["text"]) for s in segments],
            constraints={
                k: knowledge[k]
                for k in (
                    "boundaries",
                    "comparisons",
                    "distinctions",
                )
                if k in knowledge
            },
            review=review,
        )
    else:
        data = request_data(
            segments, knowledge, context, profiles, lookahead, mode, local
        )
    messages = [
        {
            "role": "system",
            "content": PATCH_GUIDE
            if review
            else TUPLE_GUIDE
            if local and conf.protocol == "llama"
            else COMPACT_GUIDE
            if local
            else GUIDE,
        },
        {"role": "user", "content": compact(data)},
    ]
    spec = (
        contract(review["targets"])
        if review
        else schema(segments, local, conf.protocol == "llama")
    )
    fmt = {
        "type": "json_schema",
        "name": "mtm_patches" if review else "mtm_semantics",
        "strict": True,
        "schema": spec,
    }
    body = dict(model=conf.model, messages=messages, stream=False)
    if conf.protocol == "responses":
        return "/responses", dict(
            model=conf.model, input=messages, store=False, text={"format": fmt}
        )
    if conf.protocol == "ollama":
        return "/api/chat", dict(
            **body, format=spec, think=False, options={"temperature": 0}
        )
    if conf.protocol == "llama":
        body["temperature"] = 0
        fmt = {"type": "json_object", "schema": spec}
    else:
        fmt = {
            "type": "json_schema",
            "json_schema": {k: v for k, v in fmt.items() if k != "type"},
        }
    return "/chat/completions", dict(**body, response_format=fmt)


class ModelError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def complete_items(content):
    """Only closed, delimiter-terminated items count, for both wire versions."""
    slots = re.match(r'^\s*\{\s*"actions"\s*:\s*\{\s*', content)
    if slots:
        pos = slots.end()
        groups = {}
        while match := re.match(r'"(s[1-9]\d*)"\s*:\s*', content[pos:]):
            try:
                batch, end = json.JSONDecoder().raw_decode(content, pos + match.end())
            except json.JSONDecodeError:
                break
            delim = re.match(r"\s*([,}])\s*", content[end:])
            if not delim or not isinstance(batch, list) or match[1] in groups:
                break
            groups[match[1]] = batch
            if delim[1] == "}":
                break
            pos = end + delim.end()
        return groups
    prefix = re.match(r'^\s*\{\s*"actions"\s*:\s*\[\s*', content)
    if not prefix:
        return []
    pos = prefix.end()
    items = []
    decoder = json.JSONDecoder()
    while content[pos : pos + 1] == "{":
        try:
            item, pos = decoder.raw_decode(content, pos)
        except json.JSONDecodeError:
            break
        mark = re.match(r"\s*([,\]])\s*", content[pos:])
        if not mark:
            break
        items.append(item)
        if mark[1] == "]":
            break
        pos += mark.end()
    return items


def unpack(protocol, reply, small=False, review=False, log=None, segments=None):
    truncated = False
    if protocol == "responses":
        if reply.get("status") == "incomplete":
            truncated = (reply.get("incomplete_details") or {}).get(
                "reason"
            ) == "max_output_tokens"
            if not truncated:
                raise ModelError(
                    "模型输出格式错误", "服务未返回完整分析，请核对请求状态"
                )
        content = next(
            item["text"]
            for r in reply["output"]
            if r["type"] == "message"
            for item in r["content"]
            if item["type"] == "output_text"
        )
    elif protocol == "ollama":
        truncated = reply.get("done_reason") == "length"
        content = reply["message"]["content"]
    else:
        choice = reply["choices"][0]
        truncated = choice.get("finish_reason") == "length"
        if choice.get("finish_reason") == "content_filter":
            raise ModelError("模型输出格式错误", "模型输出被过滤，未采纳该批结果")
        content = choice["message"]["content"]
    usage = reply.get("usage") or {}
    tokens = {
        k: v for k, v in usage.items() if isinstance(v, int) and k.endswith("tokens")
    }
    if protocol == "ollama":
        tokens = {
            k: reply[k]
            for k in ("prompt_eval_count", "eval_count")
            if type(reply.get(k)) == int
        }
    # A single non-generative cleanup of Markdown fences. No retries, no guessed rows.
    content = content.strip()
    if content.startswith("```") and content.endswith("```"):
        content = content.removeprefix("```").removeprefix("json")[:-3].strip()
    if review:
        if truncated:
            raise ModelError("模型输出格式错误", "复核结果被截断，保留首轮事实")
        doc = json.loads(content)
        if (
            not isinstance(doc, dict)
            or set(doc) != {"patches"}
            or not isinstance(doc["patches"], list)
        ):
            raise ModelError("模型输出格式错误", "复核仅接受 patches 数组")
        raw = doc["patches"]
        if log is not None:
            log["original"] = raw
        valid, notes = [], []
        if len(raw) > len(review["targets"]):
            raise ModelError("模型输出格式错误", "补丁数量超出复核范围")
        for index, item in enumerate(raw, 1):
            try:
                valid.append(Patch.model_validate(item, strict=True))
            except ValidationError:
                notes.append(f"第 {index} 个补丁格式错误，已保留对应首轮事实")
        return valid, tokens, notes, raw
    document = (
        {"actions": complete_items(content)} if truncated else json.loads(content)
    )
    if not isinstance(document, dict) or set(document) != {"actions"}:
        raise ModelError("模型输出格式错误", "需要只包含 actions 的 JSON 对象")
    extracted = document["actions"]
    if isinstance(extracted, dict) and segments:
        if log is not None:
            log["original"] = extracted
        valid, notes = decode(extracted, segments, small, embedded=protocol == "embedded")
        if truncated:
            notes.append("响应达到长度上限，仅保留完整的已定位事件组")
        if not valid:
            raise ModelError(
                "模型输出格式错误", notes[0] if notes else "没有可定位的事件"
            )
        return valid, tokens, notes, extracted
    if not isinstance(extracted, list) or not extracted:
        raise ModelError("模型输出格式错误", "模型未返回非空的 actions 数组")
    if log is not None:
        log["original"] = extracted
    valid, notes = [], []
    if truncated:
        notes.append("模型输出达到长度上限，仅复核已完整返回的动作，请检查有无遗漏")
    for n, item in enumerate(extracted, 1):
        try:
            # A gateway may ignore the strict schema. Quarantine malformed
            # recommendations without rewriting raw outputs or the actual facts.
            model = Brief if small else Staged
            try:
                record = model.model_validate(item, strict=True)
            except ValidationError as invalid:
                empty = (
                    {"工序": None, "备选": None}
                    if small
                    else {"recommendedCandidate": None, "alternativeCandidates": []}
                )
                bad = {err["loc"][0] for err in invalid.errors() if err["loc"]}
                if not bad or not bad.issubset(empty) or not isinstance(item, dict):
                    raise
                record = model.model_validate(
                    {**item, **{k: empty[k] for k in bad}}, strict=True
                )
                notes.append(
                    f"第 {n} 项的专业建议无效，已隔离 " + "、".join(sorted(bad))
                )
            projected = [record.project()] if small else list(record.project())
            checked = [
                Unit.model_validate(u, strict=True).model_dump() for u in projected
            ]
            valid.extend(checked)
        except ValidationError as exc:
            field = ".".join(map(str, exc.errors()[0]["loc"])) or "actions"
            notes.append(f"第 {n} 项未通过 Schema 校验（{field[:70]}）")
        except ValueError as exc:
            notes.append(f"第 {n} 项未通过引用校验（{str(exc)[:70]}）")
    if not valid:
        raise ModelError("模型输出格式错误", notes[0])
    return valid, tokens, notes, extracted


async def infer(conf, key, segments, *args, log=None):
    if not conf.enabled or not conf.baseUrl or not conf.model:
        raise ModelError("模型调用失败", "请先配置并启用模型，或选择本地解析")
    from js import modelRequest

    suffix, body = payload(conf, segments, *args)
    if log is not None:
        # Only model input and constraints. URL, headers, session credentials never enter diagnostics.
        messages = body.get("messages") or body["input"]
        log["request"] = dict(
            system=messages[0]["content"],
            segmentMap={f"s{i}": s["id"] for i, s in enumerate(segments, 1)},
            data=json.loads(messages[1]["content"]),
            outputFormat=body.get("response_format")
            or body.get("text")
            or body.get("format"),
        )
    if urlsplit(conf.baseUrl).hostname == "api.openai.com" and not key:
        raise ModelError("模型调用失败", "请在当前标签页重新填写 API Key 并保存")
    if log is not None:
        log["called"] = True
    from .progress import stage

    with stage(
        "review" if args[-1] else "model",
        "核对 " + str(len(segments)) + " 段"
        if args[-1]
        else "正在分析 " + str(len(segments)) + " 段原文",
    ):
        response = json.loads(
            await modelRequest(conf.baseUrl + suffix, compact(body), key)
        )
    if "error" in response:
        message = response["error"]
        if response.get("cancelled"):
            raise ModelError("已取消", "已取消模型请求")
        raise ModelError(
            "模型超时"
            if "超时" in message or "HTTP 504" in message
            else "模型调用失败",
            message,
        )
    try:
        # Do not retain a provider echo of session credentials in logs or exports.
        if key and key in response["body"]:
            raise ModelError(
                "模型输出格式错误", "响应疑似含凭据，已丢弃，请检查模型网关"
            )
        with stage("parse", announce=False):
            reply = json.loads(response["body"])
            rows, usage, notes, raw = unpack(
                conf.protocol, reply, is_small(conf), args[-1], log, segments
            )
        return rows, usage, notes, str(reply.get("model") or conf.model)[:180], raw
    except (
        json.JSONDecodeError,
        KeyError,
        AttributeError,
        StopIteration,
        TypeError,
        IndexError,
    ):
        raise ModelError(
            "模型输出格式错误", "服务响应与协议或动作 Schema 不符"
        ) from None
