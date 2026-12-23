"""Worker-local application boundary. No HTTP server, production files or credentials in the bundle."""

import json
from pathlib import Path

from pydantic import ValidationError

from mtm import document, daily, bps, timing
from mtm.cases import SaveChoice, load_examples, remember
from mtm.engine import validate_defaults, validate_rules
from mtm.export import serialize
from mtm.models import ConvertRequest, ExportRequest, Provider, Worksheet
from mtm.pipeline import approve, convert, recode
from mtm.parameters import configured, validate_profiles
from mtm.settings import check
from mtm.feedback import History
from mtm.retrieval import mine, search
from mtm.learning_runtime import Learning

BUNDLED = json.loads(
    (Path(__file__).parent / "rules" / "mtm-uas.json").read_text("utf8")
)
validate_rules(BUNDLED)


class Workspace:
    def __init__(self, prefs):
        self.rules = prefs.get("rules") or BUNDLED
        validate_rules(self.rules)
        self.profiles = validate_profiles(prefs.get("profiles", []), self.rules)
        self.set_defaults(configured(self.rules, prefs.get("defaults")))
        self.provider = check(Provider.model_validate(prefs.get("model", {})))
        self.fallback = prefs.get("fallback", "AA2")
        self.knowledge = History(prefs)
        self.key = ""
        self.edit_cache = {}
        self.retry = self.last = self.recent = None
        self.examples = load_examples(prefs.get("examples", []), self.rules)
        self.learning = Learning(self)
        self.enhanced = False
        self.worksheet = None
        self.sheet_revision = 0

    def config(self):
        model = self.provider
        return dict(
            model={
                **model.model_dump(),
                "configured": bool(model.baseUrl and model.model),
                "hasKey": bool(self.key),
                "editable": True,
            },
            defaults=self.defaults,
            profiles=self.profiles,
            rules=self.rules,
            engine="GoRules ZEN · BPS6",
            bpsVersion=bps.VERSION, timeSource=timing.CARD["source"], tmu=timing.TMU, secondsPerTMU=timing.CARD["secondsPerTMU"],
            fallback=self.fallback if self.fallback in self.rules["编码"]["允许清单"] else self.rules["编码"]["允许清单"][0],
            version="2.3",
            downloadUrl="/MTM-Converter-2.3.zip",
        )

    def prefs(self):
        return dict(
            rules=self.rules if self.rules is not BUNDLED else None,
            defaults=self.defaults,
            profiles=self.profiles,
            model=self.provider.model_dump(), fallback=self.fallback,
            vocabulary=self.knowledge.now,
            versions=self.knowledge.log,
            examples=self.examples,
        )

    def set_defaults(self, values):
        validate_defaults(values)
        if set(values) != set(self.rules["参数"]["默认值"]):
            raise ValueError("默认参数字段与规则库不一致")
        self.defaults = values

    def update(self, path, data):
        if path == "rules":
            candidate = data["rules"] if data["rules"] is not None else BUNDLED
            validate_rules(candidate)
            validate_profiles(self.profiles, candidate)
            self.examples.clear()
            self.learning = Learning(self)
            self.rules = candidate
            self.defaults = configured(candidate)
        elif path == "cases/delete":
            pos = data.get("position")
            if type(pos) != int or not 0 <= pos < len(self.examples):
                raise ValueError("案例不存在")
            self.examples.pop(pos)
        elif path == "knowledge/save":
            self.knowledge.update(data)
        elif path == "defaults":
            profiles = validate_profiles(
                data.get("profiles", self.profiles), self.rules
            )
            fallback = data.get("fallback", self.fallback)
            if fallback not in self.rules["编码"]["允许清单"]:
                raise ValueError("请选择规则库内的候选代码")
            self.set_defaults(data["defaults"])
            self.fallback = fallback
            self.profiles = profiles
        elif path == "model":
            key = data.pop("sessionKey", "").strip()
            clear = data.pop("clearKey", False)
            candidate = check(Provider.model_validate(data))
            if len(key) > 4096 or not key.isascii() or any(x.isspace() for x in key):
                raise ValueError("请核对 API Key，密钥内不能包含空白字符")
            if key and not candidate.baseUrl:
                raise ValueError("请先填写与密钥匹配的服务地址")
            same = (self.provider.baseUrl, self.provider.protocol) == (
                candidate.baseUrl,
                candidate.protocol,
            )
            self.key = key or (self.key if same and not clear else "")
            self.provider = candidate
        else:
            raise ValueError("无法识别该设置")
        self.edit_cache.clear()
        self.retry = self.recent = self.last = None

    def cache_key(self, req, *, scope=False):
        # Single-entry, per-Worker memory. Every preference/key write evicts.
        from mtm.prompt import PROMPT_VERSION
        from mtm.lexicon import _data
        from hashlib import sha256

        from mtm.embedded import REVISION, INSTRUCTION

        parts = [
            req.model_dump(exclude={"text","cuts"} if scope else set()),
            document.REVISION, document.SEMANTICS, bps.VERSION, self.fallback,
            self.learning.rule_hash,
            self.learning.version if self.enhanced else -1,
            [REVISION, INSTRUCTION]
            if req.mode == "embedded"
            else self.provider.model_dump(),
            PROMPT_VERSION,
            self.rules["版本"],
            _data("vocabulary")["version"],
            self.knowledge.now.get("revision"),
            self.defaults,
            self.profiles,
            self.examples if req.useExamples else [],
        ]
        return sha256(
            json.dumps(parts, ensure_ascii=False, sort_keys=True).encode()
        ).digest()

    async def request(self, path, data):
        if path.startswith("@study/"):
            return await self.learning.action(path[7:], data)
        if path not in ("convert", "retry", "recode", "approve"):
            return await self._request(path, data)
        if path in ("convert", "retry") and data.get("format") == "bank":
            from mtm.bank_input import question_text

            data = {**data, "format": "json", "inputPath": "bank", "text": question_text(data["text"], data.get("station", ""))}
        # A scoped re-analysis is speculative until the merged worksheet has
        # passed recoding. A cancelled or failed attempt must not replace the
        # active export snapshot or the previous set of failed evidence IDs.
        isolated = path == "convert" and data.pop("isolated", False) is True
        if isolated:
            data["refresh"] = True
        replace_scope = path == "recode" and data.pop("replaceScope", False) is True
        enabled = data.pop("learningEnhanced", True) is True and self.learning.version >= 0
        if data.get("mode") in ("ai", "hybrid"):
            enabled = False
        if self.enhanced != enabled:
            self.edit_cache.clear()
            self.recent = self.retry = None
            self.enhanced = enabled
        hits = []
        source = data.pop("sourceInput", None) if path == "recode" else None
        if source is not None:
            self.edit_cache.clear()
            self.last = None
        if path in ("convert","retry"):
            result = await self._request(path, data, isolated=isolated, hits=hits)
        else:
            with self.learning.daily(path, data, enabled) as hits:
                result = await self._request(path, data, isolated=isolated)
            if source is not None:
                try:
                    if source.get("format")=="bank":
                        from mtm.bank_input import question_text
                        source = {**source, "format":"json", "inputPath":"bank",
                                  "text":question_text(source["text"], source.get("station",""))}
                    original = document.read(ConvertRequest.model_validate({
                        k:source[k] for k in ("text","station","format","inputMode","inputPath","cuts") if k in source
                    }))
                    if original.sources and original.segments==result["segments"]:
                        document.Projection(original).attach(result)
                except (ValueError, KeyError, TypeError, AttributeError):
                    # A pre-upgrade history item remains editable even if the
                    # segmentation identity or interchange adapter has changed.
                    pass
            elif self.worksheet and self.worksheet.get("sourceMap") and result["segments"] == self.worksheet["segments"]:
                document.Projection(document.Document(result["segments"],self.worksheet["sourceMap"])).attach(result)
            counters = {}
            document.summarize(result, counters)
            result["inputStats"] = dict(counters["input"],
                cache="history" if source is not None else "scope" if replace_scope else "edit")
        if isinstance(result, dict):
            daily.attach(result)
            if path in ("convert", "retry") and data.get("mode", "local") == "local" and not isolated:
                from mtm import reference
                try:
                    reference.attach(result, self.rules, self.defaults, self.profiles)
                except (LookupError, TypeError, ValueError, OSError, RuntimeError):
                    result["notice"] = "内置参考暂不可用，已保留当前词库结果。"
                    result["diagnostics"]["referenceErrors"] = 1
            diagnostics = result.get("diagnostics", {})
            if not diagnostics.get("cached"):
                if hits:
                    from mtm.learning_apply import describe_use
                    describe_use(hits, result)
                report = {"enabled": enabled, "version": max(0, self.learning.version),
                          "hits": hits}
                diagnostics["learning"] = report
            result["learning"] = diagnostics.get("learning")
            # Keep a small revision handle across the JSON boundary. Source spans
            # can be tuples internally and lists after transport.
            if (not isolated and "rows" in result and (not diagnostics.get("cancelled") or
                (self.worksheet is None and result.get("mode") == "local")) and
                (data.get("mode") not in ("hybrid", "ai") or diagnostics.get("success"))):
                if replace_scope:
                    self.last = None
                self.sheet_revision += 1
                result["sheetRevision"] = self.sheet_revision
                self.worksheet = result
                self.sheet_defaults = self.defaults
            # Only route() knows whether a verified case actually avoided
            # inference. A retrieved hint or an incidental label is not a skip.
        return result

    async def _request(self, path, data, *, isolated=False, hits=None):
        if path == "daily/references":
            from mtm.reference_index import catalogue
            return catalogue()
        if path == "daily/edit":
            return daily.edit_hints(data, self.rules, self.defaults, self.profiles)
        if path == "daily/reopen":
            sheet = Worksheet.model_validate(data)
            return daily.attach(daily.reopen(sheet, self.rules, trusted=True))
        if path == "forget":
            self.edit_cache.clear()
            self.recent = self.retry = self.last = None
            if data and data.get("clearSheet") is True:
                self.worksheet = None
            return True
        if path == "knowledge":
            return self.knowledge.inspect()
        if path == "knowledge/mine":
            return mine(data.get("rows", []))
        if path == "knowledge/search":
            return search(
                [
                    dict(
                        text=data["text"],
                        station=data.get("station", ""),
                        material=data.get("material", ""),
                        equipment=data.get("equipment", ""),
                    )
                ],
                self.examples,
                limit=10,
            )
        if path in ("convert", "retry"):
            from time import perf_counter

            stamp = perf_counter()
            refresh = data.pop("refresh", False)
            req = ConvertRequest.model_validate(data)
            key = (
                self.cache_key(req)
                if len(req.text) < 200000
                else None
            )
            if (
                path == "convert"
                and not refresh
                and self.recent
                and key == self.recent[0]
                and perf_counter() - self.recent[1] < 900
            ):
                from mtm.progress import conversion

                with conversion() as run:
                    prior = self.recent[2]
                    d = prior["diagnostics"]
                    run.send("read", "核对原文与配置")
                    cancelled = bool(await run.checkpoint())
                    duration = round((perf_counter() - stamp) * 1000, 2)
                    report = {
                        **d,
                        "cached": True,
                        "input": {**d.get("input",{}), "cache":"memory"},
                        "cachedCalls": d["callCount"],
                        "requestedIds": [], "inferredIds": [],
                        "reusedIds": d.get("modelIds",[]),
                        "cachedElapsedMs": d["elapsedMs"],
                        "callCount": 0,
                        "reviewCount": 0,
                        "elapsedMs": duration,
                        "timings": {"cache": duration},
                        "status": "已取消"
                        if cancelled
                        else "已复用结果 · " + d["status"],
                        "cancelled": cancelled,
                    }
                    if not cancelled:
                        self.last = (prior["segments"], report)
                        self.retry = None
                        run.send("render", "复用同一配置的候选")
                    return dict(prior, diagnostics=report, usage=None)
            resume = None
            if path == "retry":
                if not self.retry or req != self.retry[0]:
                    raise ValueError("原文或配置已变更，请重新转换。")
                resume = dict(self.retry[1], snapshot=self.worksheet)
                if resume.get("localRetry") and req.mode=="embedded":
                    raise ValueError("本次已重试过失败片段，请先核对原文或参数")
            settings_key = self.cache_key(req,scope=True) if key else None
            prior, memory = None, {}
            if (path=="convert" and not refresh and not isolated and self.recent
                and settings_key and self.recent[3]==settings_key and perf_counter()-self.recent[1]<900):
                prior = self.recent[2]
                memory = self.recent[4]
            prepared = document.read(req,prior)
            if prepared.sheet is not None and json.loads(req.text.lstrip("\ufeff")).get("dailyVersion") == "2.0":
                return daily.reopen(prepared.sheet, self.rules, prepared.sources)
            memo = {"prior":prior, "memory":memory} if key and not isolated else None
            with self.learning.daily(path, data, self.enhanced, prepared=prepared) as used:
                if memo is not None:
                    memo["learning"] = bool(used)
                try:
                    result = await convert(
                        req, self.rules, self.defaults, self.provider, self.key,
                        profiles=self.profiles, examples=self.examples, resume=resume,
                        prepared=prepared, memo=memo,
                    )
                except Exception:
                    if req.mode != "local" or prepared.sheet is not None or not prepared.segments:
                        raise
                    result = daily.recover(prepared, self.rules, self.defaults, self.profiles, req.inputMode)
                    key = None
                if hits is not None:
                    hits.extend(used)
            result["diagnostics"]["elapsedMs"] = round((perf_counter()-stamp)*1000,2)
            d = result["diagnostics"]
            if isolated:
                return result
            if resume and req.mode=="embedded":
                d["localRetry"]=True
            if not d.get("cancelled"):
                self.retry = (req,d) if d.get("failedIds") and d.get("mode")!="recode" and not d.get("localRetry") else None
            if not d.get("cancelled"):
                if d["success"] or req.mode == "embedded":
                    self.edit_cache.clear()
                    self.last = (result["segments"], d)
                if key and document.cacheable(result):
                    self.recent = (key, perf_counter(), result, settings_key, (memo or {}).get("saved",{}))
                else:
                    self.recent = None
            return result
        if path == "model/list":
            from js import modelRequest

            candidate = check(
                Provider(protocol=data["protocol"], baseUrl=data["baseUrl"])
            )
            if candidate.protocol not in ("chat", "responses") or not candidate.baseUrl:
                raise ValueError("请先填写 OpenAI 兼容接口地址")
            key = data.get("sessionKey", "").strip()
            if (
                not key
                and not data.get("clearKey")
                and candidate.baseUrl == self.provider.baseUrl
                and candidate.protocol == self.provider.protocol
            ):
                key = self.key
            if candidate.baseUrl == "https://api.openai.com/v1" and not key:
                raise ValueError("请在当前标签页输入 API Key，再获取模型。")
            reply = json.loads(
                await modelRequest(candidate.baseUrl + "/models", "", key)
            )
            if reply.get("error"):
                raise ValueError(reply["error"])
            try:
                ids = sorted(
                    {
                        m["id"]
                        for m in json.loads(reply["body"])["data"]
                        if isinstance(m["id"], str) and m["id"]
                    }
                )
            except (ValueError, KeyError, TypeError):
                raise ValueError("没有收到有效的模型列表，请检查接口地址。") from None
            if not ids:
                raise ValueError("此项目未返回可用模型。")
            return {"models": ids}
        if path == "model/check":
            result = await convert(
                ConvertRequest(text="按下确认按钮。", mode="ai", forceSemantic=True),
                self.rules,
                self.defaults,
                self.provider,
                self.key,
            )
            if not result["diagnostics"]["success"]:
                raise ValueError(
                    result["diagnostics"]["status"]
                    + " · "
                    + " ".join(result["warnings"])
                )
            ok = any(
                f["field"] == "verb" and f["status"] == "已采纳"
                for r in result["diagnostics"].get("fieldAudit", [])
                for f in r["fields"]
            )
            if not ok:
                raise ValueError(
                    "接口返回成功，但未能定位测试动作，请核对模型的结构化输出。"
                )
            return {
                "message": f"已收到 {self.provider.model} 的结构化响应，原文校验通过"
                if ok
                else "模型返回的动作未通过原文校验，请检查所选模型"
            }
        if path == "cases":
            return self.examples
        if path in ("approve", "recode"):
            self.retry = None
        if path == "approve":
            choice = data.pop("saveExample", None)
            position = data.pop("position")
            result = approve(
                Worksheet.model_validate(data),
                position,
                self.rules,
                self.defaults,
                self.profiles,
            )
            if choice is not None:
                self.examples = remember(
                    self.examples,
                    result,
                    position,
                    SaveChoice.model_validate(choice),
                    self.rules,
                )
                self.recent = None
                result["savedExample"] = True
            return result
        if path == "recode":
            return recode(
                Worksheet.model_validate(data),
                self.rules,
                self.defaults,
                profiles=self.profiles,
                edit_cache=self.edit_cache,
            )
        if path == "export":
            render_ms = data.pop("renderMs", None)
            incomplete = data.pop("incomplete", False) is True
            failed = data.pop("failedIds", [])
            result = self.worksheet
            revision = data.pop("sheetRevision", None)
            fmt = data.get("format")
            if not result or fmt not in ("csv", "json"):
                raise ValueError("没有可导出的工作表")
            if revision is not None:
                matches = type(revision) is int and revision == self.sheet_revision
            else:
                # Backward-compatible callers supply a complete wire snapshot.
                ExportRequest.model_validate(data)
                wire = json.loads(json.dumps(
                    [result["segments"], [r["input"] for r in result["rows"]]],
                    ensure_ascii=False, allow_nan=False))
                matches = [data["segments"], data["inputs"]] == wire
            if not matches:
                raise ValueError("请使用当前已保存的转换结果导出")
            d = None
            if (
                fmt == "json"
                and self.last
                and self.last[0] == result["segments"]
            ):
                d = dict(self.last[1])
                if type(render_ms) in (int, float) and 0 <= render_ms < 86400000:
                    d["timings"] = {**d.get("timings", {}), "render": render_ms}
            return serialize(result, fmt, self.sheet_defaults, d,
                             incomplete=incomplete, failed=failed).decode("utf-8")
        if path == "rules" and data is None:
            return self.rules
        raise ValueError("未知操作")


