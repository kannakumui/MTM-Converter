"""Server-only preferences. Model credentials stay bound to their original endpoint."""

import json
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from .engine import validate_defaults, validate_rules
from .models import Provider

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = Path(os.environ.get("MTM_RUNTIME", ROOT / ".runtime"))
BUNDLE = ROOT / "rules" / "mtm-uas.json"
ARCHIVE = ROOT.parent / "MTM-Converter-1.0-RC1.zip"
PREVIEW = os.getenv("MTM_PREVIEW_HOST", "")


def load(path, default):
    return json.loads(path.read_text("utf-8-sig")) if path.is_file() else default


def save(path, data):
    path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False, indent=2)
    os.replace(f.name, path)


def check(conf):
    url = conf.baseUrl.strip().rstrip("/")
    if url:
        u = urlsplit(url)
        if (
            not u.hostname
            or u.username is not None
            or u.password is not None
            or u.query
            or u.fragment
            or any(ch.isspace() or ch == "\\" for ch in url)
        ):
            raise ValueError("请填写不含凭据、参数和片段的 API Base URL")
        if u.scheme != "https" and not (
            u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1")
        ):
            raise ValueError("外部模型必须使用 HTTPS，本机模型可使用 http://127.0.0.1")
        if u.port == 0:
            raise ValueError("模型端口无效")
    if conf.enabled and not (url and conf.model.strip()):
        raise ValueError("启用前请先填写接口地址及模型名称")
    return conf.model_copy(update=dict(baseUrl=url, model=conf.model.strip()))


class Store:
    def __init__(self):
        self.rules = load(RUNTIME / "rules.json", None) or load(BUNDLE, {})
        validate_rules(self.rules)
        self.defaults = load(RUNTIME / "defaults.json", self.rules["参数"]["默认值"])
        validate_defaults(self.defaults)
        data = load(RUNTIME / "provider.json", {})
        for env, k in [("MTM_BASE_URL", "baseUrl"), ("MTM_PROTOCOL", "protocol"), ("MTM_MODEL", "model")]:
            if os.getenv(env):
                data[k] = os.getenv(env)
        if os.getenv("MTM_ENABLED") is not None:
            data["enabled"] = os.getenv("MTM_ENABLED").lower() in ("1", "yes", "true")
        self.conf = check(Provider(**data))
        secret = load(RUNTIME / "credential.json", {})
        self.key = os.getenv("MTM_API_KEY", "") or (
            secret.get("key", "") if secret.get("baseUrl") == self.conf.baseUrl else ""
        )
        if os.getenv("MTM_API_KEY") and not os.getenv("MTM_BASE_URL"):
            raise ValueError("请同时设置 MTM_BASE_URL，以便将密钥绑定到指定服务")
        self.locked = bool(PREVIEW or self.key or os.getenv("MTM_BASE_URL"))

    def bootstrap(self):
        c = self.conf
        model = {
            **c.model_dump(),
            "configured": bool(c.baseUrl and c.model),
            "hasKey": bool(self.key),
            "editable": not self.locked,
        }
        return dict(
            model=model,
            defaults=self.defaults,
            rules=self.rules,
            engine="GoRules ZEN",
            version="1.0-RC1",
            downloadUrl="/download" if ARCHIVE.is_file() else "",
        )

    def provider(self, conf):
        c = check(conf)
        if self.locked and c.model_copy(update={"enabled": self.conf.enabled}) != self.conf:
            raise ValueError("接口由服务端配置，仅可启用或停用")
        if not PREVIEW:
            save(RUNTIME / "provider.json", c.model_dump())
        self.conf = c

    def default(self, values):
        validate_defaults(values)
        if set(values) != set(self.rules["参数"]["默认值"]):
            raise ValueError("默认参数字段与规则库不一致")
        save(RUNTIME / "defaults.json", values)
        self.defaults = values

    def library(self, lib):
        candidate = lib if lib is not None else load(BUNDLE, {})
        validate_rules(candidate)
        if lib is not None:
            save(RUNTIME / "rules.json", candidate)
        else:
            (RUNTIME / "rules.json").unlink(missing_ok=True)
        self.rules = candidate
        (RUNTIME / "defaults.json").unlink(missing_ok=True)
        self.defaults = candidate["参数"]["默认值"]
