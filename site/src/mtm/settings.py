"""Validate the optional browser model endpoint."""

from urllib.parse import urlsplit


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