async def measure_device():
    """Run normal semantic analysis and ZEN in a disposable, offline workspace."""
    probe = Workspace({})
    sample = "右手从料盘中取出垫片并放入定位槽。\n按下启动按钮。\n目视检查零件表面。"
    result = await probe.request("convert", dict(
        text=sample, mode="embedded", forceSemantic=True,
        learningEnhanced=False, isolated=True,
    ))
    d = result["diagnostics"]
    batches = d.get("batches", [])
    b = batches[0] if len(batches) == 1 else {}
    ids = {s["id"] for s in result["segments"]}
    events = b.get("output", [])
    rows = result["rows"]
    # Only a fully covered, model-executed reference is comparable. These
    # checks grade the audit output; no expected answer enters the request.
    complete = bool(
        d.get("success") and not d.get("cancelled") and not d.get("fallback")
        and not d.get("partialFallback") and not d.get("failedIds")
        and d.get("callCount") == 1 and b.get("success") and not b.get("invalidIds")
        and len(ids) == 3 and set(d.get("inferredIds", [])) == ids
        and {e["segmentId"] for e in events} == ids and len(events) == 4
        and all(e["completion"] == "完成" and e["motion"]["effect"] != "不明"
                for e in events)
        and [r["code"] for r in rows] == ["AA2", "BA2", "VA"]
        and all(r["quantity"] == 1 and r["frequency"] == 1 for r in rows)
    )
    return {"complete": complete, "runtime": b.get("runtime", {}),
            "events": len(events), "segments": len(ids), "rows": len(rows)}


workspace = None


async def dispatch(path, raw):
    global workspace
    try:
        data = json.loads(raw)
        if path == "@measure":
            result = {"value": await measure_device()}
        elif path == "bootstrap":
            try:
                workspace = Workspace(data or {})
                result = {"value": workspace.config()}
            except (TypeError, ValueError, KeyError, AttributeError):
                workspace = Workspace({})
                result = {
                    "value": workspace.config(),
                    "warning": "保存的设置无法读取，已使用内置规则和默认参数。",
                }
        elif (
            path in ("rules", "defaults", "model", "cases/delete", "knowledge/save")
            and data is not None
        ):
            workspace.update(path, data)
            result = {"value": workspace.config(), "settings": workspace.prefs()}
        else:
            result = {"value": await workspace.request(path, data)}
            if path == "approve" and result["value"].get("savedExample"):
                result["settings"] = workspace.prefs()
        return json.dumps(
            result, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        )
    except ValidationError as err:
        field = ".".join(map(str, err.errors()[0]["loc"]))
        problem = f"输入字段 {field} 不符合格式或超出范围，请核对原始数据"
    except ValueError as err:
        problem = str(err)
    except (KeyError, TypeError, OverflowError, AttributeError, RecursionError):
        problem = "数据结构或内容不符合要求，请检查输入。"
    return json.dumps({"error": problem}, ensure_ascii=False)
